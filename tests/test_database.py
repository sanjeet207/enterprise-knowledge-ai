"""Checks that need real PostgreSQL with pgvector. Skipped unless TEST_DATABASE_URL is set (CI sets it).

They run in a temporary database that is created here and dropped afterwards, never in the one named in the address."""
import os
import threading
import uuid

import numpy as np
import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture(scope="module")
def database():
    from app import config
    from app.services import vector_store
    from scripts import init_db
    name = "eka_test_" + uuid.uuid4().hex[:12]
    with psycopg.connect(URL, autocommit=True) as server:
        server.execute(f"CREATE DATABASE {name}")
    patch = pytest.MonkeyPatch()
    url = make_conninfo(URL, dbname=name)
    patch.setattr(config, "DATABASE_URL", url)
    patch.setattr(config, "DB_POOL_MAX", 0)
    patch.setattr(vector_store, "DATABASE_URL", url)
    patch.setattr(init_db, "DATABASE_URL", url)
    try:
        init_db.main()
        yield url
    finally:
        patch.undo()
        with psycopg.connect(URL, autocommit=True) as server:
            server.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


# ---------- search ----------
@pytest.fixture(scope="module")
def crowded(database):
    """3,000 restricted passages sit closer to the question than the 3,000 this person may read."""
    from pgvector.psycopg import register_vector
    rng = np.random.default_rng(0)
    question = rng.normal(size=384)
    question /= np.linalg.norm(question)
    with psycopg.connect(database, autocommit=True) as conn:
        register_vector(conn)
        conn.execute("DROP INDEX idx_children_embedding")
        for level, count, distance in ((4, 3000, 1.0), (1, 3000, 1.3)):
            noise = rng.normal(size=(count, 384))
            vectors = (question + distance * noise / np.linalg.norm(noise, axis=1, keepdims=True)).astype("float32")
            ids = [uuid.uuid4() for _ in range(count)]
            with conn.cursor() as cur:
                with cur.copy("COPY parent_chunks (id, tenant_id, document_id, content, classification_level) FROM STDIN") as copy:
                    for i in ids:
                        copy.write_row((i, "crowded", i, "alpha beta", level))
                with cur.copy("COPY child_chunks (parent_id, tenant_id, document_id, chunk_index, content, embedding) "
                              "FROM STDIN WITH (FORMAT BINARY)") as copy:
                    copy.set_types(["uuid", "text", "uuid", "int4", "text", "vector"])
                    for i, vector in zip(ids, vectors):
                        copy.write_row((i, "crowded", i, 0, "alpha beta", vector))
        conn.execute("CREATE INDEX idx_children_embedding ON child_chunks USING hnsw (embedding vector_cosine_ops)")
        conn.execute("ANALYZE")
        # On a table this small either plan may look cheaper. Leave reading the whole table as the only exact route and
        # price it as on a large one, so the first look uses the vector index on every machine, as in production.
        conn.execute("DROP INDEX idx_children_parent, idx_children_tenant")
        conn.execute(f"ALTER DATABASE {conn.info.dbname} SET seq_page_cost = 100")
        # pgvector 1.0 keeps scanning past restricted passages by default, up to a limit. Older versions (0.8 and below) do
        # not, and the limit can be reached, so test without it.
        version = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        if tuple(int(n) for n in version.split(".")[:2]) >= (0, 8):
            conn.execute(f"ALTER DATABASE {conn.info.dbname} SET hnsw.iterative_scan = off")
    return question.astype("float32")


def search(question, monkeypatch, level):
    from app.services import vector_store
    monkeypatch.setattr(vector_store, "embed_texts", lambda texts, kind="document": np.array([question]))
    return vector_store.VectorStoreService().secure_hybrid_rrf_search("crowded", str(uuid.uuid4()), level, "nothing matches", top_k=10)


def test_readable_passages_are_found_behind_closer_restricted_ones(crowded, monkeypatch):
    from app.services import vector_store
    hits = search(crowded, monkeypatch, level=1)
    assert len(hits) == 10 and {h["classification_level"] for h in hits} == {1}
    monkeypatch.setattr(vector_store, "VECTOR_CANDIDATES", 0)  # without the second look this data does show the problem
    assert len(search(crowded, monkeypatch, level=1)) < 10


def test_someone_who_may_read_everything_gets_the_closest(crowded, monkeypatch):
    hits = search(crowded, monkeypatch, level=4)
    assert len(hits) == 10 and {h["classification_level"] for h in hits} == {4}


# ---------- versions ----------
def add(url, status, **metadata):
    document_id = str(uuid.uuid4())
    with psycopg.connect(url) as conn:
        for _ in range(2):  # two sections each
            conn.execute("INSERT INTO parent_chunks (id, tenant_id, document_id, content, metadata, status) VALUES (%s,'v',%s,'x',%s,%s)",
                         (str(uuid.uuid4()), document_id, Jsonb({"title": "Policy", **metadata}), status))
    return document_id


def statuses(*documents):
    from app.services import versions
    return [versions.info("v", d)["status"] for d in documents]


def test_approving_a_new_version_replaces_the_old_one(database):
    from app.services import versions
    v1 = add(database, "published")
    v2 = add(database, "pending", doc_key=v1, version=2, supersedes=v1)
    assert versions.publish("v", v2, "pending") == "published" and statuses(v1, v2) == ["archived", "published"]
    v3 = add(database, "pending", doc_key=v1, version=3, supersedes=v2)
    assert versions.publish("v", v3, "pending") == "published" and statuses(v1, v2, v3) == ["archived", "archived", "published"]
    assert versions.publish("v", v3, "pending") == "missing"


def test_a_second_replacement_of_the_same_version_is_refused(database):
    from app.services import versions
    v1 = add(database, "published")
    first, second = (add(database, "pending", doc_key=v1, version=2, supersedes=v1) for _ in range(2))
    assert versions.publish("v", first, "pending") == "published"
    assert versions.publish("v", second, "pending") == "replaced"
    assert statuses(v1, first, second) == ["archived", "published", "pending"]


def test_two_approvals_at_the_same_moment_leave_one_live_version(database):
    from app.services import versions
    for _ in range(5):
        v1 = add(database, "published")
        rivals = [add(database, "pending", doc_key=v1, version=2, supersedes=v1) for _ in range(4)]
        barrier, results = threading.Barrier(4), []

        def approve(document):
            barrier.wait()
            results.append(versions.publish("v", document, "pending"))

        threads = [threading.Thread(target=approve, args=(d,)) for d in rivals]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(results) == ["published", "replaced", "replaced", "replaced"]
        assert statuses(v1, *rivals).count("published") == 1


def test_a_replacement_can_go_live_after_the_old_version_was_deleted(database):
    from app.services import versions
    gone = str(uuid.uuid4())
    v2 = add(database, "pending", doc_key=gone, version=2, supersedes=gone)
    assert versions.publish("v", v2, "pending") == "published"


def test_an_administrators_new_version_goes_live_and_archives_the_old_one(database, monkeypatch):
    from app import config
    from app.services import ingest, vector_store
    from app.services.users import User
    monkeypatch.setattr(config, "INSPECT_UPLOADS", False)
    monkeypatch.setattr(vector_store, "embed_texts", lambda texts, kind="document": np.ones((len(texts), 384), dtype="float32"))
    boss = User(str(uuid.uuid4()), "v", "boss@b.test", 2, True, True)
    one = ingest.ingest_document(boss, "Rules", "The first text of the rules.", 1, None)["document_id"]
    previous = {"document_id": one, "doc_key": one, "version": 1}
    two = ingest.ingest_document(boss, "Rules", "The second text of the rules.", 1, None, previous=previous)["document_id"]
    assert statuses(one, two) == ["archived", "published"]
    with pytest.raises(ingest.IngestError):  # the version it was meant to replace is no longer live
        ingest.ingest_document(boss, "Rules", "A third text of the rules.", 1, None, previous=previous)


# ---------- erasing ----------
def test_erasing_removes_request_text_from_the_change_history_of_that_person_only(database):
    from app.services import admin, governance
    from app.services.users import User
    me, other, boss = (User(str(uuid.uuid4()), "g", f"{n}@g.test", 1, True) for n in ("me", "other", "boss"))
    for person in (me, other):
        admin.record(person, "access.request", f"secret wish of {person.email}")
        admin.record(boss, "access.denied", person.email, {"note": "no"})
    governance.erase_user_data(me)
    with psycopg.connect(database) as conn:
        rows = conn.execute("SELECT actor_email, action, target FROM admin_events WHERE tenant_id = 'g' ORDER BY id").fetchall()
    assert rows == [("[erased]", "access.request", "[erased]"), ("boss@g.test", "access.denied", "[erased]"),
                    ("other@g.test", "access.request", "secret wish of other@g.test"), ("boss@g.test", "access.denied", "other@g.test")]


# ---------- accounts ----------
def test_who_set_a_password_is_kept_and_filled_in_for_existing_accounts(database, monkeypatch):
    from app.services import admin, users
    from scripts import manage_account, migrate_auth
    boss = users.get_by_id(admin.create_user("sep", "boss@sep.test", "Long-enough-1x", 1, True))
    made = admin.create_user("sep", "made@sep.test", "Long-enough-1x", 1, False, set_by=boss.id)
    sso = admin.create_user("sep", "sso@sep.test", None, 1, False, set_by=boss.id)
    admin.record(boss, "user.create", "made@sep.test")
    admin.record(boss, "user.create", "sso@sep.test")
    admin.update_user("sep", made, {"password": "Their-own-pass-1"})
    expected = {"id": made, "level": 1, "is_admin": False, "password_set_by": boss.id, "in_team": False}
    assert admin.account("sep", made) == expected
    assert admin.account("sep", sso)["password_set_by"] is None and admin.account("elsewhere", made) is None
    admin.add_member("sep", admin.create_engagement("sep", "Titan"), made)
    assert admin.account("sep", made)["in_team"]

    with psycopg.connect(database) as conn:  # as it was before this column existed
        conn.execute("ALTER TABLE users DROP COLUMN password_set_by")
        for statement in migrate_auth.STATEMENTS * 2:
            conn.execute(statement)
    assert admin.account("sep", made)["password_set_by"] == boss.id
    assert admin.account("sep", sso)["password_set_by"] is None and admin.account("sep", boss.id)["password_set_by"] is None

    manage_account.run("make-admin", "made@sep.test")
    manage_account.run("reset-password", "made@sep.test", ask=lambda prompt: "Another-long-1x")
    after = admin.account("sep", made)
    assert after["is_admin"] and after["password_set_by"] is None
    assert {e["actor_email"] for e in admin.recent_events("sep") if e["action"].endswith("on_server")} == {"server operator"}
    with pytest.raises(ValueError):
        manage_account.run("make-admin", "nobody@sep.test")

import psycopg

from app import config, db


def test_without_a_pool_each_use_opens_its_own_connection(monkeypatch):
    seen = []
    monkeypatch.setattr(config, "DB_POOL_MAX", 0)
    monkeypatch.setattr(psycopg, "connect", lambda url: seen.append(url) or "conn")
    assert db.connect() == "conn" and seen == [config.DATABASE_URL]


def test_with_a_pool_the_pool_hands_out_the_connection(monkeypatch):
    class FakePool:
        def connection(self):
            return "pooled"

    monkeypatch.setattr(config, "DB_POOL_MAX", 5)
    monkeypatch.setattr(db, "_get_pool", lambda: FakePool())
    assert db.connect() == "pooled"

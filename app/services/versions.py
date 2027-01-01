"""Document versions: finding a document's history and reading text under the caller's own access rules."""
from typing import Any, Dict, List, Optional

from app import db
import psycopg

from app.config import DATABASE_URL
from app.services.users import User

READABLE = "('published', 'archived')"

# The level and team rule, written once for this module. Parameters, in order: tenant, level, user id.
ACCESS_CLAUSE = ("tenant_id = %s AND classification_level <= %s "
                 "AND (engagement_id IS NULL OR engagement_id IN (SELECT engagement_id FROM engagement_members WHERE user_id = %s))")


def _connect() -> psycopg.Connection:
    return db.connect()


def info(tenant_id: str, document_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT MAX(metadata->>'title'), MAX(classification_level), MAX(engagement_id::text), MAX(status), "
            "MAX(metadata->>'doc_key'), MAX(metadata->>'version'), MAX(metadata->>'uploaded_by_id') "
            "FROM parent_chunks WHERE tenant_id = %s AND document_id = %s HAVING COUNT(*) > 0",
            (tenant_id, document_id)).fetchone()
    if not row:
        return None
    return {"title": row[0], "level": row[1], "engagement_id": row[2], "status": row[3],
            "doc_key": row[4] or document_id, "version": int(row[5] or 1), "uploaded_by_id": row[6]}


def can_read(user: User, document_id: str) -> bool:
    """Level and team rule only, whatever state the document is in (a pending upload has no readers but its owner)."""
    with _connect() as conn:
        return conn.execute(
            "SELECT 1 FROM parent_chunks WHERE document_id = %s AND " + ACCESS_CLAUSE + " LIMIT 1",
            (document_id, user.tenant_id, user.level, user.id)).fetchone() is not None


def promote(tenant_id: str, document_id: str, status: str) -> int:
    """Make a fully written document visible in one statement. Until then its chunks are 'indexing', which no
    search, listing or comparison reads, so a worker that dies half way never leaves half a document in search."""
    with _connect() as conn:
        return conn.execute("UPDATE parent_chunks SET status = %s WHERE tenant_id = %s AND document_id = %s "
                            "AND status = 'indexing'", (status, tenant_id, document_id)).rowcount


def publish(tenant_id: str, document_id: str, from_status: str) -> str:
    """Make a document live and archive the version it replaces, in one transaction.

    Returns "published", "missing" (nothing in `from_status`), or "replaced": another version of the same document
    went live in the meantime, and publishing this one would leave two live versions."""
    with _connect() as conn:
        row = conn.execute("SELECT MAX(metadata->>'doc_key'), MAX(metadata->>'supersedes') FROM parent_chunks "
                           "WHERE tenant_id = %s AND document_id = %s AND status = %s HAVING COUNT(*) > 0",
                           (tenant_id, document_id, from_status)).fetchone()
        if not row:
            return "missing"
        key, supersedes = row[0] or document_id, row[1]
        # One at a time per document: two versions approved at the same moment must see each other.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{tenant_id}:{key}",))
        other = conn.execute(
            "SELECT 1 FROM parent_chunks WHERE tenant_id = %s AND status = 'published' AND document_id <> %s "
            "AND (metadata->>'doc_key' = %s OR document_id::text = %s) AND document_id::text IS DISTINCT FROM %s LIMIT 1",
            (tenant_id, document_id, key, key, supersedes)).fetchone()
        if other:
            return "replaced"
        done = conn.execute("UPDATE parent_chunks SET status = 'published' WHERE tenant_id = %s AND document_id = %s AND status = %s",
                            (tenant_id, document_id, from_status)).rowcount
        if done and supersedes:
            conn.execute("UPDATE parent_chunks SET status = 'archived' WHERE tenant_id = %s AND document_id::text = %s "
                         "AND status = 'published'", (tenant_id, supersedes))
        return "published" if done else "missing"


def readable_text(user: User, document_id: str) -> Optional[Dict[str, Any]]:
    """The document's text if this person may read it (same level, team and company rules as search)."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT content, metadata->>'title', metadata->>'version' FROM parent_chunks "
            "WHERE document_id = %s AND " + ACCESS_CLAUSE + " AND status IN " + READABLE + " "
            "ORDER BY created_at", (document_id, user.tenant_id, user.level, user.id)).fetchall()
    if not rows:
        return None
    return {"title": rows[0][1], "version": int(rows[0][2] or 1), "text": " ".join(r[0] for r in rows)}


def history(user: User, doc_key: str) -> List[Dict[str, Any]]:
    """Every version of one document that this person may read, newest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT document_id, MAX(metadata->>'version'), MAX(status), MIN(created_at), MAX(metadata->>'uploaded_by') "
            "FROM parent_chunks WHERE tenant_id = %s AND classification_level <= %s AND status IN " + READABLE + " "
            "AND (metadata->>'doc_key' = %s OR document_id::text = %s) "
            "AND (engagement_id IS NULL OR engagement_id IN (SELECT engagement_id FROM engagement_members WHERE user_id = %s)) "
            "GROUP BY document_id", (user.tenant_id, user.level, doc_key, doc_key, user.id)).fetchall()
    found = [{"document_id": str(r[0]), "version": int(r[1] or 1), "status": r[2], "created_at": r[3], "uploaded_by": r[4]} for r in rows]
    return sorted(found, key=lambda v: v["version"], reverse=True)

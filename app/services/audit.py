import logging
import re
from typing import Any, List, Optional

from app import db
import psycopg
from psycopg.types.json import Jsonb

from app import config
from app.config import DATABASE_URL
from app.services.users import User

logger = logging.getLogger(__name__)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DIGITS = re.compile(r"(?<!\w)(?:\d[ -]?){9,}\d(?!\w)")


def mask_personal(text: Optional[str]) -> Optional[str]:
    """Hide email addresses and long digit runs (phone, card, ID numbers) in a question before it is logged."""
    if not text or not config.AUDIT_MASK_PII:
        return text
    return _DIGITS.sub("[number]", _EMAIL.sub("[email]", text))


def log_event(
    user: User,
    query: str,
    outcome: str,
    top_score: Optional[float],
    sources: List[dict],
    answer: Optional[str],
    model: Optional[str],
    latency_ms: int,
    rewritten_query: Optional[str] = None,
    trace: Optional[List[dict]] = None,
) -> None:
    """Write one audit row. Best effort: a failure is logged but never breaks the request."""
    try:
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO audit_log (tenant_id, user_id, user_email, role_level, query, outcome, "
                "top_score, sources, answer, model, latency_ms, rewritten_query, trace) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (user.tenant_id, user.id, user.email, user.level, mask_personal(query), outcome,
                 top_score, Jsonb(sources), answer, model, latency_ms, mask_personal(rewritten_query), Jsonb(trace or [])),
            )
    except Exception:
        logger.exception("Audit write failed")


def timings_only(trace) -> List[dict]:
    """Step names and times. The detail text of a step can quote an answer, so it is never shown in the audit view."""
    return [{"agent": s.get("agent"), "ms": s.get("ms")} for s in (trace or []) if isinstance(s, dict)]


def recent_events(tenant_id: str, limit: int = 50) -> List[dict[str, Any]]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT created_at, user_email, role_level, query, outcome, top_score, sources, model, latency_ms, rewritten_query, trace "
            "FROM audit_log WHERE tenant_id = %s ORDER BY created_at DESC LIMIT %s",
            (tenant_id, limit),
        ).fetchall()
    keys = ["created_at", "user_email", "role_level", "query", "outcome", "top_score", "sources", "model", "latency_ms", "rewritten_query", "trace"]
    events = [dict(zip(keys, r)) for r in rows]
    for event in events:  # the stored detail can hold answer text and titles from teams the viewer is not on
        event["trace"] = timings_only(event["trace"])
    return events

from dataclasses import dataclass
from typing import Optional, Tuple

from app import db
import psycopg

from app import config
from app.config import DATABASE_URL
from app.services import lockout

_COLUMNS = "id, tenant_id, email, role_level, is_active, is_admin"


@dataclass(frozen=True)
class User:
    id: str
    tenant_id: str
    email: str
    level: int
    is_active: bool
    is_admin: bool = False


def _connect() -> psycopg.Connection:
    return db.connect()


def _to_user(row) -> User:
    return User(
        id=str(row[0]),
        tenant_id=row[1],
        email=row[2],
        level=row[3],
        is_active=row[4],
        is_admin=row[5],
    )


def get_by_id(user_id: str) -> Optional[User]:
    with _connect() as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM users WHERE id = %s", (user_id,)).fetchone()
    return _to_user(row) if row else None


def get_with_password_hash(email: str) -> Optional[Tuple[User, Optional[str]]]:
    with _connect() as conn:
        row = conn.execute(
            f"SELECT {_COLUMNS}, password_hash FROM users WHERE lower(email) = lower(%s)",
            (email.strip(),),
        ).fetchone()
    return (_to_user(row), row[6]) if row else None


def has_usable_password(email: str) -> bool:
    """False for someone who can only use single sign-on."""
    found = get_with_password_hash(email)
    return bool(found and found[1]) and config.PASSWORD_LOGIN_ENABLED


def is_engagement_member(engagement_id: str, user_id: str, tenant_id: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM engagement_members m JOIN engagements e ON e.id = m.engagement_id "
            "WHERE m.engagement_id = %s AND m.user_id = %s AND e.tenant_id = %s",
            (engagement_id, user_id, tenant_id),
        ).fetchone()
    return row is not None


def is_locked(email: str) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT locked_until FROM users WHERE lower(email) = lower(%s)", (email.strip(),)).fetchone()
    return bool(row) and lockout.is_locked(row[0])


def register_failure(email: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET failed_logins = failed_logins + 1, "
            "locked_until = CASE WHEN failed_logins + 1 >= %s THEN now() + make_interval(mins => %s) ELSE locked_until END "
            "WHERE lower(email) = lower(%s)", (lockout.MAX_FAILURES, lockout.LOCK_MINUTES, email.strip()))


def clear_failures(user_id: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = %s", (user_id,))


def tokens_revoked(user_id: str, issued_at: int) -> bool:
    """True when this person signed out, or had a password reset, after the token was issued (whole seconds)."""
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM users WHERE id = %s AND tokens_valid_after IS NOT NULL "
                           "AND date_trunc('second', tokens_valid_after) > to_timestamp(%s)", (user_id, issued_at)).fetchone()
    return row is not None


def revoke_tokens(user_id: str) -> None:
    """Every token issued before now stops working."""
    with _connect() as conn:
        conn.execute("UPDATE users SET tokens_valid_after = now() WHERE id = %s", (user_id,))


def get_by_sso(issuer: str, subject: str) -> Optional[User]:
    with _connect() as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM users WHERE sso_issuer = %s AND sso_sub = %s", (issuer, subject)).fetchone()
    return _to_user(row) if row else None


def get_unlinked_by_email(email: str) -> Optional[User]:
    """A provisioned person who has not signed in with SSO yet."""
    with _connect() as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM users WHERE lower(email) = lower(%s) AND sso_sub IS NULL", (email,)).fetchone()
    return _to_user(row) if row else None


def link_sso(user_id: str, issuer: str, subject: str) -> bool:
    with _connect() as conn:
        return conn.execute("UPDATE users SET sso_issuer = %s, sso_sub = %s WHERE id = %s AND sso_sub IS NULL",
                            (issuer, subject, user_id)).rowcount == 1


def must_change_password(user_id: str) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT must_change_password FROM users WHERE id = %s", (user_id,)).fetchone()
    return bool(row and row[0])

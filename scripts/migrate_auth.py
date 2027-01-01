import psycopg

from app.config import DATABASE_URL

STATEMENTS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS failed_logins INT NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS sso_issuer TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS sso_sub TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS tokens_valid_after TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE",
    # Which administrator last set this password. When the column is first added, fill it in from the change history.
    """DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema()
                   AND table_name = 'users' AND column_name = 'password_set_by') THEN
        ALTER TABLE users ADD COLUMN password_set_by UUID;
        IF to_regclass('admin_events') IS NOT NULL THEN
            UPDATE users u SET password_set_by = (
                SELECT e.actor_id FROM admin_events e WHERE e.tenant_id = u.tenant_id AND (
                    (e.action = 'user.create' AND lower(e.target) = lower(u.email))
                    OR (e.action = 'user.update' AND e.target = u.id::text AND e.detail ? 'password'))
                ORDER BY e.created_at DESC LIMIT 1)
            WHERE u.password_hash IS NOT NULL;
        END IF;
    END IF; END $$""",
    "CREATE UNIQUE INDEX IF NOT EXISTS users_sso_idx ON users (sso_issuer, sso_sub) WHERE sso_sub IS NOT NULL",
    # Never delete accounts silently: stop and ask for a manual fix if two accounts share an email (ignoring case).
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM users GROUP BY lower(email) HAVING COUNT(*) > 1) THEN "
    "RAISE EXCEPTION 'Duplicate user emails exist (case-insensitive). Merge or remove them by hand, then re-run.'; "
    "END IF; END $$",
    "CREATE UNIQUE INDEX IF NOT EXISTS users_email_lower_idx ON users (lower(email))",
]

if __name__ == "__main__":
    with psycopg.connect(DATABASE_URL) as conn:
        for statement in STATEMENTS:
            conn.execute(statement)
    print("Auth columns ready")

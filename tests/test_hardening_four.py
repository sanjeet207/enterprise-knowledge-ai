import pytest

from app import config
from app.services import audit, startup_guard as g


def test_production_refuses_the_sample_database_password():
    with pytest.raises(g.DefaultDatabasePassword):
        g.check_database_password("production", "postgresql://app:app_dev_password@db:5432/knowledge")


def test_production_accepts_a_real_database_password():
    g.check_database_password("production", "postgresql://app:s3cretValue@db:5432/knowledge")


def test_development_keeps_the_sample_password():
    g.check_database_password("development", "postgresql://app:app_dev_password@db:5432/knowledge")


def test_emails_and_long_numbers_are_masked(monkeypatch):
    monkeypatch.setattr(config, "AUDIT_MASK_PII", True)
    out = audit.mask_personal("my pan 1234567890 and mail a.b+c@corp.co.in call 98765 43210")
    assert "@" not in out and "1234567890" not in out and "98765 43210" not in out
    assert "[email]" in out and "[number]" in out


def test_ordinary_questions_are_unchanged(monkeypatch):
    monkeypatch.setattr(config, "AUDIT_MASK_PII", True)
    q = "How many days of leave in 2026 for level 3?"
    assert audit.mask_personal(q) == q


def test_masking_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(config, "AUDIT_MASK_PII", False)
    assert audit.mask_personal("a@b.com") == "a@b.com"


def test_forwarded_proto_is_ignored_unless_trusted():
    assert config.TRUSTED_PROXY is False


def test_sso_first_link_needs_a_verified_email_in_production(monkeypatch):
    import pytest
    from app.services import oidc_core, sso_accounts, users

    class U:  # an existing, unlinked account
        id = "u1"; tenant_id = "t1"; level = 1; is_admin = False; is_active = True; email = "a@corp.com"

    monkeypatch.setattr(config, "OIDC_LINK_UNVERIFIED_EMAIL", False)
    monkeypatch.setattr(config, "OIDC_GROUP_LEVELS", "")
    monkeypatch.setattr(users, "get_by_sso", lambda i, s: None)
    monkeypatch.setattr(users, "get_unlinked_by_email", lambda e: U())
    with pytest.raises(oidc_core.OidcError):
        sso_accounts.sign_in(oidc_core.Identity("sub1", "a@corp.com"))           # provider said nothing
    with pytest.raises(oidc_core.OidcError):
        sso_accounts.sign_in(oidc_core.Identity("sub1", "a@corp.com", (), False, False))
    monkeypatch.setattr(users, "link_sso", lambda *a: True)
    monkeypatch.setattr(sso_accounts.admin, "record", lambda *a, **k: None)
    assert sso_accounts.sign_in(oidc_core.Identity("sub1", "a@corp.com", (), False, True)).id == "u1"


def test_installs_never_use_an_extra_package_index():
    """--extra-index-url lets a same-named package on either index win. torch alone comes from the CPU index."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for name in ("Dockerfile", ".github/workflows/ci.yml"):
        text = (root / name).read_text()
        assert "--extra-index-url" not in text, name
        assert "--no-deps --index-url https://download.pytorch.org/whl/cpu" in text, name


def test_upload_filename_is_only_a_short_clean_label():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "app/routers/documents.py").read_text()
    assert "isprintable()" in src and "stem[:190]" in src


def test_sign_in_limit_uses_the_proxy_recorded_address_only_when_trusted(monkeypatch):
    from types import SimpleNamespace
    from app.services.ratelimit import client_key
    req = SimpleNamespace(headers={"x-forwarded-for": "6.6.6.6, 203.0.113.9"}, client=SimpleNamespace(host="10.0.0.2"))
    monkeypatch.setattr(config, "TRUSTED_PROXY", False)
    assert client_key(req) == "10.0.0.2"             # a caller cannot pick its own bucket
    monkeypatch.setattr(config, "TRUSTED_PROXY", True)
    assert client_key(req) == "203.0.113.9"          # the entry the proxy wrote, not the faked first one


def test_uploads_are_rate_limited_per_person():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "app/routers/documents.py").read_text()
    assert "upload_limiter.allow(user.id)" in src and "UPLOAD_RATE_PER_MINUTE" in src


def test_a_temporary_password_must_be_replaced_before_anything_else(monkeypatch):
    import uuid
    from types import SimpleNamespace
    import pytest
    from fastapi import HTTPException
    from app import security
    from app.services import users

    uid = str(uuid.uuid4())
    person = users.User(id=uid, tenant_id="t", email="a@b.test", level=1, is_active=True)
    monkeypatch.setattr(users, "get_by_id", lambda i: person)
    monkeypatch.setattr(users, "tokens_revoked", lambda i, t: False)
    monkeypatch.setattr(users, "must_change_password", lambda i: True)
    token = security.create_access_token(uid)
    at = lambda path: SimpleNamespace(url=SimpleNamespace(path=path))

    monkeypatch.setattr(config, "FORCE_PASSWORD_CHANGE", True)
    with pytest.raises(HTTPException) as err:
        security.get_current_user(token, at("/chat/ask"))
    assert err.value.status_code == 403 and err.value.detail == "password_change_required"
    for allowed in ("/auth/me", "/me/password", "/auth/logout"):
        assert security.get_current_user(token, at(allowed)).id == uid

    monkeypatch.setattr(config, "FORCE_PASSWORD_CHANGE", False)  # local development: nothing changes
    assert security.get_current_user(token, at("/chat/ask")).id == uid


def test_a_broken_shared_limit_store_never_blocks_anyone(monkeypatch):
    from app.services import ratelimit
    monkeypatch.setattr(ratelimit, "_client_tried", True)
    monkeypatch.setattr(ratelimit, "_client", object())      # looks present, fails on first use
    window = ratelimit.SlidingWindow(2)
    assert window.allow("a") and window.allow("a") and not window.allow("a")   # memory fallback still limits


def test_base_images_and_actions_are_pinned_by_digest():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for line in (root / "Dockerfile").read_text().splitlines():
        if line.startswith("FROM "):
            assert "@sha256:" in line, line
    for line in (root / ".github/workflows/ci.yml").read_text().splitlines():
        if "uses:" in line:
            assert re.search(r"@[0-9a-f]{40}\b", line), line

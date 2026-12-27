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

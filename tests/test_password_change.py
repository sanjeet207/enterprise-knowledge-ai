import pytest
from fastapi import HTTPException

from app.routers import me
from app.security import hash_password
from app.services import admin, users
from app.services.users import User

U = User("11111111-1111-1111-1111-111111111111", "t", "a@b.test", 1, True)


@pytest.fixture
def world(monkeypatch):
    calls = {"failures": 0, "updates": []}
    monkeypatch.setattr(users, "get_with_password_hash", lambda email: (U, hash_password("old-password-123")))
    monkeypatch.setattr(users, "register_failure", lambda email: calls.__setitem__("failures", calls["failures"] + 1))
    monkeypatch.setattr(users, "is_locked", lambda email: calls["failures"] >= 5)
    monkeypatch.setattr(users, "clear_failures", lambda uid: calls.__setitem__("failures", 0))
    monkeypatch.setattr(admin, "update_user", lambda tenant, uid, changes: calls["updates"].append(changes) or True)
    monkeypatch.setattr(admin, "record", lambda *a, **k: None)
    return calls


def body(current, new):
    return me.PasswordChange(current_password=current, new_password=new)


def test_the_right_current_password_changes_it(world):
    assert me.change_my_password(body("old-password-123", "a-brand-new-password"), U)["status"] == "changed"
    assert world["updates"] == [{"password": "a-brand-new-password"}]


def test_a_wrong_current_password_is_refused_and_counted(world):
    with pytest.raises(HTTPException) as err:
        me.change_my_password(body("wrong", "a-brand-new-password"), U)
    assert err.value.status_code == 403 and world["failures"] == 1 and world["updates"] == []


def test_a_weak_or_unchanged_password_is_refused(world):
    for new in ("short", "old-password-123"):
        with pytest.raises(HTTPException) as err:
            me.change_my_password(body("old-password-123", new), U)
        assert err.value.status_code == 422
    assert world["updates"] == []


def test_a_locked_account_cannot_keep_guessing(world):
    for _ in range(5):
        with pytest.raises(HTTPException):
            me.change_my_password(body("wrong", "a-brand-new-password"), U)
    with pytest.raises(HTTPException) as err:  # even the right password is not checked while locked
        me.change_my_password(body("old-password-123", "a-brand-new-password"), U)
    assert err.value.status_code == 403 and "Too many" in err.value.detail
    assert world["failures"] == 5 and world["updates"] == []

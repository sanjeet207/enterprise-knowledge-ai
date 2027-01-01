"""Erasing your data: a password where there is one, a recent sign-in plus the typed email where there is none."""
import pytest
from fastapi import HTTPException

from app import config
from app.routers import me
from app.security import create_access_token, hash_password, session_age
from app.services import admin, governance, users, validation
from app.services.users import User

U = User("11111111-1111-1111-1111-111111111111", "t", "a@b.test", 1, True)


@pytest.fixture
def world(monkeypatch):
    state = {"hash": None, "erased": 0, "failures": 0}
    monkeypatch.setattr(config, "PASSWORD_LOGIN_ENABLED", True)
    monkeypatch.setattr(users, "get_with_password_hash", lambda email: (U, state["hash"]))
    monkeypatch.setattr(users, "register_failure", lambda email: state.__setitem__("failures", state["failures"] + 1))
    monkeypatch.setattr(users, "is_locked", lambda email: False)
    monkeypatch.setattr(users, "clear_failures", lambda uid: None)
    monkeypatch.setattr(governance, "erase_user_data", lambda user: state.__setitem__("erased", 1) or {})
    monkeypatch.setattr(admin, "record", lambda *a, **k: None)
    return state


def refused(age, **body):
    with pytest.raises(HTTPException) as err:
        me.erase_my_data(me.EraseRequest(**body), U, age)
    return err.value.status_code == 403


def test_sso_only_person_can_erase_after_a_recent_sign_in(world):
    assert me.erase_my_data(me.EraseRequest(confirm_email="A@B.test"), U, 30)["status"] == "erased"
    assert world["erased"] == 1 and world["failures"] == 0


def test_sso_only_person_needs_a_recent_sign_in_and_their_own_email(world):
    assert refused(3000, confirm_email="a@b.test")
    assert refused(30) and refused(30, confirm_email="other@b.test")
    assert world["erased"] == 0 and world["failures"] == 0  # must not lock the account


def test_a_person_with_a_password_still_needs_it(world):
    world["hash"] = hash_password("right-password")
    assert refused(30, confirm_email="a@b.test") and refused(30, password="wrong")
    assert world["erased"] == 0
    assert me.erase_my_data(me.EraseRequest(password="right-password"), U, 3000)["status"] == "erased"


def test_an_old_password_is_not_asked_for_when_password_sign_in_is_off(world, monkeypatch):
    world["hash"] = hash_password("forgotten-password")
    monkeypatch.setattr(config, "PASSWORD_LOGIN_ENABLED", False)
    assert me.erase_my_data(me.EraseRequest(confirm_email="a@b.test"), U, 30)["status"] == "erased"


def test_session_age_comes_from_the_token():
    assert -1 <= session_age(create_access_token(U.id)) < 5
    with pytest.raises(HTTPException):
        session_age("not-a-token")


def test_every_accepted_password_can_be_hashed():
    for good in ("x" * 72, "é" * 36):
        assert hash_password(validation.check_password(good))
    for bad in ("x" * 73, "é" * 37):
        with pytest.raises(ValueError, match="too long"):
            validation.check_password(bad)

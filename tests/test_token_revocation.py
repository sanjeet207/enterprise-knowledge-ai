import time

import jwt
import pytest
from fastapi import HTTPException

from app import config, security
from app.services import users
from app.services.users import User

UID = "11111111-1111-1111-1111-111111111111"
NOW = int(time.time()) - 10


def token(iat):
    return jwt.encode({"sub": UID, "iat": iat, "exp": iat + 3600}, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


@pytest.fixture
def person(monkeypatch):
    monkeypatch.setattr(users, "get_by_id", lambda i: User(UID, "t", "a@b.test", 1, True))


def test_a_token_works_until_the_person_signs_out(monkeypatch, person):
    monkeypatch.setattr(users, "tokens_revoked", lambda uid, iat: False)
    assert security.get_current_user(token(NOW)).id == UID
    monkeypatch.setattr(users, "tokens_revoked", lambda uid, iat: True)
    with pytest.raises(HTTPException) as err:
        security.get_current_user(token(NOW))
    assert err.value.status_code == 401


def test_a_token_without_an_issue_time_is_refused(monkeypatch, person):
    monkeypatch.setattr(users, "tokens_revoked", lambda uid, iat: False)
    bad = jwt.encode({"sub": UID, "exp": NOW + 3600}, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)
    with pytest.raises(HTTPException):
        security.get_current_user(bad)

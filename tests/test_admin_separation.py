"""In production an administrator must not reach a team's documents through an account they can sign in to."""
import uuid

import pytest
from fastapi import HTTPException

from app import config
from app.routers import admin as routes
from app.schemas import NewUser, TeamMember, UserChange
from app.services import admin
from app.services.users import User

ME, OTHER, PERSON = (str(uuid.uuid4()) for _ in range(3))
TEAM = uuid.uuid4()
U = User(ME, "acme", "admin@acme.test", 1, True, True)


@pytest.fixture
def world(monkeypatch):
    def entry(uid, **kw):
        return {"id": uid, "level": 1, "is_admin": False, "password_set_by": None, "in_team": False, **kw}
    accounts = {ME: entry(ME, is_admin=True), OTHER: entry(OTHER, is_admin=True), PERSON: entry(PERSON)}
    done = {"accounts": accounts, "added": [], "updated": [], "created": [], "events": []}
    monkeypatch.setattr(config, "ADMIN_SELF_ADD_TO_TEAMS", False)
    monkeypatch.setattr(config, "PASSWORD_LOGIN_ENABLED", True)
    monkeypatch.setattr(admin, "account", lambda tenant, uid: accounts.get(uid))
    monkeypatch.setattr(admin, "add_member", lambda t, team, uid: uid in accounts and not done["added"].append(uid))
    monkeypatch.setattr(admin, "update_user", lambda t, uid, ch: not done["updated"].append((uid, ch)))
    monkeypatch.setattr(admin, "create_user", lambda *a, **k: done["created"].append((a, k)) or "new")
    monkeypatch.setattr(admin, "record", lambda actor, action, target, detail=None: done["events"].append(action))
    return done


def refused(call):
    with pytest.raises(HTTPException) as err:
        call()
    return err.value.status_code == 403


def add(uid):
    return routes.add_member(TEAM, TeamMember(user_id=uid), U)


def change(uid, **body):
    return routes.change_user(uuid.UUID(uid), UserChange(**body), U)


NEW = {"email": "two@acme.test", "password": "Long-enough-1x", "level": 1}


def test_no_second_administrator_by_creating_or_promoting(world):
    assert refused(lambda: routes.create_user(NewUser(**NEW, is_admin=True), U))
    assert refused(lambda: change(PERSON, is_admin=True))
    assert not world["created"] and not world["updated"]
    assert world["events"] == ["user.admin_refused", "user.update_refused"]


def test_taking_administrator_access_away_is_always_allowed(world):
    change(OTHER, is_admin=False)
    change(OTHER, is_active=False)
    assert len(world["updated"]) == 2


def test_passwords_of_administrators_and_team_members_cannot_be_reset(world):
    assert refused(lambda: change(OTHER, password="Long-enough-1x"))
    world["accounts"][PERSON]["in_team"] = True
    assert refused(lambda: change(PERSON, password="Long-enough-1x"))
    assert not world["updated"]


def test_an_ordinary_reset_works_and_remembers_who_did_it(world):
    change(PERSON, password="Long-enough-1x")
    assert world["updated"][0][1]["password_set_by"] == ME
    change(ME, password="Long-enough-1x")
    routes.create_user(NewUser(**NEW), U)
    assert world["created"][0][1] == {"set_by": ME}


def test_team_additions(world):
    add(PERSON)
    assert refused(lambda: add(ME))
    world["accounts"][PERSON]["password_set_by"] = ME
    assert refused(lambda: add(PERSON))
    world["accounts"][PERSON]["password_set_by"] = OTHER
    add(PERSON)
    world["accounts"][ME]["password_set_by"] = OTHER  # the other administrator may be the one signed in here
    assert refused(lambda: add(OTHER))
    assert world["added"] == [PERSON, PERSON]


def test_who_set_a_password_does_not_matter_when_only_single_sign_on_works(world, monkeypatch):
    monkeypatch.setattr(config, "PASSWORD_LOGIN_ENABLED", False)
    world["accounts"][PERSON]["password_set_by"] = ME
    add(PERSON)
    assert refused(lambda: add(ME))


def test_someone_from_another_company_is_not_found(world):
    with pytest.raises(HTTPException) as err:
        add(str(uuid.uuid4()))
    assert err.value.status_code == 404


def test_local_development_stays_open(world, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_SELF_ADD_TO_TEAMS", True)
    add(ME)
    change(OTHER, password="Long-enough-1x")
    change(PERSON, is_admin=True)
    assert world["added"] == [ME] and len(world["updated"]) == 2

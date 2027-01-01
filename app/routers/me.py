import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app import config
from app.security import get_current_user, session_age, verify_password
from app.services import admin, governance, lockout, users, validation
from app.services.users import User

router = APIRouter(prefix="/me", tags=["My data"])


class EraseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Optional[str] = Field(default=None, max_length=128, description="Your password, if you sign in with one")
    confirm_email: Optional[str] = Field(default=None, max_length=254, description="Your email address, if you sign in with single sign-on only")


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., max_length=128)
    new_password: str = Field(..., max_length=128)


def _require_password(user: User, password: str) -> None:
    """A wrong password counts toward the same lockout as signing in, so a stolen session cannot guess it for free:
    once the account is locked, nothing is checked here either until the lock ends."""
    if users.is_locked(user.email):
        raise HTTPException(status_code=403, detail=f"Too many wrong passwords. Try again in {lockout.LOCK_MINUTES} minutes.")
    found = users.get_with_password_hash(user.email)
    if not found or not found[1] or not verify_password(password, found[1]):
        users.register_failure(user.email)
        raise HTTPException(status_code=403, detail="Incorrect password")
    users.clear_failures(user.id)


RECENT_SIGN_IN_SECONDS = 600


def _confirm_erase(user: User, body: EraseRequest, age: float) -> None:
    """The password, or for someone who has none (single sign-on only) a fresh sign-in plus their typed email address."""
    found = users.get_with_password_hash(user.email)
    if found and found[1] and config.PASSWORD_LOGIN_ENABLED:
        _require_password(user, body.password or "")
        return
    if age > RECENT_SIGN_IN_SECONDS:
        raise HTTPException(status_code=403, detail="Sign in again, then repeat this within 10 minutes")
    if (body.confirm_email or "").strip().lower() != user.email.lower():
        raise HTTPException(status_code=403, detail="Type your email address in confirm_email to confirm")


@router.post("/password")
def change_my_password(body: PasswordChange, user: User = Depends(get_current_user)):
    """Choose your own password (an administrator who set a temporary one should not know the one you keep).
    Every session, this one included, is signed out afterwards."""
    _require_password(user, body.current_password)
    try:
        validation.check_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if body.new_password == body.current_password:
        raise HTTPException(status_code=422, detail="Choose a password you have not used just now")
    admin.update_user(user.tenant_id, user.id, {"password": body.new_password})
    admin.record(user, "privacy.password_change", user.email)
    return {"status": "changed", "note": "Sign in again with the new password."}


@router.get("/data")
def export_my_data(user: User = Depends(get_current_user)):
    """Download everything held about you (a JSON file)."""
    admin.record(user, "privacy.export", user.email)
    body = json.dumps(governance.export_user(user), indent=2, default=str)
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="my-data.json"'})


@router.post("/erase")
def erase_my_data(body: EraseRequest, user: User = Depends(get_current_user), age: float = Depends(session_age)):
    """Delete your conversations and remove your words from the audit log. Needs your password, or
    a recent sign-in and your email address if you only use single sign-on."""
    _confirm_erase(user, body, age)
    result = governance.erase_user_data(user)
    admin.record(user, "privacy.erase", user.email, result)
    return {"status": "erased", **result}

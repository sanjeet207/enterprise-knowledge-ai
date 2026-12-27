import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.security import get_current_user, verify_password
from app.services import admin, governance, users, validation
from app.services.users import User

router = APIRouter(prefix="/me", tags=["My data"])


class EraseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(..., max_length=128)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., max_length=128)
    new_password: str = Field(..., max_length=128)


def _require_password(user: User, password: str) -> None:
    """A wrong password counts toward the same lockout as signing in, so a stolen session cannot guess it for free."""
    found = users.get_with_password_hash(user.email)
    if not found or not found[1] or not verify_password(password, found[1]):
        users.register_failure(user.email)
        raise HTTPException(status_code=403, detail="Incorrect password")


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
def erase_my_data(body: EraseRequest, user: User = Depends(get_current_user)):
    """Delete your conversations and remove your words from the audit log. Needs your password."""
    _require_password(user, body.password)
    result = governance.erase_user_data(user)
    admin.record(user, "privacy.erase", user.email, result)
    return {"status": "erased", **result}

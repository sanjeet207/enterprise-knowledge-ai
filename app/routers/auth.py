from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from app import config
from app.schemas import TokenResponse
from app.services.ratelimit import SlidingWindow, client_key
from app.security import authenticate, create_access_token, get_current_user
from app.services import users
from app.services.users import User

router = APIRouter(prefix="/auth", tags=["Auth"])
login_limiter = SlidingWindow(config.LOGIN_RATE_PER_MINUTE)


@router.post("/login", response_model=TokenResponse)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends()):
    if not login_limiter.allow(client_key(request)):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Please wait a minute.", headers={"Retry-After": "60"})
    if not config.PASSWORD_LOGIN_ENABLED:
        raise HTTPException(status_code=403, detail="Password sign-in is turned off. Use single sign-on.")
    user = authenticate(form.username, form.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/logout")
def logout(user: User = Depends(get_current_user)):
    """End every session of this person: tokens issued before now stop working."""
    users.revoke_tokens(user.id)
    return {"status": "signed out"}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"email": user.email, "tenant_id": user.tenant_id, "level": user.level, "is_admin": user.is_admin,
            "has_password": users.has_usable_password(user.email),
            "must_change_password": config.FORCE_PASSWORD_CHANGE and users.must_change_password(user.id)}

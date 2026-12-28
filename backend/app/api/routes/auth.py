import secrets
from collections.abc import Iterator
from datetime import timedelta
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.client_info import address_group, client_address, is_https, is_same_origin
from app.core.config import get_settings
from app.core.deps import (
    AUTH_COOKIE_NAME,
    clear_auth_cookie,
    get_current_session,
    get_current_user,
)
from app.core.security import DEVICE_TOKEN_LIFETIME, create_device_token, read_device_id
from app.db.session import get_db
from app.models.user import User
from app.models.user_session import UserSession
from app.schemas.auth import LoginRequest, LoginResponse
from app.schemas.user import UserRead
from app.services.activity_service import log_event
from app.services.auth_service import authenticate_user
from app.services.login_limit_service import forget_attempts, login_keys, register_attempt
from app.services.session_service import end_session, start_session

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()

# A login waits for its password check, which is slow on purpose, and keeps one of the 40
# threads busy that all requests share. With this limit, a flood of logins from many
# addresses cannot stop the rest of the API.
_login_slots = BoundedSemaphore(8)

DEVICE_COOKIE_NAME = "login_device"
DEVICE_COOKIE_PATH = f"{settings.api_v1_prefix}/auth/login"


def login_slot() -> Iterator[None]:
    if not _login_slots.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Too many logins at the same time. Try again in a moment.",
            headers={"Retry-After": "2"},
        )
    try:
        yield
    finally:
        _login_slots.release()


@router.post(
    "/login",
    response_model=LoginResponse,
    response_model_exclude_none=True,
    dependencies=[Depends(login_slot)],
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    if is_same_origin(request) is False:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request does not come from this site",
        )

    address = client_address(request)
    device_id = read_device_id(
        request.cookies.get(DEVICE_COOKIE_NAME), username=payload.username
    )
    keys = login_keys(
        username=payload.username, address=address_group(address), device_id=device_id
    )
    wait_seconds = register_attempt(db, keys)
    if wait_seconds:
        # Not in the activity log, or an attacker could fill the database with it.
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts. Try again in {wait_seconds} seconds.",
            headers={"Retry-After": str(wait_seconds)},
        )

    request_details = (
        f"ip={address}; user_agent={request.headers.get('user-agent', 'unknown')[:300]}"
    )
    user = authenticate_user(db=db, username=payload.username, password=payload.password)
    if not user:
        log_event(
            db,
            event_type="auth.login_failed",
            severity="warning",
            message=f"Login failed for username '{payload.username}'",
            details=request_details,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    forget_attempts(db, keys)
    lifetime = (
        timedelta(days=settings.stay_signed_in_days)
        if payload.stay_signed_in
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    token = start_session(db, user, lifetime)
    log_event(
        db,
        event_type="auth.login_success",
        message=(
            f"User '{user.username}' logged in "
            f"({'persistent' if payload.stay_signed_in else 'session'})"
        ),
        details=request_details,
        user_id=user.id,
    )
    username = user.username
    db.commit()

    # HttpOnly keeps the token away from scripts in the page. Lax instead of Strict, so
    # that a link to the dashboard from elsewhere does not end at the login page.
    # Without max_age, the browser forgets the cookie when it is closed.
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        max_age=int(lifetime.total_seconds()) if payload.stay_signed_in else None,
        path="/",
        secure=is_https(request),
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        DEVICE_COOKIE_NAME,
        create_device_token(username=username, device_id=device_id or secrets.token_urlsafe(16)),
        max_age=int(DEVICE_TOKEN_LIFETIME.total_seconds()),
        path=DEVICE_COOKIE_PATH,
        secure=is_https(request),
        httponly=True,
        samesite="strict",
    )
    if payload.cookie_only:
        return LoginResponse()
    return LoginResponse(access_token=token, token_type="bearer")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Ends the session on the server, so a copied token stops working as well."""
    user = session.user
    log_event(
        db,
        event_type="auth.logout",
        message=f"User '{user.username}' logged out",
        user_id=user.id,
    )
    end_session(db, session)
    db.commit()

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookie(request, response)
    return response


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/check", status_code=status.HTTP_204_NO_CONTENT)
def check(_: User = Depends(get_current_user)) -> Response:
    """Asked by the reverse proxy before it passes on a video request."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)

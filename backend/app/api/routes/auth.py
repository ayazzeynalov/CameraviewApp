from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.user import UserRead
from app.services.auth_service import authenticate_user
from app.services.activity_service import log_event

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    request_details = (
        f"ip={request.client.host if request.client else 'unknown'}; "
        f"user_agent={request.headers.get('user-agent', 'unknown')}"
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

    token = create_access_token(subject=user.username)
    persistence_label = "persistent" if payload.stay_signed_in else "session"
    log_event(
        db,
        event_type="auth.login_success",
        message=f"User '{user.username}' logged in ({persistence_label})",
        details=request_details,
        user_id=user.id,
    )
    db.commit()
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/check", status_code=status.HTTP_204_NO_CONTENT)
def check(_: User = Depends(get_current_user)) -> Response:
    """Asked by the reverse proxy before it passes on a video request."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)

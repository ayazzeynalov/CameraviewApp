from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.client_info import is_https, is_same_origin
from app.db.session import get_db
from app.models.user import User
from app.models.user_session import UserSession
from app.services.session_service import find_session

bearer_scheme = HTTPBearer(auto_error=False)
AUTH_COOKIE_NAME = "auth_token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def clear_auth_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        AUTH_COOKIE_NAME, path="/", secure=is_https(request), httponly=True, samesite="lax"
    )


def _unauthorized(detail: str, headers: dict[str, str] | None = None) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer", **(headers or {})},
    )


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> UserSession:
    """Accepts the login cookie of the browser or, for scripts, a Bearer token."""
    if credentials:
        session = find_session(db, credentials.credentials)
        if session is None:
            raise _unauthorized("Invalid token")
        return session

    token = request.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        raise _unauthorized("Not authenticated")

    session = find_session(db, token)
    if session is None:
        # The page cannot delete the cookie itself. If it stayed, the frontend would keep
        # sending the user from the login page to the dashboard and back.
        expired = Response()
        clear_auth_cookie(request, expired)
        raise _unauthorized("Session has ended", {"Set-Cookie": expired.headers["set-cookie"]})

    # Browsers attach the cookie on their own, so a change must come from our own pages.
    # A Bearer token is never sent without intention, so it needs no such check.
    if request.method not in SAFE_METHODS and not is_same_origin(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request does not come from this site",
        )
    return session


def get_current_user(session: UserSession = Depends(get_current_session)) -> User:
    return session.user

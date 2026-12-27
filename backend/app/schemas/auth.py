from pydantic import BaseModel, Field

from app.schemas.text import PlainText


class LoginRequest(BaseModel):
    username: PlainText = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=255)
    stay_signed_in: bool = False
    # The web page works with the cookie and never needs to see the token.
    cookie_only: bool = False


class LoginResponse(BaseModel):
    """Empty for cookie_only. Scripts read the token from here."""

    access_token: str | None = None
    token_type: str | None = None

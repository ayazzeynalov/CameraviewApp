from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=255)
    stay_signed_in: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

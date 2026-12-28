from uuid import UUID
from pydantic import BaseModel, Field


class AnonymousAccountRequest(BaseModel):
    installation_id: UUID
    installation_secret: str = Field(min_length=32, max_length=256)
    device_name: str | None = Field(default=None, max_length=120)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=512)

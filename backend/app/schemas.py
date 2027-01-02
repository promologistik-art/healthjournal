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


from typing import Literal
from pydantic import Field


class SyncMutation(BaseModel):
    operation_id: UUID
    entity_type: Literal["measurement", "medication", "medication_entry"]
    entity_id: UUID
    operation: Literal["upsert", "delete"]
    base_revision: int | None = Field(default=None, ge=1)
    payload: dict = Field(default_factory=dict)


class SyncPushRequest(BaseModel):
    mutations: list[SyncMutation] = Field(min_length=1, max_length=100)


class SyncAckRequest(BaseModel):
    sequence: int = Field(ge=0)


class SyncConflictResolveRequest(BaseModel):
    resolution: Literal["keep_server", "keep_client"]


class CareInvitationCreateRequest(BaseModel):
    expires_in_days: int = Field(default=7, ge=1, le=30)


class CareInvitationAcceptRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    permissions: list[Literal["view_pressure", "view_glucose", "view_history"]] = Field(
        default_factory=list, max_length=3
    )


class CareInvitationDeclineRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)


class CarePermissionsUpdateRequest(BaseModel):
    permissions: list[Literal["view_pressure", "view_glucose", "view_history"]] = Field(
        default_factory=list, max_length=3
    )


class TelegramLoginPayload(BaseModel):
    id: int = Field(gt=0)
    first_name: str = Field(min_length=1, max_length=128)
    last_name: str | None = Field(default=None, max_length=128)
    username: str | None = Field(default=None, max_length=64)
    photo_url: str | None = Field(default=None, max_length=2048)
    auth_date: int = Field(gt=0)
    hash: str = Field(min_length=64, max_length=64, pattern="^[0-9a-fA-F]{64}$")


class TelegramRecoveryRequest(TelegramLoginPayload):
    installation_id: UUID
    installation_secret: str = Field(min_length=32, max_length=256)
    device_name: str | None = Field(default=None, max_length=120)

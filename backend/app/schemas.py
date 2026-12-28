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

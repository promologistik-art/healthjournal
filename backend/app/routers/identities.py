import hashlib
import hmac
import time
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException

from app.config import get_settings
from app.db import get_connection
from app.dependencies import current_account
from app.schemas import TelegramLoginPayload

router = APIRouter(prefix="/identities", tags=["identities"])


def verify_telegram_login(payload: TelegramLoginPayload, bot_token: str) -> bool:
    values = payload.model_dump(exclude={"hash"}, exclude_none=True)
    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(values.items())
    )
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    expected_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected_hash, payload.hash.lower())


@router.get("")
async def list_linked_identities(
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT provider,verified_at FROM linked_identities "
        "WHERE account_id=$1 ORDER BY provider",
        account_id,
    )
    return {"items": [dict(row) for row in rows]}


@router.post("/telegram/link")
async def link_telegram_identity(
    payload: TelegramLoginPayload,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    token = get_settings().healthjournal_telegram_bot_token
    if not token:
        raise HTTPException(503, "Telegram identity linking is not configured")
    now = int(time.time())
    if payload.auth_date > now + 30 or now - payload.auth_date > 300:
        raise HTTPException(401, "Telegram login data has expired")
    if not verify_telegram_login(payload, token):
        raise HTTPException(401, "Invalid Telegram login signature")

    provider_user_id = str(payload.id)
    existing_provider = await db.fetchrow(
        "SELECT account_id FROM linked_identities "
        "WHERE provider='telegram' AND provider_user_id=$1",
        provider_user_id,
    )
    if existing_provider is not None:
        if existing_provider["account_id"] == account_id:
            return {"provider": "telegram", "status": "already_linked"}
        raise HTTPException(409, "This Telegram account is linked to another HealthJournal account")

    existing_account = await db.fetchrow(
        "SELECT provider_user_id FROM linked_identities "
        "WHERE account_id=$1 AND provider='telegram'",
        account_id,
    )
    if existing_account is not None:
        raise HTTPException(409, "A Telegram identity is already linked to this account")

    try:
        await db.execute(
            "INSERT INTO linked_identities(account_id,provider,provider_user_id,verified_at) "
            "VALUES($1,'telegram',$2,now())",
            account_id, provider_user_id,
        )
    except asyncpg.UniqueViolationError as exc:
        raise HTTPException(409, "Telegram identity is already linked") from exc
    return {"provider": "telegram", "status": "linked"}


@router.delete("/telegram")
async def unlink_telegram_identity(
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    async with db.transaction():
        linked = await db.fetchrow(
            "SELECT id FROM linked_identities "
            "WHERE account_id=$1 AND provider='telegram' FOR UPDATE",
            account_id,
        )
        if linked is None:
            raise HTTPException(404, "Telegram identity is not linked")
        count = await db.fetchval(
            "SELECT count(*) FROM linked_identities WHERE account_id=$1",
            account_id,
        )
        if count <= 1:
            raise HTTPException(
                409,
                "Link another recovery identity before removing the last one",
            )
        await db.execute("DELETE FROM linked_identities WHERE id=$1", linked["id"])
    return {"provider": "telegram", "status": "unlinked"}

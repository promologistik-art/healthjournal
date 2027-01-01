import hashlib
import hmac
import logging
import time
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from uuid import UUID, uuid4

import asyncpg
import httpx
from fastapi import APIRouter, Depends, HTTPException

from app.legacy_telegram_import import import_telegram_history
from app.config import get_settings
from app.db import get_connection
from app.dependencies import current_account
from app.schemas import TelegramLoginPayload, TelegramRecoveryRequest
from app.security import create_access_token, hash_refresh_token

router = APIRouter(prefix="/identities", tags=["identities"])
logger = logging.getLogger(__name__)


async def _safe_import_history(db: asyncpg.Connection, account_id: UUID,
                               telegram_user_id: int) -> dict:
    try:
        result = await import_telegram_history(db, account_id, telegram_user_id)
        logger.info(
            "Telegram history import finished for account=%s status=%s imported=%s skipped=%s",
            account_id, result.get("status"), result.get("imported", 0), result.get("skipped", 0),
        )
        return result
    except Exception:
        logger.exception("Telegram history import failed for account %s", account_id)
        return {"status": "unavailable", "imported": 0, "skipped": 0}


async def _resolve_telegram_username(bot_token: str, telegram_user_id: str) -> str | None:
    """Resolve a previously linked user's public username without asking them to log in again."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(
                f"https://api.telegram.org/bot{bot_token}/getChat",
                params={"chat_id": telegram_user_id},
            )
            response.raise_for_status()
            payload = response.json()
        if payload.get("ok"):
            username = payload.get("result", {}).get("username")
            if isinstance(username, str):
                return username.strip().lstrip("@") or None
    except (httpx.HTTPError, ValueError):
        logger.debug("Could not resolve linked Telegram username through Bot API")
    return None


def verify_telegram_login(payload: TelegramLoginPayload, bot_token: str) -> bool:
    values = payload.model_dump(
        include={"id", "first_name", "last_name", "username", "photo_url", "auth_date"},
        exclude_none=True,
    )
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
        "SELECT provider,provider_user_id,verified_at,provider_username FROM linked_identities "
        "WHERE account_id=$1 ORDER BY provider",
        account_id,
    )
    settings = get_settings()
    items = []
    for row in rows:
        username = row["provider_username"]
        if row["provider"] == "telegram" and not username and settings.healthjournal_telegram_bot_token:
            username = await _resolve_telegram_username(
                settings.healthjournal_telegram_bot_token, row["provider_user_id"],
            )
            if username:
                await db.execute(
                    "UPDATE linked_identities SET provider_username=$2 "
                    "WHERE account_id=$1 AND provider='telegram' AND provider_username IS NULL",
                    account_id, username,
                )
        items.append({
            "provider": row["provider"],
            "verified_at": row["verified_at"],
            "provider_username": username,
        })
    return {"items": items}


@router.get("/telegram/config")
async def telegram_login_config():
    settings = get_settings()
    username = (settings.healthjournal_telegram_bot_username or "").strip().lstrip("@")
    enabled = bool(settings.healthjournal_telegram_bot_token and username)
    return {"enabled": enabled, "bot_username": username if enabled else None}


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
            await db.execute(
                "UPDATE linked_identities SET provider_username=COALESCE($3,provider_username) "
                "WHERE provider='telegram' AND provider_user_id=$1 AND account_id=$2",
                provider_user_id, account_id, (payload.username or "").strip().lstrip("@") or None,
            )
            imported = await _safe_import_history(db, account_id, int(provider_user_id))
            return {"provider": "telegram", "status": "already_linked", "history_import": imported}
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
            "INSERT INTO linked_identities(account_id,provider,provider_user_id,provider_username,verified_at) "
            "VALUES($1,'telegram',$2,$3,now())",
            account_id, provider_user_id, (payload.username or "").strip().lstrip("@") or None,
        )
    except asyncpg.UniqueViolationError as exc:
        raise HTTPException(409, "Telegram identity is already linked") from exc
    imported = await _safe_import_history(db, account_id, int(provider_user_id))
    return {"provider": "telegram", "status": "linked", "history_import": imported}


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


@router.post("/telegram/recover")
async def recover_account_with_telegram(
    payload: TelegramRecoveryRequest,
    db: asyncpg.Connection = Depends(get_connection),
):
    settings = get_settings()
    token = settings.healthjournal_telegram_bot_token
    if not token:
        raise HTTPException(503, "Telegram account recovery is not configured")
    now = int(time.time())
    if payload.auth_date > now + 30 or now - payload.auth_date > 300:
        raise HTTPException(401, "Telegram login data has expired")
    if not verify_telegram_login(payload, token):
        raise HTTPException(401, "Invalid Telegram login signature")

    installation_hash = hashlib.sha256(
        payload.installation_secret.encode("utf-8")
    ).hexdigest()
    refresh = token_urlsafe(48)
    expires = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_ttl_days)

    async with db.transaction():
        linked = await db.fetchrow(
            "SELECT li.account_id FROM linked_identities li "
            "JOIN accounts a ON a.id=li.account_id "
            "WHERE li.provider='telegram' AND li.provider_user_id=$1 "
            "AND a.status='active' AND a.deleted_at IS NULL FOR UPDATE OF li",
            str(payload.id),
        )
        if linked is None:
            raise HTTPException(404, "No HealthJournal account is linked to this Telegram identity")
        account_id = linked["account_id"]
        await db.execute(
            "UPDATE linked_identities SET provider_username=COALESCE($2,provider_username) "
            "WHERE provider='telegram' AND provider_user_id=$1",
            str(payload.id), (payload.username or "").strip().lstrip("@") or None,
        )

        await db.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            str(payload.installation_id),
        )
        devices = await db.fetch(
            "SELECT id,account_id,installation_secret_hash,revoked_at "
            "FROM devices WHERE installation_id=$1 FOR UPDATE",
            payload.installation_id,
        )
        if len(devices) > 1:
            raise HTTPException(409, "Installation identifier is ambiguous")
        if devices:
            device = devices[0]
            if device["revoked_at"] is not None:
                raise HTTPException(409, "This installation has been revoked")
            if device["account_id"] != account_id:
                raise HTTPException(409, "This installation belongs to another HealthJournal account")
            stored_hash = device["installation_secret_hash"]
            if stored_hash is None or not hmac.compare_digest(stored_hash, installation_hash):
                raise HTTPException(409, "Installation proof is invalid")
            device_id = device["id"]
            await db.execute(
                "UPDATE devices SET device_name=COALESCE($2,device_name),last_seen_at=now() WHERE id=$1",
                device_id, payload.device_name,
            )
        else:
            device_id = uuid4()
            await db.execute(
                "INSERT INTO devices(id,account_id,installation_id,installation_secret_hash,"
                "device_name,last_seen_at) VALUES($1,$2,$3,$4,$5,now())",
                device_id, account_id, payload.installation_id, installation_hash, payload.device_name,
            )

        session_id = uuid4()
        await db.execute(
            "INSERT INTO auth_sessions(id,account_id,device_id,refresh_token_hash,expires_at) "
            "VALUES($1,$2,$3,$4,$5)",
            session_id, account_id, device_id, hash_refresh_token(refresh), expires,
        )

    imported = await _safe_import_history(db, account_id, int(payload.id))
    return {
        "history_import": imported,
        "account_id": str(account_id),
        "device_id": str(device_id),
        "session_id": str(session_id),
        "access_token": create_access_token(account_id, device_id, session_id),
        "refresh_token": refresh,
        "token_type": "Bearer",
        "expires_in": settings.access_token_ttl_minutes * 60,
    }


@router.post("/telegram/import")
async def import_linked_telegram_history(
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    linked = await db.fetchrow(
        "SELECT provider_user_id FROM linked_identities "
        "WHERE account_id=$1 AND provider='telegram'", account_id,
    )
    if linked is None:
        raise HTTPException(409, "Telegram identity is not linked to this account")
    return await _safe_import_history(db, account_id, int(linked["provider_user_id"]))

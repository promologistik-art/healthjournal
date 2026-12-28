from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from secrets import token_urlsafe
from uuid import UUID, uuid4

import asyncpg
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.db import get_connection
from app.schemas import AnonymousAccountRequest, RefreshRequest, LogoutRequest
from app.security import create_access_token, hash_refresh_token

router = APIRouter(tags=["authentication"])
bearer = HTTPBearer(auto_error=False)


def _session_response(account_id: UUID, device_id: UUID, session_id: UUID, refresh: str):
    return {
        "account_id": str(account_id),
        "device_id": str(device_id),
        "session_id": str(session_id),
        "access_token": create_access_token(account_id, device_id, session_id),
        "refresh_token": refresh,
        "token_type": "Bearer",
        "expires_in": get_settings().access_token_ttl_minutes * 60,
    }


def _installation_secret_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


@router.post("/accounts/anonymous", status_code=status.HTTP_201_CREATED)
async def create_anonymous_account(
    payload: AnonymousAccountRequest,
    connection: asyncpg.Connection = Depends(get_connection),
):
    refresh = token_urlsafe(48)
    expires = datetime.now(timezone.utc) + timedelta(days=get_settings().refresh_token_ttl_days)
    secret_hash = _installation_secret_hash(payload.installation_secret)

    async with connection.transaction():
        # Serialize first-time bootstrap attempts for this installation.
        await connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            str(payload.installation_id),
        )
        device = await connection.fetchrow(
            "SELECT id,account_id,installation_secret_hash FROM devices "
            "WHERE installation_id=$1 AND revoked_at IS NULL LIMIT 1 FOR UPDATE",
            payload.installation_id,
        )
        if device is not None:
            stored_hash = device["installation_secret_hash"]
            if stored_hash is None or not hmac.compare_digest(stored_hash, secret_hash):
                raise HTTPException(status_code=409, detail="Installation is already registered")
            account_id, device_id = device["account_id"], device["id"]
            await connection.execute(
                "UPDATE devices SET last_seen_at=now(),device_name=COALESCE($2,device_name) WHERE id=$1",
                device_id, payload.device_name,
            )
        else:
            account_id, device_id = uuid4(), uuid4()
            await connection.execute("INSERT INTO accounts(id) VALUES($1)", account_id)
            await connection.execute("INSERT INTO account_settings(account_id) VALUES($1)", account_id)
            await connection.execute(
                "INSERT INTO devices(id,account_id,installation_id,installation_secret_hash,device_name,last_seen_at) "
                "VALUES($1,$2,$3,$4,$5,now())",
                device_id, account_id, payload.installation_id, secret_hash, payload.device_name,
            )

        session_id = uuid4()
        await connection.execute(
            "INSERT INTO auth_sessions(id,account_id,device_id,refresh_token_hash,expires_at) "
            "VALUES($1,$2,$3,$4,$5)",
            session_id, account_id, device_id, hash_refresh_token(refresh), expires,
        )
    return _session_response(account_id, device_id, session_id, refresh)


@router.post("/auth/refresh")
async def refresh_session(
    payload: RefreshRequest,
    connection: asyncpg.Connection = Depends(get_connection),
):
    old_hash = hash_refresh_token(payload.refresh_token)
    new_refresh = token_urlsafe(48)
    new_expires = datetime.now(timezone.utc) + timedelta(days=get_settings().refresh_token_ttl_days)
    async with connection.transaction():
        row = await connection.fetchrow(
            "SELECT id,account_id,device_id FROM auth_sessions "
            "WHERE refresh_token_hash=$1 AND revoked_at IS NULL AND expires_at>now() FOR UPDATE",
            old_hash,
        )
        if row is None:
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
        await connection.execute("UPDATE auth_sessions SET revoked_at=now() WHERE id=$1", row["id"])
        new_id = uuid4()
        await connection.execute(
            "INSERT INTO auth_sessions(id,account_id,device_id,refresh_token_hash,expires_at) "
            "VALUES($1,$2,$3,$4,$5)",
            new_id, row["account_id"], row["device_id"], hash_refresh_token(new_refresh), new_expires,
        )
        await connection.execute("UPDATE devices SET last_seen_at=now() WHERE id=$1", row["device_id"])
    return _session_response(row["account_id"], row["device_id"], new_id, new_refresh)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: LogoutRequest, connection: asyncpg.Connection = Depends(get_connection)):
    await connection.execute(
        "UPDATE auth_sessions SET revoked_at=now() WHERE refresh_token_hash=$1 AND revoked_at IS NULL",
        hash_refresh_token(payload.refresh_token),
    )
    return None


@router.get("/account/me")
async def account_me(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    connection: asyncpg.Connection = Depends(get_connection),
):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        claims = jwt.decode(
            credentials.credentials, get_settings().jwt_secret, algorithms=["HS256"],
            options={"require": ["sub", "device_id", "session_id", "exp"]},
        )
        if claims.get("type") != "access":
            raise ValueError("Wrong token type")
        account_id, device_id, session_id = (
            UUID(claims["sub"]), UUID(claims["device_id"]), UUID(claims["session_id"])
        )
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid access token") from None

    session = await connection.fetchrow(
        "SELECT 1 FROM auth_sessions s JOIN devices d ON d.id=s.device_id "
        "JOIN accounts a ON a.id=s.account_id "
        "WHERE s.id=$1 AND s.account_id=$2 AND s.device_id=$3 "
        "AND s.revoked_at IS NULL AND s.expires_at>now() "
        "AND d.revoked_at IS NULL AND a.status='active' AND a.deleted_at IS NULL",
        session_id, account_id, device_id,
    )
    if session is None:
        raise HTTPException(status_code=401, detail="Session is no longer active")
    return {"account_id": str(account_id), "device_id": str(device_id)}

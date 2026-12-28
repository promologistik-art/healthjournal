from uuid import UUID
import jwt
import asyncpg
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.config import get_settings
from app.db import get_connection

bearer = HTTPBearer(auto_error=False)

async def current_account(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                          connection: asyncpg.Connection = Depends(get_connection)) -> tuple[UUID, UUID]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        claims = jwt.decode(credentials.credentials, get_settings().jwt_secret, algorithms=["HS256"],
                            options={"require": ["sub", "device_id", "session_id", "exp"]})
        if claims.get("type") != "access":
            raise ValueError("Wrong token type")
        account_id, device_id, session_id = UUID(claims["sub"]), UUID(claims["device_id"]), UUID(claims["session_id"])
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid access token") from None
    valid = await connection.fetchval(
        "SELECT EXISTS(SELECT 1 FROM auth_sessions s JOIN devices d ON d.id=s.device_id "
        "JOIN accounts a ON a.id=s.account_id WHERE s.id=$1 AND s.account_id=$2 AND s.device_id=$3 "
        "AND s.revoked_at IS NULL AND s.expires_at>now() AND d.revoked_at IS NULL "
        "AND a.status='active' AND a.deleted_at IS NULL)", session_id, account_id, device_id)
    if not valid:
        raise HTTPException(status_code=401, detail="Session is no longer active")
    return account_id, device_id

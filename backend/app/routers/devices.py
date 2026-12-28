from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Response

from app.db import get_connection
from app.dependencies import current_account

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("")
async def list_devices(
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, current_device_id = identity
    rows = await db.fetch(
        "SELECT id,device_name,created_at,last_seen_at,revoked_at "
        "FROM devices WHERE account_id=$1 ORDER BY last_seen_at DESC NULLS LAST,created_at DESC",
        account_id,
    )
    return {
        "items": [
            {
                **dict(row),
                "id": str(row["id"]),
                "is_current": row["id"] == current_device_id,
            }
            for row in rows
        ]
    }


@router.delete("/{device_id}", status_code=204)
async def revoke_device(
    device_id: UUID,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    async with db.transaction():
        device = await db.fetchrow(
            "SELECT id FROM devices WHERE id=$1 AND account_id=$2 AND revoked_at IS NULL FOR UPDATE",
            device_id, account_id,
        )
        if device is None:
            raise HTTPException(404, "Active device not found")
        await db.execute(
            "UPDATE devices SET revoked_at=now() WHERE id=$1 AND account_id=$2",
            device_id, account_id,
        )
        await db.execute(
            "UPDATE auth_sessions SET revoked_at=now() "
            "WHERE device_id=$1 AND account_id=$2 AND revoked_at IS NULL",
            device_id, account_id,
        )
    return Response(status_code=204)

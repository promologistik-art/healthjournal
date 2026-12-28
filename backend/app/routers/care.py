from datetime import datetime, timedelta, timezone
import hashlib
from secrets import token_urlsafe
from uuid import UUID, uuid4

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.db import get_connection
from app.dependencies import current_account
from app.schemas import (
    CareInvitationAcceptRequest,
    CareInvitationCreateRequest,
    CareInvitationDeclineRequest,
    CarePermissionsUpdateRequest,
)

router = APIRouter(prefix="/care", tags=["care"])


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def enqueue_measurement_notification(
    db: asyncpg.Connection,
    patient_account_id: UUID,
    measurement_id: UUID,
    kind: str,
) -> None:
    if kind not in {"pressure", "glucose"}:
        return
    await db.execute(
        "INSERT INTO care_notifications(relationship_id,entity_type,entity_id,notification_type) "
        "SELECT DISTINCT cr.id,'measurement'::text,$2::uuid,$3::text "
        "FROM care_relationships cr "
        "JOIN care_permissions cp ON cp.relationship_id=cr.id "
        "WHERE cr.patient_account_id=$1 AND cr.status='active' "
        "AND cp.permission IN ($4::text,'view_history') "
        "ON CONFLICT(relationship_id,entity_type,entity_id,notification_type) DO NOTHING",
        patient_account_id, measurement_id, f"new_{kind}", f"view_{kind}",
    )


@router.post("/invitations", status_code=201)
async def create_invitation(
    payload: CareInvitationCreateRequest,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    token = token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
    invitation_id = await db.fetchval(
        "INSERT INTO care_invitations(inviter_account_id,invite_token_hash,expires_at) "
        "VALUES($1,$2,$3) RETURNING id",
        account_id, _token_hash(token), expires_at,
    )
    return {
        "invitation_id": str(invitation_id),
        "token": token,
        "expires_at": expires_at,
    }


@router.post("/invitations/accept", status_code=201)
async def accept_invitation(
    payload: CareInvitationAcceptRequest,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    patient_account_id, _ = identity
    async with db.transaction():
        invitation = await db.fetchrow(
            "SELECT id,inviter_account_id,invitee_account_id,status,expires_at "
            "FROM care_invitations WHERE invite_token_hash=$1 FOR UPDATE",
            _token_hash(payload.token),
        )
        if invitation is None:
            raise HTTPException(404, "Invitation not found")
        if invitation["inviter_account_id"] == patient_account_id:
            raise HTTPException(409, "You cannot accept your own invitation")
        if invitation["status"] != "pending":
            raise HTTPException(409, "Invitation is no longer pending")
        if invitation["expires_at"] <= datetime.now(timezone.utc):
            raise HTTPException(410, "Invitation has expired")
        if invitation["invitee_account_id"] not in (None, patient_account_id):
            raise HTTPException(409, "Invitation was already addressed to another account")
        existing = await db.fetchval(
            "SELECT id FROM care_relationships WHERE mentor_account_id=$1 AND patient_account_id=$2",
            invitation["inviter_account_id"], patient_account_id,
        )
        if existing is not None:
            raise HTTPException(409, "A care relationship already exists")

        await db.execute(
            "UPDATE care_invitations SET invitee_account_id=$2,status='accepted',responded_at=now() "
            "WHERE id=$1",
            invitation["id"], patient_account_id,
        )
        relationship_id = uuid4()
        await db.execute(
            "INSERT INTO care_relationships(id,mentor_account_id,patient_account_id,invitation_id) "
            "VALUES($1,$2,$3,$4)",
            relationship_id, invitation["inviter_account_id"], patient_account_id, invitation["id"],
        )
        for permission in sorted(set(payload.permissions)):
            await db.execute(
                "INSERT INTO care_permissions(relationship_id,permission) VALUES($1,$2)",
                relationship_id, permission,
            )
    return {
        "relationship_id": str(relationship_id),
        "mentor_account_id": str(invitation["inviter_account_id"]),
        "patient_account_id": str(patient_account_id),
        "permissions": sorted(set(payload.permissions)),
        "status": "active",
    }


@router.post("/invitations/decline")
async def decline_invitation(
    payload: CareInvitationDeclineRequest,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    async with db.transaction():
        invitation = await db.fetchrow(
            "SELECT id,inviter_account_id,status,expires_at FROM care_invitations "
            "WHERE invite_token_hash=$1 FOR UPDATE",
            _token_hash(payload.token),
        )
        if invitation is None:
            raise HTTPException(404, "Invitation not found")
        if invitation["inviter_account_id"] == account_id:
            raise HTTPException(409, "You cannot decline your own invitation")
        if invitation["status"] != "pending":
            raise HTTPException(409, "Invitation is no longer pending")
        if invitation["expires_at"] <= datetime.now(timezone.utc):
            raise HTTPException(410, "Invitation has expired")
        await db.execute(
            "UPDATE care_invitations SET invitee_account_id=$2,status='declined',responded_at=now() "
            "WHERE id=$1",
            invitation["id"], account_id,
        )
    return {"status": "declined"}


@router.get("/relationships")
async def list_relationships(
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT cr.id,cr.mentor_account_id,cr.patient_account_id,cr.status,cr.created_at,"
        "cp.permission FROM care_relationships cr "
        "LEFT JOIN care_permissions cp ON cp.relationship_id=cr.id "
        "WHERE cr.mentor_account_id=$1 OR cr.patient_account_id=$1 "
        "ORDER BY cr.created_at DESC,cp.permission",
        account_id,
    )
    relationships = {}
    for row in rows:
        key = str(row["id"])
        item = relationships.setdefault(key, {
            "relationship_id": key,
            "mentor_account_id": str(row["mentor_account_id"]),
            "patient_account_id": str(row["patient_account_id"]),
            "role": "mentor" if row["mentor_account_id"] == account_id else "patient",
            "status": row["status"],
            "created_at": row["created_at"],
            "permissions": [],
        })
        if row["permission"]:
            item["permissions"].append(row["permission"])
    return {"items": list(relationships.values())}


@router.patch("/relationships/{relationship_id}/permissions")
async def update_permissions(
    relationship_id: UUID,
    payload: CarePermissionsUpdateRequest,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    permissions = sorted(set(payload.permissions))
    async with db.transaction():
        relationship = await db.fetchrow(
            "SELECT id FROM care_relationships WHERE id=$1 AND patient_account_id=$2 "
            "AND status='active' FOR UPDATE",
            relationship_id, account_id,
        )
        if relationship is None:
            raise HTTPException(404, "Active patient relationship not found")
        await db.execute(
            "DELETE FROM care_permissions WHERE relationship_id=$1", relationship_id,
        )
        for permission in permissions:
            await db.execute(
                "INSERT INTO care_permissions(relationship_id,permission) VALUES($1,$2)",
                relationship_id, permission,
            )
        await db.execute(
            "UPDATE care_notifications n SET status='failed',locked_until=NULL "
            "WHERE n.relationship_id=$1 AND n.status IN ('pending','processing') "
            "AND NOT EXISTS (SELECT 1 FROM care_permissions cp "
            "WHERE cp.relationship_id=n.relationship_id AND cp.permission IN ("
            "CASE n.notification_type WHEN 'new_pressure' THEN 'view_pressure' "
            "WHEN 'new_glucose' THEN 'view_glucose' ELSE 'view_history' END,'view_history'))",
            relationship_id,
        )
    return {"relationship_id": str(relationship_id), "permissions": permissions}


@router.delete("/relationships/{relationship_id}", status_code=204)
async def revoke_relationship(
    relationship_id: UUID,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, _ = identity
    result = await db.execute(
        "UPDATE care_relationships SET status='revoked',revoked_at=now() "
        "WHERE id=$1 AND (mentor_account_id=$2 OR patient_account_id=$2) AND status='active'",
        relationship_id, account_id,
    )
    if result.endswith(" 0"):
        raise HTTPException(404, "Active care relationship not found")
    await db.execute(
        "UPDATE care_notifications SET status='failed',locked_until=NULL "
        "WHERE relationship_id=$1 AND status IN ('pending','processing')",
        relationship_id,
    )
    return Response(status_code=204)


@router.get("/relationships/{relationship_id}/measurements")
async def list_patient_measurements(
    relationship_id: UUID,
    kind: str | None = Query(default=None, pattern="^(pressure|glucose)$"),
    limit: int = Query(default=100, ge=1, le=500),
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    mentor_account_id, _ = identity
    relationship = await db.fetchrow(
        "SELECT patient_account_id FROM care_relationships "
        "WHERE id=$1 AND mentor_account_id=$2 AND status='active'",
        relationship_id, mentor_account_id,
    )
    if relationship is None:
        raise HTTPException(404, "Active mentor relationship not found")
    permissions = await db.fetch(
        "SELECT permission FROM care_permissions WHERE relationship_id=$1",
        relationship_id,
    )
    granted = {row["permission"] for row in permissions}
    if kind is None:
        allowed = "view_history" in granted
    else:
        allowed = "view_history" in granted or f"view_{kind}" in granted
    if not allowed:
        raise HTTPException(403, "The patient has not granted this data permission")

    rows = await db.fetch(
        "SELECT m.id,m.kind,m.measured_at,m.comment,m.revision,p.systolic,p.diastolic,p.pulse,"
        "g.value,g.unit,g.measurement_context FROM measurements m "
        "LEFT JOIN pressure_details p ON p.measurement_id=m.id "
        "LEFT JOIN glucose_details g ON g.measurement_id=m.id "
        "WHERE m.account_id=$1 AND m.deleted_at IS NULL "
        "AND ($2::text IS NULL OR m.kind=$2) "
        "ORDER BY m.measured_at DESC LIMIT $3",
        relationship["patient_account_id"], kind, limit,
    )
    return {"items": [dict(row) for row in rows]}


@router.get("/notifications")
async def list_pending_notifications(
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    mentor_account_id, _ = identity
    rows = await db.fetch(
        "SELECT n.id,n.entity_type,n.entity_id,n.notification_type,n.created_at "
        "FROM care_notifications n JOIN care_relationships cr ON cr.id=n.relationship_id "
        "WHERE cr.mentor_account_id=$1 AND cr.status='active' AND n.status='pending' "
        "AND EXISTS (SELECT 1 FROM care_permissions cp WHERE cp.relationship_id=cr.id "
        "AND cp.permission IN (CASE n.notification_type "
        "WHEN 'new_pressure' THEN 'view_pressure' WHEN 'new_glucose' THEN 'view_glucose' "
        "ELSE 'view_history' END,'view_history')) "
        "ORDER BY n.created_at",
        mentor_account_id,
    )
    return {"items": [dict(row) for row in rows]}

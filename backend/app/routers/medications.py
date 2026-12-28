from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
import asyncpg
from app.db import get_connection
from app.dependencies import current_account
from app.journal_schemas import MedicationCreate, MedicationEntryCreate

router = APIRouter(tags=["medications"])

@router.post("/medications", status_code=201)
async def create_medication(payload: MedicationCreate, identity=Depends(current_account),
                            db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    await db.execute(
        "INSERT INTO medications(id,account_id,name,form,default_dose_unit,notes) VALUES($1,$2,$3,$4,$5,$6)",
        payload.id, account_id, payload.name.strip(), payload.form, payload.default_dose_unit, payload.notes)
    return {"id": str(payload.id), "name": payload.name.strip()}

@router.get("/medications")
async def list_medications(identity=Depends(current_account), db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT id,name,form,default_dose_unit,notes,created_at,updated_at "
        "FROM medications WHERE account_id=$1 AND deleted_at IS NULL ORDER BY lower(name)", account_id)
    return {"items": [dict(row) for row in rows]}

@router.delete("/medications/{medication_id}", status_code=204)
async def archive_medication(medication_id: UUID, identity=Depends(current_account),
                             db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    result = await db.execute(
        "UPDATE medications SET deleted_at=now(),updated_at=now() "
        "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL", medication_id, account_id)
    if result.endswith(" 0"):
        raise HTTPException(404, "Medication not found")
    return Response(status_code=204)

@router.post("/medication-entries", status_code=201)
async def add_medication_entry(payload: MedicationEntryCreate, identity=Depends(current_account),
                               db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        medication = await db.fetchrow(
            "SELECT name,default_dose_unit FROM medications "
            "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL", payload.medication_id, account_id)
        if medication is None:
            raise HTTPException(404, "Medication not found")
        unit = payload.dose_unit or medication["default_dose_unit"]
        await db.execute(
            "INSERT INTO medication_entries(id,account_id,medication_id,medication_name_snapshot,"
            "dose,dose_unit,taken_at,comment) VALUES($1,$2,$3,$4,$5,$6,$7,$8)",
            payload.id, account_id, payload.medication_id, medication["name"],
            payload.dose, unit, payload.taken_at, payload.comment)
        seq = await db.fetchval(
            "UPDATE accounts SET sync_version=sync_version+1,updated_at=now() "
            "WHERE id=$1 RETURNING sync_version", account_id)
        await db.execute(
            "INSERT INTO sync_changes(account_id,sequence,entity_type,entity_id,revision,operation) "
            "VALUES($1,$2,'medication_entry',$3,1,'upsert')", account_id, seq, payload.id)
    return {"id": str(payload.id), "medication_name": medication["name"], "revision": 1}

@router.get("/medication-entries")
async def list_medication_entries(limit: int = Query(default=100, ge=1, le=500),
                                  before: str | None = None,
                                  identity=Depends(current_account),
                                  db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT id,medication_id,medication_name_snapshot,dose,dose_unit,taken_at,comment,revision "
        "FROM medication_entries WHERE account_id=$1 AND deleted_at IS NULL "
        "AND ($2::timestamptz IS NULL OR taken_at<$2::timestamptz) "
        "ORDER BY taken_at DESC LIMIT $3", account_id, before, limit)
    return {"items": [dict(row) for row in rows]}

@router.delete("/medication-entries/{entry_id}", status_code=204)
async def delete_medication_entry(entry_id: UUID, expected_revision: int = Query(default=1, ge=1),
                                  identity=Depends(current_account),
                                  db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        row = await db.fetchrow(
            "SELECT revision FROM medication_entries WHERE id=$1 AND account_id=$2 "
            "AND deleted_at IS NULL FOR UPDATE", entry_id, account_id)
        if row is None:
            raise HTTPException(404, "Medication entry not found")
        if row["revision"] != expected_revision:
            raise HTTPException(409, "Revision conflict")
        revision = expected_revision + 1
        await db.execute(
            "UPDATE medication_entries SET deleted_at=now(),revision=$3,updated_at=now() "
            "WHERE id=$1 AND account_id=$2", entry_id, account_id, revision)
        seq = await db.fetchval(
            "UPDATE accounts SET sync_version=sync_version+1 WHERE id=$1 RETURNING sync_version", account_id)
        await db.execute(
            "INSERT INTO sync_changes(account_id,sequence,entity_type,entity_id,revision,operation) "
            "VALUES($1,$2,'medication_entry',$3,$4,'delete')", account_id, seq, entry_id, revision)
    return Response(status_code=204)

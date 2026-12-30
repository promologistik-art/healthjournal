from datetime import datetime
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.db import get_connection
from app.dependencies import current_account
from app.journal_schemas import MedicationCreate, MedicationPatch, MedicationEntryCreate, MedicationEntryPatch

router = APIRouter(tags=["medications"])


async def _record_change(db: asyncpg.Connection, account_id: UUID, entity_type: str,
                         entity_id: UUID, revision: int, operation: str = "upsert") -> None:
    sequence = await db.fetchval(
        "UPDATE accounts SET sync_version=sync_version+1,updated_at=now() "
        "WHERE id=$1 RETURNING sync_version", account_id,
    )
    await db.execute(
        "INSERT INTO sync_changes(account_id,sequence,entity_type,entity_id,revision,operation) "
        "VALUES($1,$2,$3,$4,$5,$6)",
        account_id, sequence, entity_type, entity_id, revision, operation,
    )


@router.post("/medications", status_code=201)
async def create_medication(payload: MedicationCreate, identity=Depends(current_account),
                            db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    name = payload.name.strip()
    async with db.transaction():
        await db.execute(
            "INSERT INTO medications(id,account_id,name,form,default_dose_unit,notes) "
            "VALUES($1,$2,$3,$4,$5,$6)",
            payload.id, account_id, name, payload.form, payload.default_dose_unit, payload.notes,
        )
        await _record_change(db, account_id, "medication", payload.id, 1)
    return {"id": str(payload.id), "name": name, "revision": 1}


@router.patch("/medications/{medication_id}")
async def edit_medication(medication_id: UUID, payload: MedicationPatch,
                          identity=Depends(current_account),
                          db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    values = payload.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(422, "At least one field must be provided")
    if "name" in values:
        values["name"] = values["name"].strip()
        if not values["name"]:
            raise HTTPException(422, "Medication name cannot be empty")
    columns = {"name": "name", "form": "form", "default_dose_unit": "default_dose_unit", "notes": "notes"}
    assignments = ", ".join(f"{columns[key]}=${index + 2}" for index, key in enumerate(values))
    async with db.transaction():
        result = await db.execute(
            f"UPDATE medications SET {assignments},updated_at=now() "
            "WHERE id=$1 AND account_id=$" + str(len(values) + 2) + " AND deleted_at IS NULL",
            medication_id, *values.values(), account_id,
        )
        if result.endswith(" 0"):
            raise HTTPException(404, "Medication not found")
        await _record_change(db, account_id, "medication", medication_id, 1)
    return {"id": str(medication_id), "status": "updated"}


@router.get("/medications")
async def list_medications(identity=Depends(current_account), db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT id,name,form,default_dose_unit,notes,created_at,updated_at "
        "FROM medications WHERE account_id=$1 AND deleted_at IS NULL ORDER BY lower(name)",
        account_id,
    )
    return {"items": [dict(row) for row in rows]}


@router.delete("/medications/{medication_id}", status_code=204)
async def archive_medication(medication_id: UUID, identity=Depends(current_account),
                             db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        result = await db.execute(
            "UPDATE medications SET deleted_at=now(),updated_at=now() "
            "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL",
            medication_id, account_id,
        )
        if result.endswith(" 0"):
            raise HTTPException(404, "Medication not found")
        await _record_change(db, account_id, "medication", medication_id, 1, "delete")
    return Response(status_code=204)


@router.post("/medication-entries", status_code=201)
async def add_medication_entry(payload: MedicationEntryCreate, identity=Depends(current_account),
                               db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        medication = await db.fetchrow(
            "SELECT name,default_dose_unit FROM medications "
            "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL",
            payload.medication_id, account_id,
        )
        if medication is None:
            raise HTTPException(404, "Medication not found")
        unit = payload.dose_unit or medication["default_dose_unit"]
        await db.execute(
            "INSERT INTO medication_entries(id,account_id,medication_id,medication_name_snapshot,"
            "dose,dose_unit,taken_at,comment) VALUES($1,$2,$3,$4,$5,$6,$7,$8)",
            payload.id, account_id, payload.medication_id, medication["name"],
            payload.dose, unit, payload.taken_at, payload.comment,
        )
        await _record_change(db, account_id, "medication_entry", payload.id, 1)
    return {"id": str(payload.id), "medication_name": medication["name"], "revision": 1}


@router.get("/medication-entries")
async def list_medication_entries(limit: int = Query(default=100, ge=1, le=500),
                                  before: datetime | None = None,
                                  identity=Depends(current_account),
                                  db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT id,medication_id,medication_name_snapshot,dose,dose_unit,taken_at,comment,revision "
        "FROM medication_entries WHERE account_id=$1 AND deleted_at IS NULL "
        "AND ($2::timestamptz IS NULL OR taken_at<$2) ORDER BY taken_at DESC LIMIT $3",
        account_id, before, limit,
    )
    return {"items": [dict(row) for row in rows]}


@router.patch("/medication-entries/{entry_id}")
async def edit_medication_entry(entry_id: UUID, payload: MedicationEntryPatch,
                                expected_revision: int = Query(ge=1),
                                identity=Depends(current_account),
                                db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    values = payload.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(422, "At least one field must be provided")
    if "taken_at" in values and values["taken_at"] is None:
        raise HTTPException(422, "Taken time cannot be null")
    async with db.transaction():
        row = await db.fetchrow(
            "SELECT revision FROM medication_entries WHERE id=$1 AND account_id=$2 "
            "AND deleted_at IS NULL FOR UPDATE", entry_id, account_id,
        )
        if row is None:
            raise HTTPException(404, "Medication entry not found")
        if row["revision"] != expected_revision:
            raise HTTPException(409, "Revision conflict")
        columns = {"taken_at": "taken_at", "dose": "dose", "dose_unit": "dose_unit", "comment": "comment"}
        assignments = ", ".join(
            f"{columns[key]}=${index + 2}" for index, key in enumerate(values)
        )
        revision = expected_revision + 1
        await db.execute(
            f"UPDATE medication_entries SET {assignments},revision=${len(values) + 2},updated_at=now() "
            "WHERE id=$1 AND account_id=$" + str(len(values) + 3),
            entry_id, *values.values(), revision, account_id,
        )
        await _record_change(db, account_id, "medication_entry", entry_id, revision)
    return {"id": str(entry_id), "revision": revision}


@router.delete("/medication-entries/{entry_id}", status_code=204)
async def delete_medication_entry(entry_id: UUID, expected_revision: int = Query(ge=1),
                                  identity=Depends(current_account),
                                  db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        row = await db.fetchrow(
            "SELECT revision FROM medication_entries WHERE id=$1 AND account_id=$2 "
            "AND deleted_at IS NULL FOR UPDATE", entry_id, account_id,
        )
        if row is None:
            raise HTTPException(404, "Medication entry not found")
        if row["revision"] != expected_revision:
            raise HTTPException(409, "Revision conflict")
        revision = expected_revision + 1
        await db.execute(
            "UPDATE medication_entries SET deleted_at=now(),revision=$3,updated_at=now() "
            "WHERE id=$1 AND account_id=$2", entry_id, account_id, revision,
        )
        await _record_change(db, account_id, "medication_entry", entry_id, revision, "delete")
    return Response(status_code=204)

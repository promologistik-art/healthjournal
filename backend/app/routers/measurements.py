from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.db import get_connection
from app.dependencies import current_account
from app.journal_schemas import GlucoseCreate, MeasurementPatch, PressureCreate
from app.routers.care import enqueue_measurement_notification

router = APIRouter(prefix="/measurements", tags=["measurements"])


async def _record_change(db: asyncpg.Connection, account_id: UUID, entity_id: UUID,
                         revision: int, operation: str = "upsert") -> None:
    sequence = await db.fetchval(
        "UPDATE accounts SET sync_version=sync_version+1,updated_at=now() "
        "WHERE id=$1 RETURNING sync_version", account_id,
    )
    await db.execute(
        "INSERT INTO sync_changes(account_id,sequence,entity_type,entity_id,revision,operation) "
        "VALUES($1,$2,'measurement',$3,$4,$5)",
        account_id, sequence, entity_id, revision, operation,
    )


@router.post("/pressure", status_code=201)
async def add_pressure(payload: PressureCreate, identity=Depends(current_account),
                       db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        await db.execute(
            "INSERT INTO measurements(id,account_id,kind,measured_at,comment) VALUES($1,$2,'pressure',$3,$4)",
            payload.id, account_id, payload.measured_at, payload.comment,
        )
        await db.execute(
            "INSERT INTO pressure_details(measurement_id,systolic,diastolic,pulse) VALUES($1,$2,$3,$4)",
            payload.id, payload.systolic, payload.diastolic, payload.pulse,
        )
        await _record_change(db, account_id, payload.id, 1)
        await enqueue_measurement_notification(db, account_id, payload.id, "pressure")
    return {"id": str(payload.id), "kind": "pressure", "revision": 1}


@router.post("/glucose", status_code=201)
async def add_glucose(payload: GlucoseCreate, identity=Depends(current_account),
                      db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        await db.execute(
            "INSERT INTO measurements(id,account_id,kind,measured_at,comment) VALUES($1,$2,'glucose',$3,$4)",
            payload.id, account_id, payload.measured_at, payload.comment,
        )
        await db.execute(
            "INSERT INTO glucose_details(measurement_id,value,unit,measurement_context) VALUES($1,$2,$3,$4)",
            payload.id, payload.value, payload.unit, payload.measurement_context,
        )
        await _record_change(db, account_id, payload.id, 1)
        await enqueue_measurement_notification(db, account_id, payload.id, "glucose")
    return {"id": str(payload.id), "kind": "glucose", "revision": 1}


@router.get("")
async def list_measurements(kind: str | None = Query(default=None, pattern="^(pressure|glucose)$"),
                            limit: int = Query(default=100, ge=1, le=500), before: str | None = None,
                            identity=Depends(current_account),
                            db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT m.id,m.kind,m.measured_at,m.comment,m.revision,p.systolic,p.diastolic,p.pulse,"
        "g.value,g.unit,g.measurement_context FROM measurements m "
        "LEFT JOIN pressure_details p ON p.measurement_id=m.id "
        "LEFT JOIN glucose_details g ON g.measurement_id=m.id "
        "WHERE m.account_id=$1 AND m.deleted_at IS NULL AND ($2::text IS NULL OR m.kind=$2) "
        "AND ($3::timestamptz IS NULL OR m.measured_at<$3::timestamptz) "
        "ORDER BY m.measured_at DESC LIMIT $4",
        account_id, kind, before, limit,
    )
    return {"items": [dict(row) for row in rows]}


@router.patch("/{measurement_id}")
async def edit_measurement(measurement_id: UUID, payload: MeasurementPatch,
                           expected_revision: int = Query(ge=1),
                           identity=Depends(current_account),
                           db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    values = payload.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(422, "At least one field must be provided")
    if "measured_at" in values and values["measured_at"] is None:
        raise HTTPException(422, "Measured time cannot be null")

    async with db.transaction():
        row = await db.fetchrow(
            "SELECT kind,revision FROM measurements "
            "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL FOR UPDATE",
            measurement_id, account_id,
        )
        if row is None:
            raise HTTPException(404, "Measurement not found")
        if row["revision"] != expected_revision:
            raise HTTPException(409, "Revision conflict; reload before editing")

        kind = row["kind"]
        common_columns = {"measured_at": "measured_at", "comment": "comment"}
        pressure_columns = {"systolic": "systolic", "diastolic": "diastolic", "pulse": "pulse"}
        glucose_columns = {
            "value": "value", "unit": "unit", "measurement_context": "measurement_context",
        }
        detail_columns = pressure_columns if kind == "pressure" else glucose_columns
        if set(values) - set(common_columns) - set(detail_columns):
            raise HTTPException(422, "Fields do not match measurement type")

        if set(values) & set(detail_columns):
            if kind == "pressure":
                current = await db.fetchrow(
                    "SELECT systolic,diastolic,pulse FROM pressure_details WHERE measurement_id=$1",
                    measurement_id,
                )
            else:
                current = await db.fetchrow(
                    "SELECT value,unit,measurement_context FROM glucose_details WHERE measurement_id=$1",
                    measurement_id,
                )
            merged = dict(current)
            merged.update({key: value for key, value in values.items() if key in detail_columns})
            if kind == "pressure":
                if merged["systolic"] is None or merged["diastolic"] is None:
                    raise HTTPException(422, "Systolic and diastolic values are required")
                if merged["systolic"] <= merged["diastolic"]:
                    raise HTTPException(422, "Systolic pressure must be greater than diastolic")
            elif merged["value"] is None or merged["unit"] is None:
                raise HTTPException(422, "Glucose value and unit are required")

        common = {key: value for key, value in values.items() if key in common_columns}
        if common:
            assignments = ", ".join(
                f"{common_columns[key]}=${index + 2}" for index, key in enumerate(common)
            )
            await db.execute(
                f"UPDATE measurements SET {assignments},revision=revision+1,updated_at=now() WHERE id=$1",
                measurement_id, *common.values(),
            )
        else:
            await db.execute(
                "UPDATE measurements SET revision=revision+1,updated_at=now() WHERE id=$1",
                measurement_id,
            )

        details = {key: value for key, value in values.items() if key in detail_columns}
        if details:
            assignments = ", ".join(
                f"{detail_columns[key]}=${index + 2}" for index, key in enumerate(details)
            )
            table = "pressure_details" if kind == "pressure" else "glucose_details"
            await db.execute(
                f"UPDATE {table} SET {assignments} WHERE measurement_id=$1",
                measurement_id, *details.values(),
            )

        revision = expected_revision + 1
        await _record_change(db, account_id, measurement_id, revision)
    return {"id": str(measurement_id), "revision": revision}


@router.delete("/{measurement_id}", status_code=204)
async def delete_measurement(measurement_id: UUID, expected_revision: int = Query(ge=1),
                             identity=Depends(current_account),
                             db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    async with db.transaction():
        row = await db.fetchrow(
            "SELECT revision FROM measurements WHERE id=$1 AND account_id=$2 "
            "AND deleted_at IS NULL FOR UPDATE", measurement_id, account_id,
        )
        if row is None:
            raise HTTPException(404, "Measurement not found")
        if row["revision"] != expected_revision:
            raise HTTPException(409, "Revision conflict; reload before deleting")
        revision = expected_revision + 1
        await db.execute(
            "UPDATE measurements SET deleted_at=now(),revision=$3,updated_at=now() WHERE id=$1 AND account_id=$2",
            measurement_id, account_id, revision,
        )
        await _record_change(db, account_id, measurement_id, revision, "delete")
    return Response(status_code=204)

from datetime import datetime, timezone
import json
from decimal import Decimal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import get_connection
from app.dependencies import current_account
from app.schemas import SyncAckRequest, SyncConflictResolveRequest, SyncPushRequest
from app.routers.care import enqueue_measurement_notification

router = APIRouter(prefix="/sync", tags=["sync"])


def _timestamp(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    raise ValueError("Invalid timestamp")


async def _snapshot(db: asyncpg.Connection, account_id: UUID, entity_type: str, entity_id: UUID):
    if entity_type == "measurement":
        row = await db.fetchrow(
            "SELECT m.id,m.kind,m.measured_at,m.comment,m.revision,m.deleted_at,"
            "p.systolic,p.diastolic,p.pulse,g.value,g.unit,g.measurement_context "
            "FROM measurements m LEFT JOIN pressure_details p ON p.measurement_id=m.id "
            "LEFT JOIN glucose_details g ON g.measurement_id=m.id "
            "WHERE m.id=$1 AND m.account_id=$2", entity_id, account_id,
        )
    elif entity_type == "medication":
        row = await db.fetchrow(
            "SELECT id,name,form,default_dose_unit,notes,deleted_at,updated_at "
            "FROM medications WHERE id=$1 AND account_id=$2", entity_id, account_id,
        )
    else:
        row = await db.fetchrow(
            "SELECT id,medication_id,medication_name_snapshot,dose,dose_unit,taken_at,"
            "comment,revision,deleted_at FROM medication_entries "
            "WHERE id=$1 AND account_id=$2", entity_id, account_id,
        )
    return dict(row) if row else None


async def _record_change(db: asyncpg.Connection, account_id: UUID, entity_type: str,
                         entity_id: UUID, revision: int, operation: str):
    sequence = await db.fetchval(
        "UPDATE accounts SET sync_version=sync_version+1,updated_at=now() "
        "WHERE id=$1 RETURNING sync_version", account_id,
    )
    await db.execute(
        "INSERT INTO sync_changes(account_id,sequence,entity_type,entity_id,revision,operation) "
        "VALUES($1,$2,$3,$4,$5,$6)",
        account_id, sequence, entity_type, entity_id, revision, operation,
    )
    return sequence


@router.post("/push")
async def push_mutations(payload: SyncPushRequest, identity=Depends(current_account),
                         db: asyncpg.Connection = Depends(get_connection)):
    account_id, device_id = identity
    results = []
    for mutation in payload.mutations:
        async with db.transaction():
            await db.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                f"{account_id}:{mutation.operation_id}",
            )
            previous = await db.fetchrow(
                "SELECT sm.result_revision,sm.entity_type,sm.entity_id,sm.payload,sm.operation,sm.base_revision,"
                "sm.result_status,sm.conflict_id,c.status AS conflict_status "
                "FROM sync_mutations sm LEFT JOIN sync_conflicts c ON c.id=sm.conflict_id "
                "WHERE sm.account_id=$1 AND sm.operation_id=$2",
                account_id, mutation.operation_id,
            )
            if previous is not None:
                previous_payload = previous["payload"]
                if isinstance(previous_payload, str):
                    previous_payload = json.loads(previous_payload)
                if (previous["entity_type"] != mutation.entity_type
                        or previous["entity_id"] != mutation.entity_id
                        or previous_payload != mutation.payload
                        or previous["operation"] != mutation.operation
                        or previous["base_revision"] != mutation.base_revision):
                    raise HTTPException(409, "Idempotency key was reused for a different mutation")
                if (previous["result_status"] == "conflict"
                        and previous["conflict_id"] is not None
                        and previous["conflict_status"] != "resolved"):
                    server_data = await _snapshot(db, account_id, mutation.entity_type, mutation.entity_id)
                    results.append({
                        "operation_id": str(mutation.operation_id),
                        "status": "conflict",
                        "conflict_id": str(previous["conflict_id"]),
                        "server_revision": previous["result_revision"],
                        "server_data": server_data,
                    })
                else:
                    duplicate_revision = previous["result_revision"]
                    if previous["result_status"] == "conflict":
                        latest = await _snapshot(
                            db, account_id, mutation.entity_type, mutation.entity_id,
                        )
                        duplicate_revision = latest.get("revision", 1) if latest else previous["result_revision"]
                    results.append({
                        "operation_id": str(mutation.operation_id),
                        "status": "duplicate",
                        "revision": duplicate_revision,
                    })
                continue

            current = await _snapshot(db, account_id, mutation.entity_type, mutation.entity_id)
            if mutation.operation == "delete":
                if current is None or current.get("deleted_at") is not None:
                    results.append({"operation_id": str(mutation.operation_id), "status": "not_found"})
                    continue
                if mutation.base_revision is None or current.get("revision", 1) != mutation.base_revision:
                    server_revision = current.get("revision", 1)
                    conflict_id = await db.fetchval(
                        "INSERT INTO sync_conflicts(account_id,device_id,entity_type,entity_id,"
                        "server_revision,client_revision,client_payload,server_payload) "
                        "VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb) RETURNING id",
                        account_id, device_id, mutation.entity_type, mutation.entity_id,
                        server_revision, mutation.base_revision or 0,
                        json.dumps({
                            "operation": mutation.operation,
                            "base_revision": mutation.base_revision,
                            "payload": mutation.payload,
                        }, sort_keys=True),
                        json.dumps(current, default=str, sort_keys=True),
                    )
                    await db.execute(
                        "INSERT INTO sync_mutations(account_id,operation_id,entity_type,entity_id,payload,"
                        "result_revision,operation,base_revision,result_status,conflict_id) "
                        "VALUES($1,$2,$3,$4,$5::jsonb,$6,$7,$8,'conflict',$9)",
                        account_id, mutation.operation_id, mutation.entity_type, mutation.entity_id,
                        json.dumps(mutation.payload, sort_keys=True), server_revision,
                        mutation.operation, mutation.base_revision, conflict_id,
                    )
                    results.append({
                        "operation_id": str(mutation.operation_id),
                        "status": "conflict",
                        "conflict_id": str(conflict_id),
                        "server_revision": server_revision,
                        "server_data": current,
                    })
                    continue
                revision = current.get("revision", 1) + 1
                if mutation.entity_type == "measurement":
                    await db.execute(
                        "UPDATE measurements SET deleted_at=now(),revision=$3,updated_at=now() "
                        "WHERE id=$1 AND account_id=$2", mutation.entity_id, account_id, revision,
                    )
                elif mutation.entity_type == "medication_entry":
                    await db.execute(
                        "UPDATE medication_entries SET deleted_at=now(),revision=$3,updated_at=now() "
                        "WHERE id=$1 AND account_id=$2", mutation.entity_id, account_id, revision,
                    )
                else:
                    await db.execute(
                        "UPDATE medications SET deleted_at=now(),updated_at=now() "
                        "WHERE id=$1 AND account_id=$2", mutation.entity_id, account_id,
                    )
                operation = "delete"
            else:
                data = mutation.payload
                if current is not None:
                    server_revision = current.get("revision", 1)
                    conflict_id = await db.fetchval(
                        "INSERT INTO sync_conflicts(account_id,device_id,entity_type,entity_id,"
                        "server_revision,client_revision,client_payload,server_payload) "
                        "VALUES($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb) RETURNING id",
                        account_id, device_id, mutation.entity_type, mutation.entity_id,
                        server_revision, mutation.base_revision or 0,
                        json.dumps({
                            "operation": mutation.operation,
                            "base_revision": mutation.base_revision,
                            "payload": mutation.payload,
                        }, sort_keys=True),
                        json.dumps(current, default=str, sort_keys=True),
                    )
                    await db.execute(
                        "INSERT INTO sync_mutations(account_id,operation_id,entity_type,entity_id,payload,"
                        "result_revision,operation,base_revision,result_status,conflict_id) "
                        "VALUES($1,$2,$3,$4,$5::jsonb,$6,$7,$8,'conflict',$9)",
                        account_id, mutation.operation_id, mutation.entity_type, mutation.entity_id,
                        json.dumps(mutation.payload, sort_keys=True), server_revision,
                        mutation.operation, mutation.base_revision, conflict_id,
                    )
                    results.append({
                        "operation_id": str(mutation.operation_id),
                        "status": "conflict",
                        "conflict_id": str(conflict_id),
                        "server_revision": server_revision,
                        "server_data": current,
                    })
                    continue
                if mutation.entity_type == "measurement":
                    kind = data.get("kind")
                    measured_at = _timestamp(data.get("measured_at"))
                    await db.execute(
                        "INSERT INTO measurements(id,account_id,kind,measured_at,comment) "
                        "VALUES($1,$2,$3,$4,$5)",
                        mutation.entity_id, account_id, kind, measured_at, data.get("comment"),
                    )
                    if kind == "pressure":
                        await db.execute(
                            "INSERT INTO pressure_details(measurement_id,systolic,diastolic,pulse) "
                            "VALUES($1,$2,$3,$4)",
                            mutation.entity_id, data["systolic"], data["diastolic"], data.get("pulse"),
                        )
                    elif kind == "glucose":
                        await db.execute(
                            "INSERT INTO glucose_details(measurement_id,value,unit,measurement_context) "
                            "VALUES($1,$2,$3,$4)",
                            mutation.entity_id, Decimal(str(data["value"])), data["unit"],
                            data.get("measurement_context"),
                        )
                    else:
                        raise HTTPException(422, "Unknown measurement kind")
                elif mutation.entity_type == "medication":
                    await db.execute(
                        "INSERT INTO medications(id,account_id,name,form,default_dose_unit,notes) "
                        "VALUES($1,$2,$3,$4,$5,$6)",
                        mutation.entity_id, account_id, data["name"].strip(), data.get("form"),
                        data.get("default_dose_unit"), data.get("notes"),
                    )
                else:
                    medication = await db.fetchrow(
                        "SELECT name,default_dose_unit FROM medications "
                        "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL",
                        UUID(str(data["medication_id"])), account_id,
                    )
                    if medication is None:
                        results.append({
                            "operation_id": str(mutation.operation_id),
                            "status": "dependency_missing",
                        })
                        continue
                    await db.execute(
                        "INSERT INTO medication_entries(id,account_id,medication_id,medication_name_snapshot,"
                        "dose,dose_unit,taken_at,comment) VALUES($1,$2,$3,$4,$5,$6,$7,$8)",
                        mutation.entity_id, account_id, UUID(str(data["medication_id"])),
                        medication["name"],
                        Decimal(str(data["dose"])) if data.get("dose") is not None else None,
                        data.get("dose_unit") or medication["default_dose_unit"],
                        _timestamp(data["taken_at"]), data.get("comment"),
                    )
                revision = 1
                operation = "upsert"

            await _record_change(
                db, account_id, mutation.entity_type, mutation.entity_id, revision, operation,
            )
            if mutation.entity_type == "measurement" and operation == "upsert":
                await enqueue_measurement_notification(
                    db, account_id, mutation.entity_id, mutation.payload.get("kind"),
                )
            await db.execute(
                "INSERT INTO sync_mutations(account_id,operation_id,entity_type,entity_id,payload,"
                "result_revision,operation,base_revision) "
                "VALUES($1,$2,$3,$4,$5::jsonb,$6,$7,$8)",
                account_id, mutation.operation_id, mutation.entity_type, mutation.entity_id,
                json.dumps(mutation.payload, sort_keys=True), revision,
                mutation.operation, mutation.base_revision,
            )
            results.append({
                "operation_id": str(mutation.operation_id),
                "status": "accepted",
                "revision": revision,
            })
    return {"results": results}


@router.get("/pull")
async def pull_changes(after_sequence: int = Query(default=0, ge=0),
                       limit: int = Query(default=100, ge=1, le=500),
                       identity=Depends(current_account),
                       db: asyncpg.Connection = Depends(get_connection)):
    account_id, _ = identity
    rows = await db.fetch(
        "SELECT sequence,entity_type,entity_id,revision,operation,changed_at "
        "FROM sync_changes WHERE account_id=$1 AND sequence>$2 "
        "ORDER BY sequence LIMIT $3", account_id, after_sequence, limit,
    )
    changes = []
    for row in rows:
        item = dict(row)
        item["entity_id"] = str(item["entity_id"])
        item["data"] = None
        if item["operation"] == "upsert":
            item["data"] = await _snapshot(
                db, account_id, item["entity_type"], row["entity_id"],
            )
        changes.append(item)
    next_sequence = rows[-1]["sequence"] if rows else after_sequence
    has_more = len(rows) == limit
    return {
        "changes": changes,
        "next_sequence": next_sequence,
        "has_more": has_more,
    }


@router.post("/ack")
async def acknowledge_changes(payload: SyncAckRequest, identity=Depends(current_account),
                              db: asyncpg.Connection = Depends(get_connection)):
    account_id, device_id = identity
    async with db.transaction():
        current_version = await db.fetchval(
            "SELECT sync_version FROM accounts WHERE id=$1", account_id,
        )
        if payload.sequence > current_version:
            raise HTTPException(422, "Cannot acknowledge a future sequence")
        await db.execute(
            "INSERT INTO sync_device_cursors(device_id,account_id,last_pulled_sequence,updated_at) "
            "VALUES($1,$2,$3,now()) ON CONFLICT(device_id) DO UPDATE SET "
            "last_pulled_sequence=GREATEST(sync_device_cursors.last_pulled_sequence,EXCLUDED.last_pulled_sequence),"
            "updated_at=now() WHERE sync_device_cursors.account_id=EXCLUDED.account_id",
            device_id, account_id, payload.sequence,
        )
    return {"acknowledged_sequence": payload.sequence}


@router.post("/conflicts/{conflict_id}/resolve")
async def resolve_conflict(
    conflict_id: UUID,
    payload: SyncConflictResolveRequest,
    identity=Depends(current_account),
    db: asyncpg.Connection = Depends(get_connection),
):
    account_id, device_id = identity
    async with db.transaction():
        conflict = await db.fetchrow(
            "SELECT id,entity_type,entity_id,server_revision,client_payload,server_payload,status "
            "FROM sync_conflicts WHERE id=$1 AND account_id=$2 FOR UPDATE",
            conflict_id, account_id,
        )
        if conflict is None:
            raise HTTPException(404, "Conflict not found")
        current = await _snapshot(db, account_id, conflict["entity_type"], conflict["entity_id"])
        if current is None:
            raise HTTPException(409, "Conflicting server record no longer exists")
        if conflict["status"] == "resolved":
            return {
                "status": "resolved",
                "resolution": conflict["resolution"],
                "entity_type": conflict["entity_type"],
                "entity_id": str(conflict["entity_id"]),
                "revision": current.get("revision", 1),
                "data": current,
            }

        if payload.resolution == "keep_client":
            client = conflict["client_payload"]
            if isinstance(client, str):
                client = json.loads(client)
            operation = client.get("operation", "upsert")
            data = client.get("payload") or {}
            entity_type = conflict["entity_type"]
            entity_id = conflict["entity_id"]
            current_revision = current.get("revision", 1)
            if entity_type != "medication" and current_revision != conflict["server_revision"]:
                raise HTTPException(409, "Server record changed again; refresh the conflict before resolving")
            if entity_type == "medication":
                original_server = conflict["server_payload"]
                if isinstance(original_server, str):
                    original_server = json.loads(original_server)
                original_updated_at = original_server.get("updated_at")
                if isinstance(original_updated_at, str):
                    original_updated_at = datetime.fromisoformat(
                        original_updated_at.replace("Z", "+00:00")
                    )
                if current.get("updated_at") != original_updated_at:
                    raise HTTPException(409, "Medication changed again on the server; refresh the conflict before resolving")

            if operation == "delete":
                if entity_type == "measurement":
                    revision = current_revision + 1
                    await db.execute(
                        "UPDATE measurements SET deleted_at=now(),revision=$3,updated_at=now() "
                        "WHERE id=$1 AND account_id=$2", entity_id, account_id, revision,
                    )
                elif entity_type == "medication_entry":
                    revision = current_revision + 1
                    await db.execute(
                        "UPDATE medication_entries SET deleted_at=now(),revision=$3,updated_at=now() "
                        "WHERE id=$1 AND account_id=$2", entity_id, account_id, revision,
                    )
                else:
                    revision = 1
                    await db.execute(
                        "UPDATE medications SET deleted_at=now(),updated_at=now() "
                        "WHERE id=$1 AND account_id=$2", entity_id, account_id,
                    )
                change_operation = "delete"
            elif entity_type == "measurement":
                if data.get("kind") != current.get("kind"):
                    raise HTTPException(422, "Measurement kind cannot be changed")
                revision = current_revision + 1
                await db.execute(
                    "UPDATE measurements SET measured_at=$3,comment=$4,revision=$5,deleted_at=NULL,updated_at=now() "
                    "WHERE id=$1 AND account_id=$2",
                    entity_id, account_id, _timestamp(data["measured_at"]), data.get("comment"), revision,
                )
                if data["kind"] == "pressure":
                    await db.execute(
                        "UPDATE pressure_details SET systolic=$2,diastolic=$3,pulse=$4 WHERE measurement_id=$1",
                        entity_id, data["systolic"], data["diastolic"], data.get("pulse"),
                    )
                else:
                    await db.execute(
                        "UPDATE glucose_details SET value=$2,unit=$3,measurement_context=$4 WHERE measurement_id=$1",
                        entity_id, Decimal(str(data["value"])), data["unit"], data.get("measurement_context"),
                    )
                change_operation = "upsert"
            elif entity_type == "medication":
                revision = 1
                await db.execute(
                    "UPDATE medications SET name=$3,form=$4,default_dose_unit=$5,notes=$6,"
                    "deleted_at=NULL,updated_at=now() WHERE id=$1 AND account_id=$2",
                    entity_id, account_id, data["name"].strip(), data.get("form"),
                    data.get("default_dose_unit"), data.get("notes"),
                )
                change_operation = "upsert"
            else:
                revision = current_revision + 1
                medication = await db.fetchrow(
                    "SELECT name,default_dose_unit FROM medications "
                    "WHERE id=$1 AND account_id=$2 AND deleted_at IS NULL",
                    UUID(str(data["medication_id"])), account_id,
                )
                if medication is None:
                    raise HTTPException(409, "Medication must exist before resolving this entry")
                await db.execute(
                    "UPDATE medication_entries SET medication_id=$3,medication_name_snapshot=$4,"
                    "dose=$5,dose_unit=$6,taken_at=$7,comment=$8,revision=$9,deleted_at=NULL,updated_at=now() "
                    "WHERE id=$1 AND account_id=$2",
                    entity_id, account_id, UUID(str(data["medication_id"])), medication["name"],
                    Decimal(str(data["dose"])) if data.get("dose") is not None else None,
                    data.get("dose_unit") or medication["default_dose_unit"],
                    _timestamp(data["taken_at"]), data.get("comment"), revision,
                )
                change_operation = "upsert"

            await _record_change(db, account_id, entity_type, entity_id, revision, change_operation)
        else:
            revision = current.get("revision", 1)

        await db.execute(
            "UPDATE sync_conflicts SET status='resolved',resolution=$3,resolved_at=now() "
            "WHERE id=$1 AND account_id=$2",
            conflict_id, account_id, payload.resolution,
        )
        resolved = await _snapshot(db, account_id, conflict["entity_type"], conflict["entity_id"])
    return {
        "status": "resolved",
        "resolution": payload.resolution,
        "entity_type": conflict["entity_type"],
        "entity_id": str(conflict["entity_id"]),
        "revision": revision,
        "data": resolved,
    }

from datetime import datetime, timezone
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

import asyncpg

from app.config import get_settings


BOT_TIMEZONE = ZoneInfo("Europe/Samara")


def _measured_at(row) -> datetime:
    value = datetime.combine(row["date"], row["time"])
    return value.replace(tzinfo=BOT_TIMEZONE).astimezone(timezone.utc)


def _glucose_context(glucose_type: str | None) -> str | None:
    """Map the one confirmed legacy glucose context; do not guess unknown values."""
    normalized = " ".join((glucose_type or "").casefold().split())
    if normalized == "натощак":
        return "fasting"
    return None


def _comment(comment: str | None, period: str | None = None,
             insulin_dose=None, glucose_type: str | None = None) -> str | None:
    parts = []
    if period:
        parts.append(f"Период: {period}")
    if comment:
        parts.append(comment.strip())
    if insulin_dose is not None:
        parts.append(f"Инсулин: {insulin_dose} ед.")
    normalized_type = " ".join((glucose_type or "").casefold().split())
    if glucose_type and normalized_type not in {"натощак", "без указания"}:
        parts.append(f"Тип измерения Telegram-бота: {glucose_type.strip()}")
    return "\n".join(part for part in parts if part) or None


async def import_telegram_history(
    db: asyncpg.Connection, account_id: UUID, telegram_user_id: int,
) -> dict:
    """Copy legacy bot measurements into HealthJournal; the source transaction is read-only."""
    dsn = get_settings().healthjournal_legacy_database_url
    if not dsn:
        return {"status": "not_configured", "imported": 0, "skipped": 0}

    legacy = await asyncpg.connect(dsn)
    try:
        async with legacy.transaction(readonly=True):
            pressure_rows = await legacy.fetch(
                "SELECT id, date, time, period, systolic, diastolic, pulse, comment "
                "FROM pressure WHERE user_id=$1 ORDER BY date, time, id",
                telegram_user_id,
            )
            glucose_rows = await legacy.fetch(
                "SELECT id, date, time, period, glucose_value, glucose_type, comment, insulin_dose "
                "FROM glucose WHERE user_id=$1 ORDER BY date, time, id",
                telegram_user_id,
            )
    finally:
        await legacy.close()

    imported = 0
    skipped = 0
    async with db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", str(account_id))
        for source_table, rows in (("pressure", pressure_rows), ("glucose", glucose_rows)):
            for row in rows:
                source_id = int(row["id"])
                exists = await db.fetchval(
                    "SELECT 1 FROM legacy_measurement_imports "
                    "WHERE source_user_id=$1 AND source_table=$2 AND source_id=$3",
                    telegram_user_id, source_table, source_id,
                )
                if exists:
                    skipped += 1
                    continue

                if source_table == "pressure":
                    systolic, diastolic, pulse = row["systolic"], row["diastolic"], row["pulse"]
                    if (systolic is None or diastolic is None or systolic <= diastolic
                            or not 40 <= systolic <= 300 or not 20 <= diastolic <= 200
                            or (pulse is not None and not 20 <= pulse <= 250)):
                        skipped += 1
                        continue
                else:
                    glucose_value = row["glucose_value"]
                    if glucose_value is None or not 0 < glucose_value <= 2000:
                        skipped += 1
                        continue

                measurement_id = uuid5(
                    NAMESPACE_URL,
                    f"healthjournal:telegram:{telegram_user_id}:{source_table}:{source_id}",
                )
                comment = _comment(
                    row["comment"],
                    row["period"],
                    row["insulin_dose"] if source_table == "glucose" else None,
                    row["glucose_type"] if source_table == "glucose" else None,
                )
                measured_at = _measured_at(row)
                kind = source_table
                await db.execute(
                    "INSERT INTO measurements(id,account_id,kind,measured_at,comment) "
                    "VALUES($1,$2,$3,$4,$5) ON CONFLICT (id) DO NOTHING",
                    measurement_id, account_id, kind, measured_at, comment,
                )
                if source_table == "pressure":
                    await db.execute(
                        "INSERT INTO pressure_details(measurement_id,systolic,diastolic,pulse) "
                        "VALUES($1,$2,$3,$4) ON CONFLICT (measurement_id) DO NOTHING",
                        measurement_id, systolic, diastolic, pulse,
                    )
                else:
                    await db.execute(
                        "INSERT INTO glucose_details(measurement_id,value,unit,measurement_context) "
                        "VALUES($1,$2,'mmol_l',$3) ON CONFLICT (measurement_id) DO NOTHING",
                        measurement_id, glucose_value, _glucose_context(row["glucose_type"]),
                    )

                sequence = await db.fetchval(
                    "UPDATE accounts SET sync_version=sync_version+1,updated_at=now() "
                    "WHERE id=$1 RETURNING sync_version",
                    account_id,
                )
                await db.execute(
                    "INSERT INTO sync_changes(account_id,sequence,entity_type,entity_id,revision,operation) "
                    "VALUES($1,$2,'measurement',$3,1,'upsert')",
                    account_id, sequence, measurement_id,
                )
                await db.execute(
                    "INSERT INTO legacy_measurement_imports(account_id,source_user_id,source_table,"
                    "source_id,measurement_id) VALUES($1,$2,$3,$4,$5) "
                    "ON CONFLICT (source_user_id,source_table,source_id) DO NOTHING",
                    account_id, telegram_user_id, source_table, source_id, measurement_id,
                )
                imported += 1

    return {"status": "imported", "imported": imported, "skipped": skipped}

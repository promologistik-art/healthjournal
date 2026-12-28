import asyncio
import logging
from uuid import UUID

import asyncpg
import httpx

from app.config import get_settings

LOGGER = logging.getLogger("healthjournal.care_notifications")


def notification_text(notification_type: str) -> str:
    if notification_type == "new_pressure":
        return "В HealthJournal появилась новая запись о давлении."
    if notification_type == "new_glucose":
        return "В HealthJournal появилась новая запись об уровне глюкозы."
    raise ValueError("Unsupported care notification type")


async def claim_batch(pool: asyncpg.Pool, batch_size: int) -> list[asyncpg.Record]:
    async with pool.acquire() as connection:
        async with connection.transaction():
            return await connection.fetch(
                """
                WITH picked AS (
                    SELECT n.id,n.notification_type,li.provider_user_id
                    FROM care_notifications n
                    JOIN care_relationships cr ON cr.id=n.relationship_id
                    JOIN linked_identities li
                      ON li.account_id=cr.mentor_account_id AND li.provider='telegram'
                    WHERE (
                        (n.status='pending' AND n.next_attempt_at <= now())
                        OR (n.status='processing' AND n.locked_until < now())
                    )
                    AND cr.status='active'
                    AND EXISTS (
                        SELECT 1 FROM care_permissions cp
                        WHERE cp.relationship_id=cr.id
                        AND cp.permission IN (
                            CASE n.notification_type
                                WHEN 'new_pressure' THEN 'view_pressure'
                                WHEN 'new_glucose' THEN 'view_glucose'
                                ELSE 'view_history'
                            END,
                            'view_history'
                        )
                    )
                    ORDER BY n.created_at
                    LIMIT $1
                    FOR UPDATE OF n SKIP LOCKED
                )
                UPDATE care_notifications n
                SET status='processing',locked_until=now()+interval '5 minutes'
                FROM picked
                WHERE n.id=picked.id
                RETURNING n.id,picked.notification_type,picked.provider_user_id
                """,
                batch_size,
            )


async def permission_still_granted(pool: asyncpg.Pool, notification_id: UUID) -> bool:
    async with pool.acquire() as connection:
        return bool(await connection.fetchval(
            """
            SELECT EXISTS (
                SELECT 1
                FROM care_notifications n
                JOIN care_relationships cr ON cr.id=n.relationship_id
                WHERE n.id=$1 AND n.status='processing' AND cr.status='active'
                AND EXISTS (
                    SELECT 1 FROM care_permissions cp
                    WHERE cp.relationship_id=cr.id
                    AND cp.permission IN (
                        CASE n.notification_type
                            WHEN 'new_pressure' THEN 'view_pressure'
                            WHEN 'new_glucose' THEN 'view_glucose'
                            ELSE 'view_history'
                        END,
                        'view_history'
                    )
                )
            )
            """,
            notification_id,
        ))


async def mark_sent(pool: asyncpg.Pool, notification_id: UUID) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            "UPDATE care_notifications SET status='sent',sent_at=now(),"
            "locked_until=NULL,last_error=NULL WHERE id=$1 AND status='processing'",
            notification_id,
        )


async def mark_failed(
    pool: asyncpg.Pool,
    notification_id: UUID,
    error: str,
    max_attempts: int,
) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE care_notifications
            SET attempts=attempts+1,
                last_error=$2,
                status=CASE WHEN attempts+1 >= $3 THEN 'failed' ELSE 'pending' END,
                next_attempt_at=CASE
                    WHEN attempts+1 >= $3 THEN next_attempt_at
                    ELSE now()+interval '5 minutes'
                END,
                locked_until=NULL
            WHERE id=$1 AND status='processing'
            """,
            notification_id, error[:1000], max_attempts,
        )


async def send_telegram(
    client: httpx.AsyncClient,
    token: str,
    chat_id: str,
    text: str,
) -> None:
    if not chat_id.isdigit():
        raise ValueError("Linked Telegram user ID is not numeric")
    response = await client.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": int(chat_id), "text": text},
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(payload.get("description", "Telegram rejected the message"))


async def run() -> None:
    settings = get_settings()
    token = settings.healthjournal_telegram_bot_token
    if not token:
        raise RuntimeError(
            "HEALTHJOURNAL_TELEGRAM_BOT_TOKEN is required to enable the notification worker"
        )
    pool = await asyncpg.create_pool(
        dsn=settings.database_url, min_size=1, max_size=5, command_timeout=30,
    )
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            LOGGER.info("HealthJournal mentor notification worker started")
            while True:
                batch = await claim_batch(pool, settings.care_notification_batch_size)
                if not batch:
                    await asyncio.sleep(settings.care_notification_poll_seconds)
                    continue
                for item in batch:
                    notification_id = item["id"]
                    try:
                        if not await permission_still_granted(pool, notification_id):
                            await mark_failed(
                                pool, notification_id, "Relationship or permission revoked", 1,
                            )
                            continue
                        await send_telegram(
                            client,
                            token,
                            item["provider_user_id"],
                            notification_text(item["notification_type"]),
                        )
                        await mark_sent(pool, notification_id)
                    except Exception as exc:
                        LOGGER.warning(
                            "Care notification %s delivery failed: %s",
                            notification_id, type(exc).__name__,
                        )
                        await mark_failed(
                            pool, notification_id, str(exc),
                            settings.care_notification_max_attempts,
                        )
    finally:
        await pool.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())

import asyncio

import httpx
import pytest
import asyncpg
from uuid import uuid4
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app

from scripts.dispatch_care_notifications import (
    claim_batch,
    mark_failed,
    mark_sent,
    notification_text,
    permission_still_granted,
    send_telegram,
)


def test_notification_text_contains_no_measurement_values() -> None:
    assert notification_text("new_pressure") == "В HealthJournal появилась новая запись о давлении."
    assert notification_text("new_glucose") == "В HealthJournal появилась новая запись об уровне глюкозы."
    with pytest.raises(ValueError):
        notification_text("new_medication")


def test_send_telegram_accepts_successful_bot_api_response() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/sendMessage")
        assert b'"chat_id":12345' in request.content
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await send_telegram(client, "test-token", "12345", "New pressure entry")

    asyncio.run(scenario())


def test_send_telegram_retries_bot_api_rejection_and_rejects_non_numeric_id() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": False, "description": "bot was blocked"})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(RuntimeError, match="bot was blocked"):
                await send_telegram(client, "test-token", "12345", "New pressure entry")
            with pytest.raises(ValueError, match="not numeric"):
                await send_telegram(client, "test-token", "@mentor", "New pressure entry")

    asyncio.run(scenario())


def test_outbox_claim_retry_permission_check_and_sent_state() -> None:
    with TestClient(app) as client:
        def create_session():
            created = client.post(
                "/v1/accounts/anonymous",
                json={
                    "installation_id": str(uuid4()),
                    "installation_secret": "worker-test-secret-" + uuid4().hex,
                    "device_name": "Notification worker test",
                },
            )
            assert created.status_code == 201
            headers = {"Authorization": f"Bearer {created.json()['access_token']}"}
            account = client.get("/v1/account/me", headers=headers)
            assert account.status_code == 200
            return headers, account.json()["account_id"]

        mentor_headers, mentor_id = create_session()
        patient_headers, _ = create_session()
        invitation = client.post(
            "/v1/care/invitations", json={}, headers=mentor_headers
        )
        accepted = client.post(
            "/v1/care/invitations/accept",
            json={"token": invitation.json()["token"], "permissions": ["view_pressure"]},
            headers=patient_headers,
        )
        assert accepted.status_code == 201
        pressure = client.post(
            "/v1/measurements/pressure",
            json={
                "id": str(uuid4()),
                "measured_at": "2026-12-28T12:00:00Z",
                "systolic": 121,
                "diastolic": 79,
                "pulse": None,
                "comment": None,
            },
            headers=patient_headers,
        )
        assert pressure.status_code == 201

        async def scenario() -> None:
            pool = await asyncpg.create_pool(dsn=get_settings().database_url, min_size=1, max_size=2)
            try:
                async with pool.acquire() as connection:
                    await connection.execute(
                        "INSERT INTO linked_identities(account_id,provider,provider_user_id,verified_at) "
                        "VALUES($1,'telegram',$2,now())",
                        mentor_id, str(uuid4().int % 10**12),
                    )
                claimed = await claim_batch(pool, 10)
                assert len(claimed) == 1
                notification_id = claimed[0]["id"]
                assert claimed[0]["notification_type"] == "new_pressure"
                assert await permission_still_granted(pool, notification_id)

                await mark_failed(pool, notification_id, "temporary delivery failure", 5)
                async with pool.acquire() as connection:
                    row = await connection.fetchrow(
                        "SELECT status,attempts,last_error FROM care_notifications WHERE id=$1",
                        notification_id,
                    )
                    assert row["status"] == "pending"
                    assert row["attempts"] == 1
                    assert row["last_error"] == "temporary delivery failure"
                    await connection.execute(
                        "UPDATE care_notifications SET next_attempt_at=now() WHERE id=$1",
                        notification_id,
                    )

                reclaimed = await claim_batch(pool, 10)
                assert len(reclaimed) == 1
                await mark_sent(pool, notification_id)
                async with pool.acquire() as connection:
                    status = await connection.fetchval(
                        "SELECT status FROM care_notifications WHERE id=$1", notification_id,
                    )
                    assert status == "sent"
            finally:
                await pool.close()

        asyncio.run(scenario())

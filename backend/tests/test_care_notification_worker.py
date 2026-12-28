import asyncio

import httpx
import pytest

from scripts.dispatch_care_notifications import notification_text, send_telegram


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

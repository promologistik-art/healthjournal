import hashlib
import hmac
import time
from uuid import uuid4

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


def _session(client: TestClient):
    created = client.post(
        "/v1/accounts/anonymous",
        json={
            "installation_id": str(uuid4()),
            "installation_secret": "telegram-link-test-" + uuid4().hex,
            "device_name": "Telegram identity test",
        },
    )
    assert created.status_code == 201
    return {"Authorization": f"Bearer {created.json()['access_token']}"}


def _signed_payload(bot_token: str, telegram_id: int) -> dict:
    payload = {
        "id": telegram_id,
        "first_name": "HealthJournal",
        "username": "hj_test_user",
        "auth_date": int(time.time()),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(payload.items()))
    secret = hashlib.sha256(bot_token.encode()).digest()
    payload["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return payload


def test_telegram_login_identity_is_verified_and_cannot_be_stolen(monkeypatch) -> None:
    bot_token = "123456:test-healthjournal-bot-token"
    monkeypatch.setenv("HEALTHJOURNAL_TELEGRAM_BOT_TOKEN", bot_token)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            owner_headers = _session(client)
            other_headers = _session(client)
            payload = _signed_payload(bot_token, 987654321)

            linked = client.post(
                "/v1/identities/telegram/link", json=payload, headers=owner_headers
            )
            assert linked.status_code == 200
            assert linked.json()["status"] == "linked"

            repeated = client.post(
                "/v1/identities/telegram/link", json=payload, headers=owner_headers
            )
            assert repeated.status_code == 200
            assert repeated.json()["status"] == "already_linked"

            stolen = client.post(
                "/v1/identities/telegram/link", json=payload, headers=other_headers
            )
            assert stolen.status_code == 409

            identities = client.get("/v1/identities", headers=owner_headers)
            assert identities.status_code == 200
            assert [item["provider"] for item in identities.json()["items"]] == ["telegram"]
            assert identities.json()["items"][0]["provider_username"] == "hj_test_user"

            unlink_last = client.delete("/v1/identities/telegram", headers=owner_headers)
            assert unlink_last.status_code == 409

            tampered = {**payload, "username": "attacker"}
            invalid = client.post(
                "/v1/identities/telegram/link", json=tampered, headers=other_headers
            )
            assert invalid.status_code == 401
    finally:
        get_settings.cache_clear()


def test_telegram_login_payload_must_be_fresh(monkeypatch) -> None:
    bot_token = "123456:test-healthjournal-bot-token"
    monkeypatch.setenv("HEALTHJOURNAL_TELEGRAM_BOT_TOKEN", bot_token)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            headers = _session(client)
            payload = _signed_payload(bot_token, 123456789)
            payload["auth_date"] = int(time.time()) - 600
            check = "\n".join(
                f"{key}={value}" for key, value in sorted(
                    {key: value for key, value in payload.items() if key != "hash"}.items()
                )
            )
            secret = hashlib.sha256(bot_token.encode()).digest()
            payload["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
            expired = client.post(
                "/v1/identities/telegram/link", json=payload, headers=headers
            )
            assert expired.status_code == 401
    finally:
        get_settings.cache_clear()


def test_linked_telegram_identity_recovers_existing_account_on_new_installation(monkeypatch) -> None:
    bot_token = "123456:test-healthjournal-bot-token"
    monkeypatch.setenv("HEALTHJOURNAL_TELEGRAM_BOT_TOKEN", bot_token)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            owner_headers = _session(client)
            owner_profile = client.get("/v1/account/me", headers=owner_headers).json()
            owner = owner_profile["account_id"]
            telegram_payload = _signed_payload(bot_token, 1122334455)
            linked = client.post(
                "/v1/identities/telegram/link",
                json=telegram_payload,
                headers=owner_headers,
            )
            assert linked.status_code == 200

            installation = {
                "installation_id": str(uuid4()),
                "installation_secret": "recovery-installation-secret-" + uuid4().hex,
                "device_name": "Replacement Android device",
            }
            recovered = client.post(
                "/v1/identities/telegram/recover",
                json={**telegram_payload, **installation},
            )
            assert recovered.status_code == 200
            assert recovered.json()["account_id"] == owner
            assert recovered.json()["device_id"] != owner_profile["device_id"]

            recovered_headers = {
                "Authorization": f"Bearer {recovered.json()['access_token']}"
            }
            me = client.get("/v1/account/me", headers=recovered_headers)
            assert me.status_code == 200
            assert me.json()["account_id"] == owner

            devices = client.get("/v1/devices", headers=recovered_headers)
            assert devices.status_code == 200
            assert len(devices.json()["items"]) == 2
            old_device_id = owner_profile["device_id"]
            revoke_old = client.delete(
                f"/v1/devices/{old_device_id}", headers=recovered_headers
            )
            assert revoke_old.status_code == 204
            old_session = client.get("/v1/account/me", headers=owner_headers)
            assert old_session.status_code == 401
            recovered_session = client.get("/v1/account/me", headers=recovered_headers)
            assert recovered_session.status_code == 200

            wrong_proof = client.post(
                "/v1/identities/telegram/recover",
                json={
                    **telegram_payload,
                    **installation,
                    "installation_secret": "wrong-recovery-secret-" + uuid4().hex,
                },
            )
            assert wrong_proof.status_code == 409
    finally:
        get_settings.cache_clear()


def test_unlinked_telegram_identity_cannot_recover_an_account(monkeypatch) -> None:
    bot_token = "123456:test-healthjournal-bot-token"
    monkeypatch.setenv("HEALTHJOURNAL_TELEGRAM_BOT_TOKEN", bot_token)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            payload = {
                **_signed_payload(bot_token, 5566778899),
                "installation_id": str(uuid4()),
                "installation_secret": "unlinked-recovery-secret-" + uuid4().hex,
                "device_name": "Unknown device",
            }
            response = client.post("/v1/identities/telegram/recover", json=payload)
            assert response.status_code == 404
    finally:
        get_settings.cache_clear()


def test_telegram_login_config_requires_dedicated_bot_credentials(monkeypatch) -> None:
    monkeypatch.setenv("HEALTHJOURNAL_TELEGRAM_BOT_TOKEN", "123456:test-healthjournal-bot-token")
    monkeypatch.setenv("HEALTHJOURNAL_TELEGRAM_BOT_USERNAME", "@healthjournal_test_bot")
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            enabled = client.get("/v1/identities/telegram/config")
            assert enabled.status_code == 200
            assert enabled.json() == {"enabled": True, "bot_username": "healthjournal_test_bot"}

            monkeypatch.delenv("HEALTHJOURNAL_TELEGRAM_BOT_USERNAME")
            get_settings.cache_clear()
            disabled = client.get("/v1/identities/telegram/config")
            assert disabled.status_code == 200
            assert disabled.json() == {"enabled": True, "bot_username": "pressureJournal_bot"}
    finally:
        get_settings.cache_clear()

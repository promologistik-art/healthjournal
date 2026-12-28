from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def _anonymous_session(client: TestClient):
    payload = {
        "installation_id": str(uuid4()),
        "installation_secret": "test-installation-secret-" + uuid4().hex,
        "device_name": "CI test device",
    }
    response = client.post("/v1/accounts/anonymous", json=payload)
    assert response.status_code == 201
    return payload, response.json()


def test_anonymous_bootstrap_is_idempotent_and_requires_installation_proof() -> None:
    with TestClient(app) as client:
        identity, first = _anonymous_session(client)
        second_response = client.post("/v1/accounts/anonymous", json=identity)
        assert second_response.status_code == 201
        second = second_response.json()
        assert second["account_id"] == first["account_id"]
        assert second["device_id"] == first["device_id"]
        assert second["refresh_token"] != first["refresh_token"]

        invalid = {**identity, "installation_secret": "wrong-secret-value-" + uuid4().hex}
        rejected = client.post("/v1/accounts/anonymous", json=invalid)
        assert rejected.status_code == 409


def test_sync_push_is_idempotent_and_pull_acknowledges_tombstones() -> None:
    with TestClient(app) as client:
        _, session = _anonymous_session(client)
        headers = {"Authorization": f"Bearer {session['access_token']}"}
        entity_id = str(uuid4())
        operation_id = str(uuid4())
        mutation = {
            "operation_id": operation_id,
            "entity_type": "measurement",
            "entity_id": entity_id,
            "operation": "upsert",
            "payload": {
                "id": entity_id,
                "kind": "pressure",
                "measured_at": 1798466400000,
                "systolic": 128,
                "diastolic": 82,
                "pulse": 72,
                "comment": "CI test",
            },
        }
        request = {"mutations": [mutation]}

        pushed = client.post("/v1/sync/push", json=request, headers=headers)
        assert pushed.status_code == 200
        assert pushed.json()["results"][0]["status"] == "accepted"

        duplicate = client.post("/v1/sync/push", json=request, headers=headers)
        assert duplicate.status_code == 200
        assert duplicate.json()["results"][0]["status"] == "duplicate"

        pulled = client.get("/v1/sync/pull?after_sequence=0", headers=headers)
        assert pulled.status_code == 200
        assert len(pulled.json()["changes"]) == 1
        assert pulled.json()["changes"][0]["data"]["systolic"] == 128
        sequence = pulled.json()["next_sequence"]

        acknowledged = client.post(
            "/v1/sync/ack", json={"sequence": sequence}, headers=headers
        )
        assert acknowledged.status_code == 200

        delete = {
            "mutations": [{
                "operation_id": str(uuid4()),
                "entity_type": "measurement",
                "entity_id": entity_id,
                "operation": "delete",
                "base_revision": 1,
                "payload": {"id": entity_id, "expected_revision": 1},
            }]
        }
        deleted = client.post("/v1/sync/push", json=delete, headers=headers)
        assert deleted.status_code == 200
        assert deleted.json()["results"][0]["status"] == "accepted"

        tombstones = client.get(
            f"/v1/sync/pull?after_sequence={sequence}", headers=headers
        )
        assert tombstones.status_code == 200
        assert tombstones.json()["changes"][0]["operation"] == "delete"
        assert tombstones.json()["changes"][0]["data"] is None

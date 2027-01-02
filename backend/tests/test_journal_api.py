from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def _session(client: TestClient):
    created = client.post(
        "/v1/accounts/anonymous",
        json={
            "installation_id": str(uuid4()),
            "installation_secret": "journal-api-test-secret-" + uuid4().hex,
            "device_name": "Journal API test",
        },
    )
    assert created.status_code == 201
    return {"Authorization": f"Bearer {created.json()['access_token']}"}


def test_measurement_patch_checks_revision_and_account_scope() -> None:
    with TestClient(app) as client:
        owner = _session(client)
        other = _session(client)
        measurement_id = str(uuid4())

        created = client.post(
            "/v1/measurements/pressure",
            headers=owner,
            json={
                "id": measurement_id,
                "measured_at": "2026-12-28T12:00:00Z",
                "systolic": 124,
                "diastolic": 80,
                "pulse": 72,
                "comment": "before",
            },
        )
        assert created.status_code == 201

        updated = client.patch(
            f"/v1/measurements/{measurement_id}?expected_revision=1",
            headers=owner,
            json={"systolic": 132, "diastolic": 84, "comment": "after"},
        )
        assert updated.status_code == 200
        assert updated.json()["revision"] == 2

        stale = client.patch(
            f"/v1/measurements/{measurement_id}?expected_revision=1",
            headers=owner,
            json={"comment": "stale edit"},
        )
        assert stale.status_code == 409

        hidden = client.get("/v1/measurements", headers=other)
        assert hidden.status_code == 200
        assert hidden.json()["items"] == []

        forbidden_edit = client.patch(
            f"/v1/measurements/{measurement_id}?expected_revision=2",
            headers=other,
            json={"comment": "cross-account"},
        )
        assert forbidden_edit.status_code == 404


def test_medication_entry_revision_delete_and_sync_tombstone() -> None:
    with TestClient(app) as client:
        headers = _session(client)
        medication_id = str(uuid4())
        entry_id = str(uuid4())

        medication = client.post(
            "/v1/medications",
            headers=headers,
            json={
                "id": medication_id,
                "name": "  Vitamin D  ",
                "form": "capsule",
                "default_dose_unit": "mcg",
            },
        )
        assert medication.status_code == 201
        assert medication.json()["name"] == "Vitamin D"

        entry = client.post(
            "/v1/medication-entries",
            headers=headers,
            json={
                "id": entry_id,
                "medication_id": medication_id,
                "taken_at": "2026-12-28T13:00:00Z",
                "dose": 10,
                "comment": "after lunch",
            },
        )
        assert entry.status_code == 201

        edited = client.patch(
            f"/v1/medication-entries/{entry_id}?expected_revision=1",
            headers=headers,
            json={"dose": 15, "comment": "updated dose"},
        )
        assert edited.status_code == 200
        assert edited.json()["revision"] == 2

        stale = client.delete(
            f"/v1/medication-entries/{entry_id}?expected_revision=1",
            headers=headers,
        )
        assert stale.status_code == 409

        deleted = client.delete(
            f"/v1/medication-entries/{entry_id}?expected_revision=2",
            headers=headers,
        )
        assert deleted.status_code == 204

        entries = client.get("/v1/medication-entries", headers=headers)
        assert entries.status_code == 200
        assert entries.json()["items"] == []

        changes = client.get("/v1/sync/pull?after_sequence=0", headers=headers)
        assert changes.status_code == 200
        entry_changes = [
            item for item in changes.json()["changes"]
            if item["entity_id"] == entry_id
        ]
        assert [item["operation"] for item in entry_changes] == ["upsert", "upsert", "delete"]
        assert entry_changes[-1]["data"] is None



def test_medication_can_be_edited_and_remains_account_scoped() -> None:
    with TestClient(app) as client:
        owner = _session(client)
        other = _session(client)
        medication_id = str(uuid4())
        created = client.post(
            "/v1/medications",
            headers=owner,
            json={"id": medication_id, "name": "Vitamin D", "form": "capsule"},
        )
        assert created.status_code == 201

        edited = client.patch(
            f"/v1/medications/{medication_id}",
            headers=owner,
            json={"name": "Vitamin D3", "notes": "after breakfast"},
        )
        assert edited.status_code == 200
        listed = client.get("/v1/medications", headers=owner)
        assert listed.status_code == 200
        assert listed.json()["items"][0]["name"] == "Vitamin D3"
        assert listed.json()["items"][0]["notes"] == "after breakfast"

        forbidden = client.patch(
            f"/v1/medications/{medication_id}",
            headers=other,
            json={"name": "Other account"},
        )
        assert forbidden.status_code == 404

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def _session(client: TestClient):
    response = client.post(
        "/v1/accounts/anonymous",
        json={
            "installation_id": str(uuid4()),
            "installation_secret": "care-test-installation-secret-" + uuid4().hex,
            "device_name": "Care API test",
        },
    )
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_patient_acceptance_controls_mentor_measurement_access_and_outbox() -> None:
    with TestClient(app) as client:
        mentor_headers = _session(client)
        patient_headers = _session(client)

        invitation = client.post(
            "/v1/care/invitations",
            json={"expires_in_days": 7},
            headers=mentor_headers,
        )
        assert invitation.status_code == 201
        token = invitation.json()["token"]

        accepted = client.post(
            "/v1/care/invitations/accept",
            json={"token": token, "permissions": ["view_pressure"]},
            headers=patient_headers,
        )
        assert accepted.status_code == 201
        relationship_id = accepted.json()["relationship_id"]
        assert accepted.json()["permissions"] == ["view_pressure"]

        pressure = client.post(
            "/v1/measurements/pressure",
            json={
                "id": str(uuid4()),
                "measured_at": "2026-12-28T12:00:00Z",
                "systolic": 126,
                "diastolic": 82,
                "pulse": 71,
                "comment": "patient entry",
            },
            headers=patient_headers,
        )
        assert pressure.status_code == 201

        visible = client.get(
            f"/v1/care/relationships/{relationship_id}/measurements?kind=pressure",
            headers=mentor_headers,
        )
        assert visible.status_code == 200
        assert len(visible.json()["items"]) == 1
        assert visible.json()["items"][0]["systolic"] == 126

        denied = client.get(
            f"/v1/care/relationships/{relationship_id}/measurements?kind=glucose",
            headers=mentor_headers,
        )
        assert denied.status_code == 403

        notifications = client.get("/v1/care/notifications", headers=mentor_headers)
        assert notifications.status_code == 200
        assert len(notifications.json()["items"]) == 1
        assert notifications.json()["items"][0]["notification_type"] == "new_pressure"

        updated = client.patch(
            f"/v1/care/relationships/{relationship_id}/permissions",
            json={"permissions": []},
            headers=patient_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["permissions"] == []
        hidden_notifications = client.get("/v1/care/notifications", headers=mentor_headers)
        assert hidden_notifications.status_code == 200
        assert hidden_notifications.json()["items"] == []

        denied_after_revoke = client.get(
            f"/v1/care/relationships/{relationship_id}/measurements?kind=pressure",
            headers=mentor_headers,
        )
        assert denied_after_revoke.status_code == 403

        revoked = client.delete(
            f"/v1/care/relationships/{relationship_id}",
            headers=patient_headers,
        )
        assert revoked.status_code == 204


def test_invitation_must_be_accepted_by_another_account_and_cannot_be_reused() -> None:
    with TestClient(app) as client:
        inviter_headers = _session(client)
        invitee_headers = _session(client)
        invitation = client.post(
            "/v1/care/invitations",
            json={},
            headers=inviter_headers,
        )
        assert invitation.status_code == 201
        token = invitation.json()["token"]

        self_accept = client.post(
            "/v1/care/invitations/accept",
            json={"token": token, "permissions": []},
            headers=inviter_headers,
        )
        assert self_accept.status_code == 409

        declined = client.post(
            "/v1/care/invitations/decline",
            json={"token": token},
            headers=invitee_headers,
        )
        assert declined.status_code == 200

        reuse = client.post(
            "/v1/care/invitations/accept",
            json={"token": token, "permissions": ["view_history"]},
            headers=invitee_headers,
        )
        assert reuse.status_code == 409

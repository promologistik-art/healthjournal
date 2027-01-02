from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.journal_schemas import (
    GlucoseCreate,
    MedicationEntryPatch,
    PressureCreate,
)
from app.schemas import AnonymousAccountRequest


def test_anonymous_bootstrap_requires_installation_secret() -> None:
    with pytest.raises(ValidationError):
        AnonymousAccountRequest(installation_id=uuid4())


def test_anonymous_bootstrap_accepts_installation_credential() -> None:
    request = AnonymousAccountRequest(
        installation_id=uuid4(),
        installation_secret="a" * 64,
        device_name="Android test",
    )
    assert len(request.installation_secret) == 64


def test_pressure_create_rejects_inverted_values() -> None:
    with pytest.raises(ValidationError):
        PressureCreate(
            id=uuid4(),
            measured_at="2026-12-28T12:00:00Z",
            systolic=110,
            diastolic=120,
        )


def test_glucose_create_rejects_unknown_units() -> None:
    with pytest.raises(ValidationError):
        GlucoseCreate(
            id=uuid4(),
            measured_at="2026-12-28T12:00:00Z",
            value=5.5,
            unit="units",
        )


def test_medication_entry_patch_allows_partial_update() -> None:
    patch = MedicationEntryPatch(comment="Приём после еды")
    assert patch.model_dump(exclude_unset=True) == {"comment": "Приём после еды"}


def test_medication_entry_patch_rejects_non_positive_dose() -> None:
    with pytest.raises(ValidationError):
        MedicationEntryPatch(dose=0)

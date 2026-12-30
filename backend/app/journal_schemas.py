from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator

class MeasurementBase(BaseModel):
    id: UUID
    measured_at: datetime
    comment: str | None = Field(default=None, max_length=4000)

class PressureCreate(MeasurementBase):
    kind: Literal["pressure"] = "pressure"
    systolic: int = Field(ge=40, le=300)
    diastolic: int = Field(ge=20, le=200)
    pulse: int | None = Field(default=None, ge=20, le=250)
    @model_validator(mode="after")
    def check_pressure(self):
        if self.systolic <= self.diastolic:
            raise ValueError("Systolic pressure must be greater than diastolic")
        return self

class GlucoseCreate(MeasurementBase):
    kind: Literal["glucose"] = "glucose"
    value: Decimal = Field(gt=0, le=2000)
    unit: Literal["mmol_l", "mg_dl"]
    measurement_context: Literal["fasting","before_meal","after_meal","two_hours_after_meal","before_sleep","other"] | None = None

class MeasurementPatch(BaseModel):
    measured_at: datetime | None = None
    comment: str | None = Field(default=None, max_length=4000)
    systolic: int | None = Field(default=None, ge=40, le=300)
    diastolic: int | None = Field(default=None, ge=20, le=200)
    pulse: int | None = Field(default=None, ge=20, le=250)
    value: Decimal | None = Field(default=None, gt=0, le=2000)
    unit: Literal["mmol_l", "mg_dl"] | None = None
    measurement_context: Literal["fasting","before_meal","after_meal","two_hours_after_meal","before_sleep","other"] | None = None

class MedicationCreate(BaseModel):
    id: UUID
    name: str = Field(min_length=1, max_length=200)
    form: str | None = Field(default=None, max_length=100)
    default_dose_unit: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)

class MedicationEntryCreate(BaseModel):
    id: UUID
    medication_id: UUID
    taken_at: datetime
    dose: Decimal | None = Field(default=None, gt=0)
    dose_unit: str | None = Field(default=None, max_length=40)
    comment: str | None = Field(default=None, max_length=4000)


class MedicationEntryPatch(BaseModel):
    taken_at: datetime | None = None
    dose: Decimal | None = Field(default=None, gt=0)
    dose_unit: str | None = Field(default=None, max_length=40)
    comment: str | None = Field(default=None, max_length=4000)


class MedicationPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    form: str | None = Field(default=None, max_length=100)
    default_dose_unit: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)

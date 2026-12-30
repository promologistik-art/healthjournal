import asyncio
from datetime import date, time, timezone
from types import SimpleNamespace
from uuid import uuid4

from app.legacy_telegram_import import _comment, _measured_at, import_telegram_history


def test_legacy_timestamp_is_interpreted_in_bot_timezone():
    measured = _measured_at({"date": date(2026, 12, 30), "time": time(12, 0)})
    assert measured.tzinfo == timezone.utc
    assert measured.hour == 8


def test_import_comment_preserves_period_comment_and_insulin_dose():
    assert _comment("После прогулки", "Вечер", 10) == (
        "Период: Вечер\nПосле прогулки\nИнсулин: 10 ед."
    )


def test_import_comment_is_optional():
    assert _comment(None) is None


def test_import_is_explicitly_disabled_without_legacy_connection(monkeypatch):
    monkeypatch.setattr(
        "app.legacy_telegram_import.get_settings",
        lambda: SimpleNamespace(healthjournal_legacy_database_url=None),
    )
    result = asyncio.run(import_telegram_history(None, uuid4(), 123456789))
    assert result == {"status": "not_configured", "imported": 0, "skipped": 0}

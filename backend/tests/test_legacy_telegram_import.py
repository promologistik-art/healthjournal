import asyncio
from datetime import date, time, timezone
from types import SimpleNamespace
from uuid import uuid4

from app.legacy_telegram_import import (
    _comment, _glucose_context, _measured_at, import_telegram_history,
)


def test_legacy_timestamp_is_interpreted_in_bot_timezone():
    measured = _measured_at({"date": date(2026, 12, 30), "time": time(12, 0)})
    assert measured.tzinfo == timezone.utc
    assert measured.hour == 8


def test_glucose_context_maps_confirmed_fasting_value():
    assert _glucose_context("натощак") == "fasting"
    assert _glucose_context("  НАТощак  ") == "fasting"


def test_glucose_context_does_not_guess_unspecified_or_unknown_values():
    assert _glucose_context("без указания") is None
    assert _glucose_context(None) is None
    assert _glucose_context("перед едой") is None


def test_import_comment_preserves_period_comment_insulin_and_unknown_glucose_type():
    assert _comment("После прогулки", "Вечер", 10, "до завтрака") == (
        "Период: Вечер\nПосле прогулки\nИнсулин: 10 ед.\n"
        "Тип измерения Telegram-бота: до завтрака"
    )


def test_known_or_unspecified_glucose_type_is_not_duplicated_in_comment():
    assert _comment(None, glucose_type="натощак") is None
    assert _comment(None, glucose_type="без указания") is None


def test_import_comment_is_optional():
    assert _comment(None) is None


def test_import_is_explicitly_disabled_without_legacy_connection(monkeypatch):
    monkeypatch.setattr(
        "app.legacy_telegram_import.get_settings",
        lambda: SimpleNamespace(healthjournal_legacy_database_url=None),
    )
    result = asyncio.run(import_telegram_history(None, uuid4(), 123456789))
    assert result == {"status": "not_configured", "imported": 0, "skipped": 0}

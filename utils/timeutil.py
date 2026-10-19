"""UTC-время: парсинг, хранение, сравнение."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# Исторические created_at писались через datetime.now() на машинах в MSK.
LEGACY_NAIVE_TZ = ZoneInfo("Europe/Moscow")


def utc_now_iso() -> str:
    """Текущий момент в UTC (aware ISO)."""
    return datetime.now(timezone.utc).isoformat()


def parse_to_utc(value: str | datetime) -> datetime:
    """
    Строка/datetime → aware UTC.

    - Aware ISO → конвертация в UTC.
    - Строка с суффиксом ``UTC`` / ``Z`` → момент в UTC.
    - Naive без метки (старые задачи) → Europe/Moscow → UTC.
    """
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            return dt.replace(tzinfo=LEGACY_NAIVE_TZ).astimezone(timezone.utc)
        return dt.astimezone(timezone.utc)

    text = value.strip()
    assume_utc = False
    if text.upper().endswith(" UTC"):
        text = text[: -len(" UTC")].strip()
        assume_utc = True
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
        assume_utc = True
    if "T" not in text and " " in text:
        text = text.replace(" ", "T", 1)

    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        if assume_utc:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.replace(tzinfo=LEGACY_NAIVE_TZ)
    return dt.astimezone(timezone.utc)


def hours_ago_to_utc(hours_ago: float | None = None) -> datetime:
    """
    Сейчас минус N часов → aware UTC.
    None / 0 → сейчас.
    """
    now = datetime.now(timezone.utc)
    if hours_ago is None or hours_ago == 0:
        return now
    if hours_ago < 0:
        raise ValueError("hours_ago не может быть отрицательным")
    return now - timedelta(hours=float(hours_ago))


def to_iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()

"""Бизнес-логика войн: сид из файла, start/end/list."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import discord

import config
from services import database as db
from utils.logging_setup import system_logger
from utils.timeutil import hours_ago_to_utc, parse_to_utc, to_iso_utc, utc_now_iso

_WAR_LINE_RE = re.compile(
    r"^War\s*#(?P<num>\d+)\s*\|\s*Start:\s*(?P<start>.+?)"
    r"\s*\|\s*End:\s*(?P<end>.+)\s*$",
    re.IGNORECASE,
)


class WarError(Exception):
    """Ошибка операции с войной (для ответа пользователю)."""


def parse_war_history_file(path: Path | None = None) -> list[dict[str, Any]]:
    """Читает war_history.txt → список {number, started_at, ended_at}."""
    path = path or config.WAR_HISTORY_PATH
    if not path.is_file():
        return []

    wars: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _WAR_LINE_RE.match(line)
        if not match:
            continue
        number = int(match.group("num"))
        started = to_iso_utc(parse_to_utc(match.group("start")))
        end_raw = match.group("end").strip()
        ended: str | None
        if end_raw in ("—", "-", "–", ""):
            ended = None
        else:
            ended = to_iso_utc(parse_to_utc(end_raw))
        wars.append(
            {
                "number": number,
                "started_at": started,
                "ended_at": ended,
            }
        )
    return wars


def find_war_number_for(
    ts: datetime | str,
    wars: list[dict[str, Any]] | None = None,
) -> int | None:
    """Номер войны для момента времени (полуинтервал [start, end))."""
    moment = parse_to_utc(ts)
    rows = wars if wars is not None else db.list_wars()
    for war in rows:
        start = parse_to_utc(war["started_at"])
        if moment < start:
            continue
        end_raw = war.get("ended_at")
        if end_raw is None:
            return int(war["number"])
        end = parse_to_utc(end_raw)
        if moment < end:
            return int(war["number"])
    return None


def backfill_task_war_numbers() -> int:
    """Проставляет war_number задачам с NULL по created_at. Возвращает число обновлённых."""
    wars = db.list_wars()
    if not wars:
        return 0
    tasks = db.fetch_all(
        "SELECT id, created_at FROM tasks WHERE war_number IS NULL"
    )
    updates: list[tuple[int, str]] = []
    for task in tasks:
        number = find_war_number_for(task["created_at"], wars)
        if number is not None:
            updates.append((number, task["id"]))
    if not updates:
        return 0
    return db.set_task_war_numbers(updates)


def seed_wars_if_empty() -> int:
    """
    Если wars пуста: сид из war_history.txt (или WAR_SEED_NUMBER),
    затем бэкфилл задач по датам. Возвращает число привязанных задач.
    """
    if db.count_wars() > 0:
        return 0

    wars = parse_war_history_file()
    if wars:
        db.insert_wars(wars)
        attached = backfill_task_war_numbers()
        system_logger.info(
            "Seeded %s war(s) from %s, attached %s task(s)",
            len(wars),
            config.WAR_HISTORY_PATH.name,
            attached,
        )
        return attached

    # Fallback: одна текущая война из .env
    if config.WAR_SEED_NUMBER < 1:
        system_logger.warning(
            "wars empty and no war_history.txt / WAR_SEED_NUMBER — skip seed"
        )
        return 0

    number = config.WAR_SEED_NUMBER
    if config.WAR_SEED_STARTED_AT:
        start_iso = to_iso_utc(parse_to_utc(config.WAR_SEED_STARTED_AT))
    else:
        start_iso = utc_now_iso()
    db.insert_war(number=number, started_at=start_iso, ended_at=None)
    attached = backfill_task_war_numbers()
    system_logger.info(
        "Seeded War #%s (fallback), attached %s task(s)",
        number,
        attached,
    )
    return attached


def start_war(
    *,
    number: int | None = None,
    hours_ago: float | None = None,
) -> tuple[dict[str, Any], int]:
    """Возвращает (война, сколько задач привязано)."""
    open_war = db.get_open_war()
    if open_war is not None:
        raise WarError(
            f"Уже идёт War #{open_war['number']}. Сначала завершите её (/war end)."
        )

    start_iso = to_iso_utc(hours_ago_to_utc(hours_ago))

    if number is None:
        number = db.max_war_number() + 1
    elif number < 1:
        raise WarError("Номер войны должен быть ≥ 1.")
    elif db.get_war(number) is not None:
        raise WarError(f"War #{number} уже существует.")

    db.insert_war(number=number, started_at=start_iso, ended_at=None)

    since = db.previous_war_ended_at(number)
    attached = db.attach_null_tasks_to_war(number, since=since)

    war = db.get_war(number)
    assert war is not None
    return war, attached


def end_war(
    *,
    number: int | None = None,
    hours_ago: float | None = None,
) -> dict[str, Any]:
    if number is None:
        war = db.get_open_war()
        if war is None:
            raise WarError("Нет активной войны для завершения.")
    else:
        war = db.get_war(number)
        if war is None:
            raise WarError(f"War #{number} не найдена.")
        if war.get("ended_at") is not None:
            raise WarError(f"War #{number} уже завершена.")

    end_dt = hours_ago_to_utc(hours_ago)
    start_dt = parse_to_utc(war["started_at"])
    if end_dt <= start_dt:
        raise WarError("Конец войны должен быть позже старта.")

    end_iso = to_iso_utc(end_dt)
    db.set_war_ended(int(war["number"]), end_iso)
    updated = db.get_war(int(war["number"]))
    assert updated is not None
    return updated


def current_war() -> dict[str, Any] | None:
    return db.get_open_war()


def list_recent_wars(limit: int = 10) -> list[dict[str, Any]]:
    return db.list_wars(limit=limit)


async def astart_war(**kwargs: Any) -> tuple[dict[str, Any], int]:
    return await db.to_thread(start_war, **kwargs)


async def aend_war(**kwargs: Any) -> dict[str, Any]:
    return await db.to_thread(end_war, **kwargs)


async def acurrent_war() -> dict[str, Any] | None:
    return await db.to_thread(current_war)


async def alist_recent_wars(limit: int = 10) -> list[dict[str, Any]]:
    return await db.to_thread(list_recent_wars, limit)


async def reset_militia(guild: discord.Guild) -> tuple[int, int, str]:
    """
    Снимает роль дружины (MILITIA_ROLE_ID) со всех участников.
    Возвращает (снято, ошибок, имя роли).
    """
    if not config.MILITIA_ROLE_ID:
        raise WarError("MILITIA_ROLE_ID не задан в .env")

    role = guild.get_role(config.MILITIA_ROLE_ID)
    if role is None:
        raise WarError(
            f"Роль дружины (ID {config.MILITIA_ROLE_ID}) не найдена на сервере."
        )

    me = guild.me
    if me is None or not me.guild_permissions.manage_roles:
        raise WarError("У бота нет права Manage Roles.")
    if role >= me.top_role:
        raise WarError(
            f"Роль {role.mention} выше или равна роли бота — снять нельзя."
        )

    if not guild.chunked:
        await guild.chunk(cache=True)

    members = [m for m in role.members]
    removed = 0
    failed = 0
    reason = "/war reset militia — роспуск дружины"
    for member in members:
        try:
            await member.remove_roles(role, reason=reason)
            removed += 1
            await asyncio.sleep(0.35)
        except discord.HTTPException:
            failed += 1

    system_logger.info(
        "Militia reset on guild %s: removed=%s failed=%s role=%s",
        guild.id,
        removed,
        failed,
        role.id,
    )
    return removed, failed, role.name

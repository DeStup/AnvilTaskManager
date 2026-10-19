"""Slash-команды управления войнами."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands

from services import war_service
from services.war_service import WarError
from utils.formatting import defer, format_timestamp, reply
from utils.permissions import has_war_permission

if TYPE_CHECKING:
    from bot import TaskBot


def _war_line(war: dict) -> str:
    end = format_timestamp(war.get("ended_at"), "f") if war.get("ended_at") else "идёт"
    return (
        f"**War #{war['number']}**\n"
        f"Start: {format_timestamp(war['started_at'], 'f')}\n"
        f"End: {end}"
    )


def setup(bot: TaskBot) -> None:
    war = app_commands.Group(
        name="war",
        description="Управление войнами Anvil Empires",
    )

    @war.command(name="start", description="Начать новую войну")
    @app_commands.describe(
        number="Номер войны (по умолчанию следующий)",
        hours_ago="Сколько часов назад началась (пусто = сейчас), напр. 3",
    )
    async def war_start(
        interaction: discord.Interaction,
        number: int | None = None,
        hours_ago: app_commands.Range[float, 0, 720] | None = None,
    ) -> None:
        if not has_war_permission(interaction):
            await reply(interaction, "❌ Недостаточно прав (нужна роль для /war).")
            return
        try:
            result, attached = await war_service.astart_war(
                number=number,
                hours_ago=hours_ago,
            )
        except WarError as exc:
            await reply(interaction, f"❌ {exc}")
            return
        except ValueError as exc:
            await reply(interaction, f"❌ {exc}")
            return
        extra = (
            f"\nПривязано задач без войны: **{attached}**"
            if attached
            else ""
        )
        await reply(
            interaction,
            f"✅ Война начата.\n{_war_line(result)}{extra}",
        )

    @war.command(name="end", description="Завершить войну")
    @app_commands.describe(
        number="Номер войны (по умолчанию текущая открытая)",
        hours_ago="Сколько часов назад закончилась (пусто = сейчас), напр. 3",
    )
    async def war_end(
        interaction: discord.Interaction,
        number: int | None = None,
        hours_ago: app_commands.Range[float, 0, 720] | None = None,
    ) -> None:
        if not has_war_permission(interaction):
            await reply(interaction, "❌ Недостаточно прав (нужна роль для /war).")
            return
        try:
            result = await war_service.aend_war(
                number=number,
                hours_ago=hours_ago,
            )
        except WarError as exc:
            await reply(interaction, f"❌ {exc}")
            return
        except ValueError as exc:
            await reply(interaction, f"❌ {exc}")
            return
        await reply(
            interaction,
            f"✅ Война завершена.\n{_war_line(result)}",
        )

    @war.command(name="current", description="Текущая активная война")
    async def war_current(interaction: discord.Interaction) -> None:
        war_row = await war_service.acurrent_war()
        if war_row is None:
            await reply(interaction, "Сейчас нет активной войны.")
            return
        await reply(interaction, _war_line(war_row))

    @war.command(name="list", description="Список последних войн")
    @app_commands.describe(limit="Сколько войн показать (1–25)")
    async def war_list(
        interaction: discord.Interaction,
        limit: app_commands.Range[int, 1, 25] = 10,
    ) -> None:
        rows = await war_service.alist_recent_wars(limit=int(limit))
        if not rows:
            await reply(interaction, "Войн в базе нет.")
            return
        lines: list[str] = []
        for w in rows:
            end = (
                format_timestamp(w["ended_at"], "d")
                if w.get("ended_at")
                else "идёт"
            )
            lines.append(
                f"**#{w['number']}** · "
                f"{format_timestamp(w['started_at'], 'd')} → {end}"
            )
        await reply(interaction, "\n".join(lines))

    reset = app_commands.Group(
        name="reset",
        description="Сброс / роспуск",
        parent=war,
    )

    @reset.command(
        name="militia",
        description="Роспуск дружины — снять роль со всех участников",
    )
    async def war_reset_militia(interaction: discord.Interaction) -> None:
        if not has_war_permission(interaction):
            await reply(interaction, "❌ Недостаточно прав (нужна роль для /war).")
            return
        if interaction.guild is None:
            await reply(interaction, "❌ Команда только на сервере.")
            return
        if not await defer(interaction):
            return
        try:
            removed, failed, role_name = await war_service.reset_militia(
                interaction.guild
            )
        except WarError as exc:
            await reply(interaction, f"❌ {exc}")
            return

        text = (
            f"✅ Дружина распущена.\n"
            f"Роль **{role_name}** снята с участников: **{removed}**"
        )
        if failed:
            text += f"\nНе удалось снять: **{failed}**"
        await reply(interaction, text)

    bot.tree.add_command(war)

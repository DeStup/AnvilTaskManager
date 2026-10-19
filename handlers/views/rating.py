"""Рейтинг исполнителей с переключением по войнам."""

from __future__ import annotations

from typing import Any

import discord

from handlers.views.base import BaseView
from services import database as db


def build_rating_embed(
    rows: list[dict[str, Any]],
    *,
    caller_id: str,
    war_number: int,
    me: dict[str, Any] | None = None,
) -> discord.Embed:
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}

    def format_line(place: int, row: dict[str, Any]) -> str:
        mark = medals.get(place, f"`{place}.`")
        count = int(row["resolved_tasks"] or 0)
        user_id = row.get("user_id")
        mention = f"<@{user_id}>" if user_id else (row.get("user_name") or "unknown")
        return f"{mark} {mention} — **{count}**"

    title = f"🏆 Рейтинг исполнителей · War #{war_number}"

    if not rows:
        return discord.Embed(
            title=title,
            description="Нет исполнителей с выполненными задачами.",
            color=discord.Color.gold(),
        )

    lines: list[str] = []
    in_top = False
    for i, row in enumerate(rows, start=1):
        if str(row.get("user_id")) == caller_id:
            in_top = True
        lines.append(format_line(i, row))

    if not in_top and me:
        lines.append("...")
        lines.append(format_line(int(me["rank"]), me))

    return discord.Embed(
        title=title,
        description="\n".join(lines),
        color=discord.Color.gold(),
    )


class WarRatingSelect(discord.ui.Select["RatingView"]):
    def __init__(
        self,
        wars: list[dict[str, Any]],
        selected: int,
    ) -> None:
        options: list[discord.SelectOption] = []
        for war in wars[:25]:
            number = int(war["number"])
            status = "идёт" if war.get("ended_at") is None else "завершена"
            options.append(
                discord.SelectOption(
                    label=f"War #{number}",
                    value=str(number),
                    description=f"{status} · задач: {war.get('task_count', 0)}",
                    default=selected == number,
                )
            )
        super().__init__(
            placeholder="Выберите войну…",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, RatingView)
        await view.apply_war(interaction, int(self.values[0]))


class RatingView(BaseView):
    """Select для переключения рейтинга по войнам с задачами."""

    def __init__(
        self,
        user_id: int,
        *,
        wars: list[dict[str, Any]],
        selected: int,
        caller_id: str,
        timeout: int = 180,
    ) -> None:
        super().__init__(user_id, timeout=timeout)
        self.wars = wars
        self.selected = selected
        self.caller_id = caller_id
        if wars:
            self.add_item(WarRatingSelect(wars, selected))

    async def apply_war(
        self,
        interaction: discord.Interaction,
        war_number: int,
    ) -> None:
        self.selected = war_number

        rows = await db.aget_rating(war_number=war_number)
        me = None
        if not any(str(r.get("user_id")) == self.caller_id for r in rows):
            me = await db.aget_user_rating(self.caller_id, war_number=war_number)

        embed = build_rating_embed(
            rows,
            caller_id=self.caller_id,
            war_number=war_number,
            me=me,
        )
        self.clear_items()
        self.add_item(WarRatingSelect(self.wars, war_number))
        await interaction.response.edit_message(embed=embed, view=self)

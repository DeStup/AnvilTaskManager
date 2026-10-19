"""Пагинация списков задач и рейтинга."""

from __future__ import annotations

from typing import Any

import discord
from discord.ui import Button

import config
from handlers.views.base import BaseView
from utils.formatting import format_timestamp, link_from_task


class BasePaginationView(BaseView):
    """Общая пагинация: кнопки ◀ ▶ и перерисовка embed."""

    def __init__(
        self,
        user_id: int,
        items: list[dict[str, Any]],
        items_per_page: int = 10,
        *,
        timeout: int = 120,
    ) -> None:
        super().__init__(user_id, timeout=timeout)
        self.items = items
        self.items_per_page = items_per_page
        self.current_page = 0
        self.total_pages = max(
            1,
            (len(items) + items_per_page - 1) // items_per_page,
        )
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.clear_items()

        prev_button = Button(label="◀", style=discord.ButtonStyle.secondary, row=0)
        prev_button.callback = self.prev_page
        prev_button.disabled = self.current_page == 0
        self.add_item(prev_button)

        self.add_item(
            Button(
                label=f"Страница {self.current_page + 1}/{self.total_pages}",
                style=discord.ButtonStyle.secondary,
                disabled=True,
                row=0,
            )
        )

        next_button = Button(label="▶", style=discord.ButtonStyle.secondary, row=0)
        next_button.callback = self.next_page
        next_button.disabled = self.current_page >= self.total_pages - 1
        self.add_item(next_button)

    async def prev_page(self, interaction: discord.Interaction) -> None:
        self.current_page -= 1
        await self._update_and_send(interaction)

    async def next_page(self, interaction: discord.Interaction) -> None:
        self.current_page += 1
        await self._update_and_send(interaction)

    async def _update_and_send(self, interaction: discord.Interaction) -> None:
        start = self.current_page * self.items_per_page
        end = min(start + self.items_per_page, len(self.items))
        embed = self.create_embed(self.items[start:end], start + 1, end)
        self._update_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    def create_embed(
        self,
        items: list[dict[str, Any]],
        start_num: int,
        end_num: int,
    ) -> discord.Embed:
        raise NotImplementedError

    def page_slice(self) -> tuple[list[dict[str, Any]], int, int]:
        start = self.current_page * self.items_per_page
        end = min(start + self.items_per_page, len(self.items))
        return self.items[start:end], start + 1, end


class PaginationView(BasePaginationView):
    """Пагинация списка задач."""

    def __init__(
        self,
        user_id: int,
        items: list[dict[str, Any]],
        items_per_page: int = 10,
        title: str = "Список",
        color: discord.Color = discord.Color.blue(),
    ) -> None:
        self.title = title
        self.color = color
        super().__init__(user_id, items, items_per_page)

    def create_embed(
        self,
        items: list[dict[str, Any]],
        start_num: int,
        end_num: int,
    ) -> discord.Embed:
        embed = discord.Embed(title=self.title, color=self.color)
        blocks: list[str] = []

        for item in items:
            description_text = item["description"]
            if len(description_text) > 80:
                description_text = description_text[:77] + "..."

            if item.get("completed_at"):
                executor = (
                    f"⚙️ <@{item['executor_id']}>"
                    if item.get("executor_id")
                    else "⚙️ Неизвестно"
                )
                blocks.append(
                    f"**{description_text}**\n"
                    f"-# 👤 <@{item['author_id']}> • {executor}\n"
                    f"-# ✅ {format_timestamp(item['completed_at'], 'd')}"
                )
            else:
                status = item["status"]
                emoji = config.STATUS_EMOJI.get(status, "📋")
                name = config.STATUS_NAME.get(status, status)
                executor = (
                    f"⚙️ <@{item['executor_id']}>"
                    if item.get("executor_id")
                    else "⚙️ ❌"
                )
                link = link_from_task(item)
                details = (
                    f"-# {emoji} {name} • "
                    f"📅 {format_timestamp(item['created_at'], 'd')}"
                )
                if link:
                    details += f" • [Перейти]({link})"
                blocks.append(
                    f"**{description_text}**\n"
                    f"-# 👤 <@{item['author_id']}> • {executor}\n"
                    f"{details}"
                )

        embed.description = "\n".join(blocks) if blocks else None
        return embed

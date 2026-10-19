"""Главное админ-меню задач."""

from __future__ import annotations

import discord
from discord.ui import Button

from handlers.views.base import BaseView
from handlers.views.clear import ClearView
from handlers.views.select import TaskSelectView
from services import task_service
from utils.permissions import has_permission


class TaskMenuView(BaseView):
    def __init__(self, user_id: int) -> None:
        super().__init__(user_id, timeout=180)
        self._setup_buttons()

    def _setup_buttons(self) -> None:
        self.add_item(
            self._create_button(
                "Список задач",
                discord.ButtonStyle.primary,
                "📋",
                self.list_button,
                0,
            )
        )
        self.add_item(
            self._create_button(
                "Архив",
                discord.ButtonStyle.secondary,
                "📦",
                self.archive_button,
                0,
            )
        )
        self.add_item(
            self._create_button(
                "Удалить задачу",
                discord.ButtonStyle.danger,
                "🗑️",
                self.delete_button,
                1,
            )
        )
        self.add_item(
            self._create_button(
                "Очистка",
                discord.ButtonStyle.danger,
                "🧹",
                self.clear_button,
                1,
            )
        )

    def _create_button(
        self,
        label: str,
        style: discord.ButtonStyle,
        emoji: str,
        callback_func,
        row: int,
    ) -> Button:
        button = Button(label=label, style=style, emoji=emoji, row=row)
        button.callback = callback_func
        return button

    async def list_button(self, interaction: discord.Interaction) -> None:
        await task_service.show_task_list(interaction)

    async def archive_button(self, interaction: discord.Interaction) -> None:
        await task_service.show_archive(interaction)

    async def delete_button(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="🗑️ Удаление задачи",
            description=(
                "Выберите задачу для удаления "
                "(доступно только для автора или администратора):"
            ),
            color=discord.Color.red(),
        )
        view = TaskSelectView("delete", interaction.user.id)
        await interaction.response.send_message(
            embed=embed,
            view=view,
            ephemeral=True,
        )

    async def clear_button(self, interaction: discord.Interaction) -> None:
        if not has_permission(interaction):
            await interaction.response.send_message(
                "❌ У вас нет прав на очистку. "
                "Только администраторы и разработчики могут использовать эту функцию.",
                ephemeral=True,
            )
            return

        embed = discord.Embed(
            title="🧹 Очистка данных",
            description=(
                "Выберите тип данных для очистки из списка ниже.\n\n"
                "⚠️ **ВНИМАНИЕ!** Это действие необратимо!\n"
                "После подтверждения данные будут удалены навсегда."
            ),
            color=discord.Color.red(),
        )
        embed.add_field(
            name="Доступные типы очистки:",
            value=(
                "📊 **Очистить статистику** — удалить счётчики участников\n"
                "📋 **Очистить активные задачи** — удалить все открытые и в работе задачи\n"
                "📦 **Очистить архив** — удалить все завершенные задачи"
            ),
            inline=False,
        )
        await interaction.response.send_message(
            embed=embed,
            view=ClearView(),
            ephemeral=True,
        )

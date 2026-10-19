"""UI очистки данных."""

from __future__ import annotations

import discord
from discord.ui import Select, View

import config
from handlers.views.modals import ConfirmClearModal


class ClearSelect(Select):
    def __init__(self) -> None:
        options = [
            discord.SelectOption(
                label=value["name"],
                value=key,
                emoji=value["emoji"],
                description=value["description"],
            )
            for key, value in config.CLEAR_TYPES.items()
        ]
        super().__init__(
            placeholder="🔧 Выберите что очистить...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.values[0] not in config.CLEAR_TYPES:
            await interaction.response.send_message(
                "❌ Неверный выбор.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(ConfirmClearModal(self.values[0]))


class ClearView(View):
    def __init__(self) -> None:
        super().__init__(timeout=60)
        self.add_item(ClearSelect())

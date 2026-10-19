"""Модальные окна."""

from __future__ import annotations

import discord
from discord.ui import Modal, TextInput

import config
from services import task_service
from services.channel_log import send_simple_log
from utils.formatting import defer, get_user_info, reply
from utils.logging_setup import action_logger, error_logger


class TaskDescriptionModal(Modal, title="📝 Новая задача"):
    description = TextInput(
        label="Описание задачи",
        placeholder="Подробное описание задачи...",
        required=True,
        style=discord.TextStyle.paragraph,
        max_length=config.TASK_DESCRIPTION_MAX,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            task_id = await task_service.create_task(
                interaction,
                self.description.value,
            )
            await reply(interaction, f"✅ Задача #{task_id} создана!")
        except Exception as exc:
            error_logger.error(f"Error creating task: {exc}", exc_info=True)
            await reply(interaction, f"❌ Ошибка: {exc}")


class ConfirmClearModal(Modal, title="⚠️ Подтверждение очистки"):
    confirm = TextInput(
        label="Введите 'ПОДТВЕРДИТЬ' для подтверждения",
        placeholder="ПОДТВЕРДИТЬ",
        required=True,
        max_length=20,
    )

    def __init__(self, clear_type: str) -> None:
        super().__init__()
        self.clear_type = clear_type

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if self.confirm.value != "ПОДТВЕРДИТЬ":
            await reply(
                interaction,
                "❌ Очистка отменена: неверное подтверждение.",
            )
            return

        clear_type_name = config.CLEAR_TYPES[self.clear_type]["name"]
        try:
            await defer(interaction, ephemeral=True)
            ok, message = await task_service.clear_data(interaction, self.clear_type)
            if not ok:
                await reply(interaction, f"❌ {message}")
                return

            action_logger.info(
                f"{get_user_info(interaction)} cleared {clear_type_name}"
            )
            await send_simple_log(
                interaction.client,
                f"🧹 **{clear_type_name}**",
                interaction.user.mention,
                discord.Color.red(),
                message,
            )
            await reply(interaction, message)
        except Exception as exc:
            error_logger.error(
                f"Error clearing {self.clear_type}: {exc}",
                exc_info=True,
            )
            await reply(interaction, f"❌ Ошибка при очистке: {exc}")

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
    ) -> None:
        error_logger.error(f"Modal error: {error}", exc_info=True)
        await reply(interaction, f"❌ Ошибка: {error}")


class TaskCommentModal(Modal):
    """Комментарий при завершении или возврате задачи (необязательный)."""

    comment = TextInput(
        label="Комментарий",
        placeholder="Можно оставить пустым — тогда ветка обсуждения не появится",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=config.TASK_COMMENT_MAX,
    )

    def __init__(self, task_id: str, action: str) -> None:
        title = (
            "💬 Завершение задачи"
            if action == "complete"
            else "💬 Возврат задачи"
        )
        super().__init__(title=title)
        self.task_id = task_id
        self.action = action

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text = (self.comment.value or "").strip()
        try:
            if self.action == "complete":
                await task_service.complete_task_action(
                    interaction,
                    self.task_id,
                    comment=text,
                )
            else:
                await task_service.return_task_action(
                    interaction,
                    self.task_id,
                    comment=text,
                )
        except Exception as exc:
            error_logger.error(
                f"Comment modal ({self.action}) error: {exc}",
                exc_info=True,
            )
            await reply(interaction, f"❌ Ошибка: {exc}")

"""Персистентные кнопки задач через DynamicItem (один handler на все сообщения)."""

from __future__ import annotations

import re

import discord
from discord.ui import Button, DynamicItem, View

import config
from services import database as db
from services import task_service


_TASK_ID = r"(?P<task_id>[0-9a-fA-F]+)"


class AcceptButton(DynamicItem[Button], template=rf"accept_{_TASK_ID}"):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            Button(
                label="Принять",
                style=discord.ButtonStyle.success,
                emoji="✅",
                custom_id=f"accept_{task_id}",
            )
        )
        self.task_id = task_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item,
        match: re.Match[str],
        /,
    ) -> AcceptButton:
        return cls(match["task_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await task_service.accept_task_action(interaction, self.task_id)


class CompleteButton(DynamicItem[Button], template=rf"complete_{_TASK_ID}"):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            Button(
                label="Завершить",
                style=discord.ButtonStyle.success,
                emoji="✅",
                custom_id=f"complete_{task_id}",
            )
        )
        self.task_id = task_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item,
        match: re.Match[str],
        /,
    ) -> CompleteButton:
        return cls(match["task_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from handlers.views.modals import TaskCommentModal

        task = await db.aget_task(self.task_id)
        if (
            not task
            or task["status"] != config.STATUS_IN_PROGRESS
            or task.get("executor_id") != str(interaction.user.id)
        ):
            await interaction.response.send_message(
                "❌ Вы не можете завершить чужую задачу.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            TaskCommentModal(self.task_id, "complete")
        )


class AbandonButton(DynamicItem[Button], template=rf"abandon_{_TASK_ID}"):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            Button(
                label="Отказаться",
                style=discord.ButtonStyle.secondary,
                emoji="↩️",
                custom_id=f"abandon_{task_id}",
            )
        )
        self.task_id = task_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item,
        match: re.Match[str],
        /,
    ) -> AbandonButton:
        return cls(match["task_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await task_service.abandon_task_action(interaction, self.task_id)


class ConfirmButton(DynamicItem[Button], template=rf"confirm_{_TASK_ID}"):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            Button(
                label="Подтвердить",
                style=discord.ButtonStyle.success,
                emoji="✅",
                custom_id=f"confirm_{task_id}",
            )
        )
        self.task_id = task_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item,
        match: re.Match[str],
        /,
    ) -> ConfirmButton:
        return cls(match["task_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await task_service.confirm_task_action(interaction, self.task_id)


class ReturnButton(DynamicItem[Button], template=rf"return_{_TASK_ID}"):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            Button(
                label="Вернуть",
                style=discord.ButtonStyle.secondary,
                emoji="🔄",
                custom_id=f"return_{task_id}",
            )
        )
        self.task_id = task_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item,
        match: re.Match[str],
        /,
    ) -> ReturnButton:
        return cls(match["task_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from handlers.views.modals import TaskCommentModal
        from utils.permissions import has_permission

        task = await db.aget_task(self.task_id)
        if not task or task["status"] != config.STATUS_PENDING_APPROVAL:
            await interaction.response.send_message(
                "❌ Задача не найдена.",
                ephemeral=True,
            )
            return
        if task["author_id"] != str(interaction.user.id) and not has_permission(
            interaction
        ):
            await interaction.response.send_message(
                "❌ Только автор может вернуть задачу в работу.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            TaskCommentModal(self.task_id, "return")
        )


class DeleteButton(DynamicItem[Button], template=rf"delete_{_TASK_ID}"):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            Button(
                label="Удалить",
                style=discord.ButtonStyle.danger,
                emoji="🗑️",
                custom_id=f"delete_{task_id}",
            )
        )
        self.task_id = task_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item,
        match: re.Match[str],
        /,
    ) -> DeleteButton:
        return cls(match["task_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await task_service.delete_task_action(interaction, self.task_id)


DYNAMIC_TASK_ITEMS: tuple[type[DynamicItem], ...] = (
    AcceptButton,
    CompleteButton,
    AbandonButton,
    ConfirmButton,
    ReturnButton,
    DeleteButton,
)


class PersistentTaskView(View):
    """View сообщения задачи (кнопки — DynamicItem, живут после рестарта)."""

    def __init__(self, task_id: str, status: str | None = None) -> None:
        super().__init__(timeout=None)
        self.task_id = task_id
        resolved = status
        if resolved is None:
            task = db.get_task(task_id)
            resolved = task["status"] if task else None
        if not resolved:
            return
        self._add_buttons(resolved)

    def _add_buttons(self, status: str) -> None:
        if status == config.STATUS_OPEN:
            self.add_item(AcceptButton(self.task_id))
            self.add_item(DeleteButton(self.task_id))
        elif status == config.STATUS_IN_PROGRESS:
            self.add_item(CompleteButton(self.task_id))
            self.add_item(AbandonButton(self.task_id))
            self.add_item(DeleteButton(self.task_id))
        elif status == config.STATUS_PENDING_APPROVAL:
            self.add_item(ConfirmButton(self.task_id))
            self.add_item(ReturnButton(self.task_id))
            self.add_item(DeleteButton(self.task_id))

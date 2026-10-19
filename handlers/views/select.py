"""Select-меню задач."""

from __future__ import annotations

from typing import Any

import discord
from discord.ui import Select

import config
from handlers.views.base import BaseView
from services import database as db
from services import task_service


class TaskSelect(Select):
    def __init__(
        self,
        action_type: str,
        user_id: int,
        task_status: str | None = None,
    ) -> None:
        self.action_type = action_type
        self.user_id = user_id
        if task_status:
            tasks = db.fetch_all(
                "SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC",
                (task_status,),
            )
        else:
            tasks = db.fetch_all(
                """
                SELECT * FROM tasks
                WHERE status IN ('open', 'in_progress')
                ORDER BY CASE status
                    WHEN 'open' THEN 1
                    WHEN 'in_progress' THEN 2
                END, created_at DESC
                """
            )
        options = self._build_options(tasks, action_type, user_id)
        super().__init__(
            placeholder="🔍 Выберите задачу...",
            min_values=1,
            max_values=1,
            options=options,
        )

    def _build_options(
        self,
        tasks: list[dict[str, Any]],
        action_type: str,
        user_id: int,
    ) -> list[discord.SelectOption]:
        if action_type == "take":
            filtered = [t for t in tasks if t["status"] == "open"]
        elif action_type == "my_tasks":
            filtered = [
                t
                for t in tasks
                if t["executor_id"] == str(user_id) and t["status"] == "in_progress"
            ]
        elif action_type == "archive":
            filtered = [t for t in tasks if t["status"] == "completed"]
        else:
            filtered = tasks

        if not filtered:
            return [
                discord.SelectOption(
                    label="Нет задач",
                    value="none",
                    description="Список пуст",
                    emoji="📭",
                )
            ]

        options: list[discord.SelectOption] = []
        for task in filtered[: config.SELECT_MAX_OPTIONS]:
            emoji = config.STATUS_EMOJI.get(task["status"], "📋")
            options.append(
                discord.SelectOption(
                    label=f"{emoji} {task['id']}",
                    value=task["id"],
                    description=f"{task['description'][:50]}...",
                    emoji="📋",
                )
            )
        return options

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.values[0] == "none":
            await interaction.response.send_message(
                "Нет доступных задач.",
                ephemeral=True,
            )
            return

        task_id = self.values[0]
        if self.action_type == "take":
            await task_service.accept_task_action(interaction, task_id)
        elif self.action_type == "delete":
            await task_service.delete_task_action(interaction, task_id)
        elif self.action_type == "view":
            await task_service.show_task_detail(interaction, task_id)
        elif self.action_type == "my_tasks":
            await task_service.show_my_task_detail(interaction, task_id)


class TaskSelectView(BaseView):
    def __init__(
        self,
        action_type: str,
        user_id: int,
        task_status: str | None = None,
    ) -> None:
        super().__init__(user_id, timeout=60)
        self.add_item(TaskSelect(action_type, user_id, task_status))

"""Регистрация обработчиков команд и событий."""

from __future__ import annotations

from typing import TYPE_CHECKING

from handlers import check, events, tags, tasks, voice, wars

if TYPE_CHECKING:
    from bot import TaskBot


def setup(bot: TaskBot) -> None:
    """Подключает все handlers к боту."""
    events.setup(bot)
    tasks.setup(bot)
    tags.setup(bot)
    voice.setup(bot)
    wars.setup(bot)
    check.setup(bot)

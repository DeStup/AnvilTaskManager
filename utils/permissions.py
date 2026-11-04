"""Проверки прав доступа."""

from __future__ import annotations

import discord

import config


def has_permission(interaction: discord.Interaction) -> bool:
    """Админ-меню, очистка, подтверждение чужих задач."""
    user = interaction.user
    if user.id in config.ALLOWED_USERS:
        return True
    if isinstance(user, discord.Member):
        perms = user.guild_permissions
        return bool(perms.administrator or perms.manage_guild)
    return False


def has_war_permission(interaction: discord.Interaction) -> bool:
    """Команды /war: роль WAR_ROLE_ID или ALLOWED_USERS."""
    user = interaction.user
    if user.id in config.ALLOWED_USERS:
        return True
    if not config.WAR_ROLE_ID:
        return False
    if isinstance(user, discord.Member):
        return any(role.id == config.WAR_ROLE_ID for role in user.roles)
    return False


def has_mod_permission(interaction: discord.Interaction) -> bool:
    """Модераторские команды (/admin check): админы или права модерации."""
    user = interaction.user
    if user.id in config.ALLOWED_USERS:
        return True
    if isinstance(user, discord.Member):
        perms = user.guild_permissions
        return bool(
            perms.administrator
            or perms.manage_guild
            or perms.manage_messages
            or perms.moderate_members
            or perms.kick_members
            or perms.ban_members
        )
    return False

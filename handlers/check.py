"""Slash-команды модераторской проверки (/admin check)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from services.steam_service import (
    SteamGame,
    SteamProfile,
    collect_steam_refs_from_message,
    fetch_steam_profile,
    format_playtime_hours,
)
from utils.formatting import defer, reply
from utils.permissions import has_mod_permission

if TYPE_CHECKING:
    from bot import TaskBot

_MESSAGE_LINK_RE = re.compile(
    r"(?:https?://)?(?:ptb\.|canary\.)?discord(?:app)?\.com/channels/"
    r"(?P<guild>\d+)/(?P<channel>\d+)/(?P<message>\d+)",
    re.IGNORECASE,
)
_SNOWFLAKE_RE = re.compile(r"^\d{17,20}$")


def _discord_ts(dt: datetime | None, style: str = "f") -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return f"<t:{int(dt.timestamp())}:{style}>"


def _parse_message_ref(
    raw: str,
    interaction: discord.Interaction,
) -> tuple[int, int] | str:
    """
    → (channel_id, message_id) или строка ошибки.
    Принимает snowflake или ссылку на сообщение.
    """
    text = (raw or "").strip()
    m = _MESSAGE_LINK_RE.search(text)
    if m:
        return int(m.group("channel")), int(m.group("message"))
    if _SNOWFLAKE_RE.fullmatch(text):
        if interaction.channel is None:
            return "Команда должна вызываться в канале (или передайте ссылку)."
        return interaction.channel.id, int(text)
    return "Укажите ID сообщения или ссылку на него."


def _account_signals(user: discord.User | discord.Member) -> list[str]:
    """Эвристики «чистоты» на основе того, что отдаёт Discord."""
    signals: list[str] = []
    age_days = (datetime.now(timezone.utc) - user.created_at).days
    if age_days < 30:
        signals.append("⚠ Аккаунт младше 30 дней")
    elif age_days < 365:
        signals.append("⚠ Аккаунт младше 1 года")
    else:
        signals.append("✅ Возраст аккаунта в норме")

    if user.avatar is None:
        signals.append("⚠ Нет кастомного аватара (дефолтный)")
    else:
        signals.append("✅ Есть аватар")

    if user.bot:
        signals.append("⚠ Это бот")
    if getattr(user, "system", False):
        signals.append("⚠ System-аккаунт")

    flags = user.public_flags
    if getattr(flags, "spammer", False):
        signals.append("⚠ Discord пометил как spammer")

    if isinstance(user, discord.Member):
        if user.pending:
            signals.append("⚠ Не прошёл membership screening")
        if user.is_timed_out():
            until = user.timed_out_until
            signals.append(
                f"⚠ Таймаут до {_discord_ts(until, 'f')}"
                if until
                else "⚠ В таймауте"
            )
        if user.premium_since:
            signals.append(f"✅ Nitro boost с {_discord_ts(user.premium_since, 'd')}")
        mflags = getattr(user, "flags", None)
        if mflags is not None:
            if getattr(mflags, "did_rejoin", False):
                signals.append("ℹ Повторно заходил на сервер")
            if getattr(mflags, "bypasses_verification", False):
                signals.append("ℹ Обходит верификацию сервера")
            if getattr(mflags, "completed_onboarding", False):
                signals.append("✅ Онбординг пройден")
            elif getattr(mflags, "started_onboarding", False):
                signals.append("ℹ Онбординг начат, не завершён")

    return signals


def _discord_embed_color(user: discord.User | discord.Member) -> discord.Color:
    age_days = (datetime.now(timezone.utc) - user.created_at).days
    if age_days < 30:
        return discord.Color.red()
    if age_days < 365:
        return discord.Color.orange()
    return discord.Color.blurple()


def _build_discord_embed(
    user: discord.User | discord.Member,
) -> discord.Embed:
    embed = discord.Embed(
        title="Проверка Discord",
        color=_discord_embed_color(user),
        timestamp=datetime.now(timezone.utc),
    )

    created = user.created_at
    embed.add_field(
        name="Регистрация Discord",
        value=f"{_discord_ts(created, 'f')}\n({_discord_ts(created, 'R')})",
        inline=False,
    )

    if isinstance(user, discord.Member) and user.joined_at:
        joined = user.joined_at
        embed.add_field(
            name="На сервере с",
            value=f"{_discord_ts(joined, 'f')}\n({_discord_ts(joined, 'R')})",
            inline=False,
        )

    embed.add_field(
        name="Сигналы аккаунта",
        value="\n".join(_account_signals(user)),
        inline=False,
    )

    return embed


def _format_playtime_line(
    label: str,
    game: SteamGame | None,
    *,
    visible: bool,
) -> str:
    if not visible:
        return f"**{label}** — скрыто"
    minutes = game.playtime_forever_min if game else 0
    return f"**{label}** — {format_playtime_hours(minutes)}"


def _build_steam_embed(profile: SteamProfile, _ref: str) -> discord.Embed:
    if profile.error and not profile.steam_id:
        return discord.Embed(
            title="Steam",
            description=f"❌ {profile.error}",
            color=discord.Color.red(),
        )

    steam_age_days = None
    if profile.created_at:
        steam_age_days = (datetime.now(timezone.utc) - profile.created_at).days

    econ = (profile.economy_ban or "none").lower()
    current_ban = bool(profile.community_banned) or econ not in ("none", "")
    had_bans = bool(
        profile.vac_banned
        or profile.number_of_vac_bans
        or profile.number_of_game_bans
        or current_ban
    )
    low_level = profile.steam_level is not None and profile.steam_level < 3
    few_games = (
        profile.games_visible
        and profile.game_count is not None
        and profile.game_count < 10
    )

    # Красный: активный бан или Steam < 1 года
    # Рыжий: были баны / уровень < 3 / игр < 10
    if current_ban or (steam_age_days is not None and steam_age_days < 365):
        color = discord.Color.red()
    elif had_bans or low_level or few_games:
        color = discord.Color.orange()
    else:
        color = discord.Color.green()

    title = profile.persona_name or "Steam"
    link = profile.profile_url or f"https://steamcommunity.com/profiles/{profile.steam_id}"
    embed = discord.Embed(title=f"Steam — {title}", url=link, color=color)

    level_text = (
        str(profile.steam_level) if profile.steam_level is not None else "скрыто"
    )
    games_text = (
        str(profile.game_count)
        if profile.games_visible and profile.game_count is not None
        else "скрыто"
    )
    embed.add_field(name="Уровень", value=level_text, inline=True)
    embed.add_field(name="Игр", value=games_text, inline=True)
    if profile.country_code:
        embed.add_field(name="Страна", value=profile.country_code, inline=True)

    if profile.created_at:
        embed.add_field(
            name="Создан (Steam)",
            value=(
                f"{_discord_ts(profile.created_at, 'f')}\n"
                f"({_discord_ts(profile.created_at, 'R')})"
            ),
            inline=False,
        )
    else:
        embed.add_field(
            name="Создан (Steam)",
            value="Скрыто / недоступно",
            inline=False,
        )

    ban_lines: list[str] = []
    if profile.vac_banned or profile.number_of_vac_bans:
        ban_lines.append(f"⚠ VAC: **{profile.number_of_vac_bans}**")
    else:
        ban_lines.append("✅ VAC: нет")
    if profile.number_of_game_bans:
        ban_lines.append(f"⚠ Game bans: **{profile.number_of_game_bans}**")
    else:
        ban_lines.append("✅ Game bans: нет")
    if profile.community_banned:
        ban_lines.append("⚠ Community ban")
    else:
        ban_lines.append("✅ Community ban: нет")
    if econ != "none":
        ban_lines.append(f"⚠ Economy ban: **{profile.economy_ban}**")
    else:
        ban_lines.append("✅ Economy ban: нет")
    if profile.days_since_last_ban is not None and (
        profile.vac_banned or profile.number_of_game_bans
    ):
        ban_lines.append(f"Дней с последнего бана: **{profile.days_since_last_ban}**")

    embed.add_field(name="Баны", value="\n".join(ban_lines), inline=False)

    embed.add_field(
        name="Наиграно",
        value="\n".join(
            [
                _format_playtime_line(
                    "Anvil Empires", profile.anvil, visible=profile.games_visible
                ),
                _format_playtime_line(
                    "Anvil Empires Pre-Alpha",
                    profile.anvil_prealpha,
                    visible=profile.games_visible,
                ),
            ]
        ),
        inline=False,
    )

    if profile.error:
        embed.set_footer(text=profile.error)

    return embed


async def _resolve_author(
    guild: discord.Guild | None,
    message: discord.Message,
) -> discord.User | discord.Member:
    author = message.author
    if guild is not None:
        member = guild.get_member(author.id)
        if member is None:
            try:
                member = await guild.fetch_member(author.id)
            except discord.HTTPException:
                member = None
        if member is not None:
            return member
    return author


def setup(bot: TaskBot) -> None:
    admin = app_commands.Group(
        name="admin",
        description="Админские команды",
    )

    @admin.command(
        name="check",
        description="Проверить автора сообщения (Discord + Steam из ссылки)",
    )
    @app_commands.describe(
        message_id="ID сообщения или ссылка на него",
        channel="Канал/тред с сообщением (если ID не из текущего)",
    )
    async def admin_check(
        interaction: discord.Interaction,
        message_id: str,
        channel: discord.TextChannel | discord.Thread | None = None,
    ) -> None:
        if not has_mod_permission(interaction):
            await reply(interaction, "❌ Недостаточно прав (нужны права модератора).")
            return

        if not await defer(interaction, ephemeral=True):
            return

        parsed = _parse_message_ref(message_id, interaction)
        if isinstance(parsed, str):
            await reply(interaction, f"❌ {parsed}")
            return

        ch_id, msg_id = parsed
        if channel is not None:
            ch_id = channel.id

        target: discord.abc.Messageable | None = channel
        if target is None and interaction.guild is not None:
            found = interaction.guild.get_channel_or_thread(ch_id)
            if isinstance(found, (discord.TextChannel, discord.Thread)):
                target = found
        if target is None and interaction.channel is not None:
            if interaction.channel.id == ch_id and isinstance(
                interaction.channel, (discord.TextChannel, discord.Thread)
            ):
                target = interaction.channel

        if target is None:
            await reply(
                interaction,
                "❌ Канал не найден. Укажите канал или вызовите команду там, где лежит сообщение.",
            )
            return

        try:
            message = await target.fetch_message(msg_id)
        except discord.NotFound:
            await reply(interaction, "❌ Сообщение с таким ID не найдено в канале.")
            return
        except discord.Forbidden:
            await reply(interaction, "❌ Нет доступа к каналу/сообщению.")
            return
        except discord.HTTPException as exc:
            await reply(interaction, f"❌ Не удалось получить сообщение: {exc}")
            return

        author = await _resolve_author(interaction.guild, message)
        embeds: list[discord.Embed] = [_build_discord_embed(author)]

        steam_refs = collect_steam_refs_from_message(message)
        if not steam_refs:
            content = (message.content or "").strip()
            if not content:
                steam_desc = (
                    "❌ Текст сообщения пустой (бот не видит content).\n"
                    "Включите **Message Content Intent** в Discord Developer Portal "
                    "и перезапустите бота."
                )
            else:
                steam_desc = (
                    "❌ В тексте сообщения не найдена ссылка на Steam "
                    "(profiles/…, /id/… или steamid64)."
                )
            embeds.append(
                discord.Embed(
                    title="Steam",
                    description=steam_desc,
                    color=discord.Color.orange(),
                )
            )
        else:
            for ref in steam_refs[:2]:
                profile = await fetch_steam_profile(ref)
                embeds.append(_build_steam_embed(profile, ref))

        await reply(interaction, embeds=embeds[:10])

    bot.tree.add_command(admin)

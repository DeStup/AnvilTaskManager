"""Steam Web API: профили, баны, библиотека."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote

import aiohttp

import config
from utils.logging_setup import error_logger

STEAM_API = "https://api.steampowered.com"

_ANVIL_APP_IDS = (
    config.ANVIL_EMPIRES_APP_ID,
    config.ANVIL_EMPIRES_PREALPHA_APP_ID,
)

# profiles / id / openid; хвостовой путь и ?query допускаются
_STEAM_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?steamcommunity\.com/"
    r"(?:"
    r"profiles/(?P<steamid64>\d{17})"
    r"|id/(?P<vanity>[A-Za-z0-9_\-]+)"
    r"|openid/id/(?P<openid>\d{17})"
    r")",
    re.IGNORECASE,
)
_STEAM_ID64_RE = re.compile(r"\b(7656119\d{10})\b")
# STEAM_0:1:xxxxx / [U:1:xxxxx]
_STEAM2_RE = re.compile(r"\bSTEAM_[0-5]:([01]):(\d+)\b", re.IGNORECASE)
_STEAM3_RE = re.compile(r"\[U:1:(\d+)\]", re.IGNORECASE)


def _steam2_to_64(y: int, z: int) -> str:
    return str(z * 2 + 76561197960265728 + y)


def _steam3_to_64(account_id: int) -> str:
    return str(account_id + 76561197960265728)


@dataclass
class SteamGame:
    app_id: int
    name: str
    playtime_forever_min: int
    playtime_2weeks_min: int = 0


@dataclass
class SteamProfile:
    steam_id: str
    persona_name: str = "—"
    profile_url: str = ""
    avatar_url: str = ""
    visibility: int = 0  # 1 private, 2 friends, 3 public
    created_at: datetime | None = None
    country_code: str | None = None
    # bans
    vac_banned: bool = False
    number_of_vac_bans: int = 0
    number_of_game_bans: int = 0
    days_since_last_ban: int | None = None
    economy_ban: str = "none"
    community_banned: bool = False
    # games / level
    games_visible: bool = False
    game_count: int | None = None
    steam_level: int | None = None
    anvil: SteamGame | None = None
    anvil_prealpha: SteamGame | None = None
    error: str | None = None


def extract_steam_refs(text: str) -> list[str]:
    """Уникальные steamid64 / vanity из текста (в порядке появления)."""
    found: list[str] = []
    seen: set[str] = set()

    def add(ref: str) -> None:
        key = ref.lower()
        if key not in seen:
            seen.add(key)
            found.append(ref)

    for m in _STEAM_URL_RE.finditer(text or ""):
        if m.group("steamid64"):
            add(m.group("steamid64"))
        elif m.group("openid"):
            add(m.group("openid"))
        elif m.group("vanity"):
            add(unquote(m.group("vanity")))
    for m in _STEAM_ID64_RE.finditer(text or ""):
        add(m.group(1))
    for m in _STEAM2_RE.finditer(text or ""):
        add(_steam2_to_64(int(m.group(1)), int(m.group(2))))
    for m in _STEAM3_RE.finditer(text or ""):
        add(_steam3_to_64(int(m.group(1))))
    return found


def _dedupe_refs(refs: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for ref in refs:
        key = ref.lower()
        if key not in seen:
            seen.add(key)
            out.append(ref)
    return out


_VANITY_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{2,32}$")
_STEAM_LABEL_RE = re.compile(r"steam", re.IGNORECASE)


def _refs_from_steam_labeled_value(value: str) -> list[str]:
    """Поле «Steam» / «Steam ID»: URL, steam64 или голый vanity."""
    text = (value or "").strip()
    if not text:
        return []
    refs = extract_steam_refs(text)
    if refs:
        return refs
    # Markdown-ссылка [text](url) уже покроется extract; голый nick:
    token = text.strip("<>[]() \t\"'`")
    if _VANITY_TOKEN_RE.fullmatch(token) and not token.isdigit():
        return [token]
    return []


def _labeled_refs_from_text(text: str) -> list[str]:
    """Строки «…Steam…: значение» — URL, steam64 или vanity."""
    refs: list[str] = []
    for line in (text or "").splitlines():
        if _STEAM_LABEL_RE.search(line):
            # Берём хвост после последнего ':' / '：', иначе всю строку
            value = line
            for sep in (":", "："):
                if sep in line:
                    value = line.rsplit(sep, 1)[-1].strip()
                    break
            refs.extend(_refs_from_steam_labeled_value(value or line))
    return refs


def collect_steam_refs_from_message(message: Any) -> list[str]:
    """Собирает Steam-ссылки из текста сообщения (и при наличии — embeds/кнопок)."""
    content = message.content or ""
    chunks: list[str] = [content]
    labeled_refs: list[str] = _labeled_refs_from_text(content)

    for emb in getattr(message, "embeds", None) or []:
        parts = [
            getattr(emb, "url", None),
            getattr(emb, "title", None),
            getattr(emb, "description", None),
        ]
        author = getattr(emb, "author", None)
        if author is not None:
            parts.extend(
                [getattr(author, "name", None), getattr(author, "url", None)]
            )
        footer = getattr(emb, "footer", None)
        if footer is not None:
            parts.append(getattr(footer, "text", None))
        for field in getattr(emb, "fields", None) or []:
            name = getattr(field, "name", None) or ""
            value = getattr(field, "value", None) or ""
            parts.extend([name, value])
            if _STEAM_LABEL_RE.search(name):
                labeled_refs.extend(_refs_from_steam_labeled_value(value))
        chunks.append(" ".join(p for p in parts if p))
        labeled_refs.extend(
            _labeled_refs_from_text(getattr(emb, "description", None) or "")
        )

    # Link-кнопки (часто «Steam» в тикетах)
    for row in getattr(message, "components", None) or []:
        children = getattr(row, "children", None)
        if children is None and hasattr(row, "components"):
            children = row.components
        for child in children or []:
            url = getattr(child, "url", None)
            if url:
                chunks.append(str(url))
            label = getattr(child, "label", None)
            if label and _STEAM_LABEL_RE.search(str(label)) and url:
                labeled_refs.extend(extract_steam_refs(str(url)))

    refs: list[str] = []
    for chunk in chunks:
        refs.extend(extract_steam_refs(chunk))
    refs.extend(labeled_refs)
    return _dedupe_refs(refs)


async def _get_json(
    session: aiohttp.ClientSession,
    path: str,
    params: dict[str, Any],
) -> dict[str, Any] | None:
    url = f"{STEAM_API}{path}"
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=12)) as resp:
            if resp.status != 200:
                error_logger.warning("Steam API %s → HTTP %s", path, resp.status)
                return None
            return await resp.json(content_type=None)
    except Exception as exc:
        error_logger.warning("Steam API %s failed: %s", path, exc)
        return None


async def resolve_steam_id(
    session: aiohttp.ClientSession,
    ref: str,
    api_key: str,
) -> str | None:
    if re.fullmatch(r"7656119\d{10}", ref):
        return ref
    data = await _get_json(
        session,
        "/ISteamUser/ResolveVanityURL/v1/",
        {"key": api_key, "vanityurl": ref},
    )
    if not data:
        return None
    resp = data.get("response") or {}
    if resp.get("success") == 1 and resp.get("steamid"):
        return str(resp["steamid"])
    return None


def _parse_game(raw: dict[str, Any]) -> SteamGame:
    return SteamGame(
        app_id=int(raw.get("appid") or 0),
        name=str(raw.get("name") or f"App {raw.get('appid')}"),
        playtime_forever_min=int(raw.get("playtime_forever") or 0),
        playtime_2weeks_min=int(raw.get("playtime_2weeks") or 0),
    )


def format_playtime_hours(minutes: int) -> str:
    if minutes <= 0:
        return "0 ч"
    hours = minutes / 60.0
    if hours < 10:
        return f"{hours:.1f} ч"
    return f"{hours:.0f} ч"


def _apply_anvil_playtime(profile: SteamProfile, game: SteamGame) -> None:
    """Берём максимальный известный playtime по app id (owned / recent)."""
    if game.app_id == config.ANVIL_EMPIRES_APP_ID:
        prev = profile.anvil
        if prev is None or game.playtime_forever_min > prev.playtime_forever_min:
            profile.anvil = game
    elif game.app_id == config.ANVIL_EMPIRES_PREALPHA_APP_ID:
        prev = profile.anvil_prealpha
        if prev is None or game.playtime_forever_min > prev.playtime_forever_min:
            profile.anvil_prealpha = game


async def fetch_steam_profile(ref: str) -> SteamProfile:
    """Полный отчёт по steamid64 или vanity."""
    api_key = config.STEAM_API_KEY
    if not api_key:
        return SteamProfile(
            steam_id="",
            error="STEAM_API_KEY не задан в .env",
        )

    async with aiohttp.ClientSession() as session:
        steam_id = await resolve_steam_id(session, ref, api_key)
        if not steam_id:
            return SteamProfile(steam_id="", error=f"Не удалось найти Steam: `{ref}`")

        profile = SteamProfile(steam_id=steam_id)

        summary = await _get_json(
            session,
            "/ISteamUser/GetPlayerSummaries/v2/",
            {"key": api_key, "steamids": steam_id},
        )
        players = ((summary or {}).get("response") or {}).get("players") or []
        if not players:
            profile.error = "Профиль Steam не найден"
            return profile

        p = players[0]
        profile.persona_name = str(p.get("personaname") or "—")
        profile.profile_url = str(p.get("profileurl") or "")
        profile.avatar_url = str(p.get("avatarfull") or p.get("avatarmedium") or "")
        profile.visibility = int(p.get("communityvisibilitystate") or 0)
        profile.country_code = p.get("loccountrycode")
        if p.get("timecreated"):
            profile.created_at = datetime.fromtimestamp(
                int(p["timecreated"]), tz=timezone.utc
            )

        bans_data = await _get_json(
            session,
            "/ISteamUser/GetPlayerBans/v1/",
            {"key": api_key, "steamids": steam_id},
        )
        ban_players = (bans_data or {}).get("players") or []
        if ban_players:
            b = ban_players[0]
            profile.vac_banned = bool(b.get("VACBanned"))
            profile.number_of_vac_bans = int(b.get("NumberOfVACBans") or 0)
            profile.number_of_game_bans = int(b.get("NumberOfGameBans") or 0)
            profile.community_banned = bool(b.get("CommunityBanned"))
            profile.economy_ban = str(b.get("EconomyBan") or "none")
            days = b.get("DaysSinceLastBan")
            if profile.vac_banned or profile.number_of_game_bans:
                profile.days_since_last_ban = int(days or 0)

        level_data = await _get_json(
            session,
            "/IPlayerService/GetSteamLevel/v1/",
            {"key": api_key, "steamid": steam_id},
        )
        level_resp = (level_data or {}).get("response") or {}
        if "player_level" in level_resp:
            profile.steam_level = int(level_resp["player_level"])

        # Полная библиотека: число игр + часы Anvil
        owned = await _get_json(
            session,
            "/IPlayerService/GetOwnedGames/v1/",
            {
                "key": api_key,
                "steamid": steam_id,
                "include_appinfo": 0,
                "include_played_free_games": 1,
            },
        )
        owned_resp = (owned or {}).get("response") or {}
        if owned is not None and ("game_count" in owned_resp or "games" in owned_resp):
            profile.games_visible = True
            games_raw = owned_resp.get("games") or []
            profile.game_count = int(owned_resp.get("game_count") or len(games_raw))
            for g in games_raw:
                app_id = int(g.get("appid") or 0)
                if app_id in _ANVIL_APP_IDS:
                    _apply_anvil_playtime(profile, _parse_game(g))
        else:
            profile.games_visible = False

        # Дополняем playtime из недавних
        recent = await _get_json(
            session,
            "/IPlayerService/GetRecentlyPlayedGames/v1/",
            {"key": api_key, "steamid": steam_id, "count": 10},
        )
        recent_resp = (recent or {}).get("response") or {}
        if "games" in recent_resp:
            if not profile.games_visible:
                profile.games_visible = True
            for g in recent_resp.get("games") or []:
                app_id = int(g.get("appid") or 0)
                if app_id in _ANVIL_APP_IDS:
                    _apply_anvil_playtime(profile, _parse_game(g))

        return profile

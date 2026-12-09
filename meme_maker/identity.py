import re
from dataclasses import dataclass
from typing import Any

CDN = "https://cdn.discordapp.com"

# Discord rejects webhook usernames containing these words.
_BLOCKED = re.compile(r"(discord|clyde)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Poster:
    user_id: int
    display_name: str
    avatar_url: str


def poster_from_member(member: dict[str, Any], guild_id: int) -> Poster:
    user = member["user"]
    user_id = int(user["id"])
    name = member.get("nick") or user.get("global_name") or user["username"]

    if member.get("avatar"):
        avatar = f"{CDN}/guilds/{guild_id}/users/{user_id}/avatars/{member['avatar']}.png?size=256"
    elif user.get("avatar"):
        avatar = f"{CDN}/avatars/{user_id}/{user['avatar']}.png?size=256"
    else:
        avatar = f"{CDN}/embed/avatars/{(user_id >> 22) % 6}.png"

    return Poster(user_id=user_id, display_name=webhook_safe_name(name, user["username"]), avatar_url=avatar)


def webhook_safe_name(name: str, fallback: str) -> str:
    for candidate in (name, fallback):
        cleaned = _BLOCKED.sub(lambda m: m.group(0)[0] + "​" + m.group(0)[1:], candidate).strip()[:80]
        if cleaned and cleaned.lower() not in ("everyone", "here"):
            return cleaned
    return "Someone"

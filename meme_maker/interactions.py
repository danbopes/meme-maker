import logging
from typing import Any

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

from .posting import PostRequest
from .urlguard import parse_url

PING = 1
APPLICATION_COMMAND = 2
PONG = 1
CHANNEL_MESSAGE = 4
DEFERRED_CHANNEL_MESSAGE = 5
EPHEMERAL = 1 << 6

# Discord's limit for servers without boosts; only used if an interaction ever arrives without one.
BASE_ATTACHMENT_LIMIT = 10 * 1024 * 1024

log = logging.getLogger(__name__)


class SignatureVerifier:
    def __init__(self, public_key_hex: str) -> None:
        self._key = VerifyKey(bytes.fromhex(public_key_hex))

    def verify(self, signature_hex: str | None, timestamp: str | None, body: bytes) -> bool:
        if not signature_hex or not timestamp:
            return False
        try:
            self._key.verify(timestamp.encode() + body, bytes.fromhex(signature_hex))
            return True
        except (BadSignatureError, ValueError):
            return False


def command_definition(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "type": 1,
        "description": "Post a video from a link (Facebook, Instagram, TikTok, YouTube, X, Reddit…)",
        "contexts": [0],
        "options": [
            {"type": 3, "name": "url", "description": "Link to the video", "required": True, "max_length": 2048},
            {"type": 3, "name": "caption", "description": "Text to post with it", "required": False, "max_length": 1500},
        ],
    }


def ephemeral(content: str) -> dict[str, Any]:
    return {"type": CHANNEL_MESSAGE, "data": {"content": content, "flags": EPHEMERAL, "allowed_mentions": {"parse": []}}}


def parse_post(interaction: dict[str, Any], max_upload: int) -> PostRequest | str:
    """The request, or the message to show when the command can't be accepted."""
    member = interaction.get("member")
    if interaction.get("guild_id") is None or member is None:
        return "This command only works in a server."

    options = {o["name"]: o.get("value") for o in interaction["data"].get("options", [])}
    url = parse_url(options.get("url"))
    if url is None:
        return "That doesn't look like a link. Paste the full `https://…` address."

    # Discord's limit for app replies is far higher than is sensible to upload (1 GiB was seen), so the
    # configured cap usually wins; Discord's number still applies if it is ever lower.
    discord_limit = interaction.get("attachment_size_limit")
    if not discord_limit:
        log.warning("interaction from guild %s had no attachment_size_limit, assuming %s bytes",
                    interaction.get("guild_id"), BASE_ATTACHMENT_LIMIT)
        discord_limit = BASE_ATTACHMENT_LIMIT
    size_limit = min(int(discord_limit), max_upload)

    return PostRequest(
        app_id=int(interaction["application_id"]),
        token=interaction["token"],
        user_id=int(member["user"]["id"]),
        url=url,
        caption=(options.get("caption") or "").strip() or None,
        size_limit=size_limit,
    )

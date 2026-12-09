import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiohttp

log = logging.getLogger(__name__)

API = "https://discord.com/api/v10"
NO_MENTIONS = {"parse": []}
THREAD_TYPES = {10, 11, 12}
POSTABLE_TYPES = {0, 5}  # text and announcement channels


class DiscordError(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Discord API returned {status}: {body[:500]}")
        self.status = status


@dataclass(frozen=True, slots=True)
class Webhook:
    id: int
    token: str


@dataclass(frozen=True, slots=True)
class Upload:
    path: Path
    filename: str


class DiscordApi:
    def __init__(self, session: aiohttp.ClientSession, bot_token: str) -> None:
        self._session = session
        self._auth = {"Authorization": f"Bot {bot_token}"}

    async def _request(self, method: str, path: str, *, json_body: Any = None, upload: Upload | None = None,
                       payload: dict[str, Any] | None = None, params: dict[str, str] | None = None,
                       auth: bool = True) -> Any:
        for _ in range(4):
            kwargs: dict[str, Any] = {"params": params, "headers": self._auth if auth else {}}
            if upload is not None:
                # The file handle is reopened on each attempt; a retried multipart body can't be replayed.
                form = aiohttp.FormData()
                form.add_field("payload_json", json.dumps(payload), content_type="application/json")
                handle = upload.path.open("rb")
                form.add_field("files[0]", handle, filename=upload.filename, content_type="video/mp4")
                kwargs["data"] = form
            else:
                handle = None
                kwargs["json"] = json_body
            try:
                async with self._session.request(method, API + path, **kwargs) as response:
                    if response.status == 429:
                        retry_after = float((await response.json()).get("retry_after", 1))
                        log.warning("rate limited on %s %s, retrying in %.1fs", method, path, retry_after)
                        await asyncio.sleep(retry_after)
                        continue
                    text = await response.text()
                    if response.status >= 400:
                        raise DiscordError(response.status, text)
                    return json.loads(text) if text else None
            finally:
                if handle is not None:
                    handle.close()
        raise DiscordError(429, "still rate limited after retries")

    async def application_id(self) -> int:
        return int((await self._request("GET", "/applications/@me"))["id"])

    async def register_guild_commands(self, app_id: int, guild_id: int, commands: list[dict[str, Any]]) -> None:
        await self._request("PUT", f"/applications/{app_id}/guilds/{guild_id}/commands", json_body=commands)

    async def guild_channels(self, guild_id: int) -> list[dict[str, Any]]:
        return await self._request("GET", f"/guilds/{guild_id}/channels")

    async def channel_webhooks(self, channel_id: int) -> list[dict[str, Any]]:
        return await self._request("GET", f"/channels/{channel_id}/webhooks")

    async def create_webhook(self, channel_id: int, name: str) -> dict[str, Any]:
        return await self._request("POST", f"/channels/{channel_id}/webhooks", json_body={"name": name})

    async def execute_webhook(self, webhook: Webhook, payload: dict[str, Any], upload: Upload,
                              thread_id: int | None) -> dict[str, Any]:
        params = {"wait": "true"}
        if thread_id is not None:
            params["thread_id"] = str(thread_id)
        return await self._request("POST", f"/webhooks/{webhook.id}/{webhook.token}", payload=payload,
                                   upload=upload, params=params, auth=False)

    async def create_message(self, channel_id: int, payload: dict[str, Any], upload: Upload) -> dict[str, Any]:
        return await self._request("POST", f"/channels/{channel_id}/messages", payload=payload, upload=upload)

    async def edit_original_response(self, app_id: int, token: str, content: str) -> None:
        await self._request("PATCH", f"/webhooks/{app_id}/{token}/messages/@original",
                            json_body={"content": content, "allowed_mentions": NO_MENTIONS}, auth=False)

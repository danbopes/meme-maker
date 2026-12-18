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
EPHEMERAL = 1 << 6
LOADING = 1 << 7


class DiscordError(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Discord API returned {status}: {body[:500]}")
        self.status = status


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

    async def register_global_commands(self, app_id: int, commands: list[dict[str, Any]]) -> None:
        await self._request("PUT", f"/applications/{app_id}/commands", json_body=commands)

    # The calls below authenticate with the interaction token in the URL, not the bot token.

    async def edit_original_response(self, app_id: int, token: str, payload: dict[str, Any],
                                     upload: Upload | None = None) -> dict[str, Any]:
        path = f"/webhooks/{app_id}/{token}/messages/@original"
        if upload is None:
            return await self._request("PATCH", path, json_body=payload, auth=False)
        return await self._request("PATCH", path, payload=payload, upload=upload, auth=False)

    async def delete_original_response(self, app_id: int, token: str) -> None:
        await self._request("DELETE", f"/webhooks/{app_id}/{token}/messages/@original", auth=False)

    async def create_followup(self, app_id: int, token: str, content: str, ephemeral: bool) -> None:
        await self._request("POST", f"/webhooks/{app_id}/{token}", auth=False,
                            json_body={"content": content, "allowed_mentions": NO_MENTIONS,
                                       "flags": EPHEMERAL if ephemeral else 0})

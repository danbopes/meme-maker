import asyncio
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config
from .discord_api import NO_MENTIONS, POSTABLE_TYPES, THREAD_TYPES, DiscordApi, DiscordError, Upload, Webhook
from .errors import UserFacingError
from .identity import Poster
from .media import fit_to_limit
from .urlguard import resolves_to_public
from .ytdlp import YtDlp

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PostRequest:
    app_id: int
    token: str
    guild_id: int
    channel_id: int
    channel_type: int | None
    parent_channel_id: int | None
    poster: Poster
    url: str
    caption: str | None
    size_limit: int


@dataclass(frozen=True, slots=True)
class Target:
    channel_id: int  # where the webhook lives
    thread_id: int | None


class PostService:
    """Runs /post jobs: download, fit to the upload limit, post as the user, report back privately."""

    def __init__(self, config: Config, discord: DiscordApi, ytdlp: YtDlp) -> None:
        self._config = config
        self._discord = discord
        self._ytdlp = ytdlp
        self._slots = asyncio.Semaphore(config.max_concurrent_jobs)
        self._pending = 0
        self._tasks: set[asyncio.Task[None]] = set()
        self._webhooks: dict[int, Webhook] = {}
        self._named_channel: int | None = None

    def try_submit(self, request: PostRequest) -> bool:
        if self._pending >= self._config.max_concurrent_jobs + self._config.max_queued_jobs:
            return False
        self._pending += 1
        task = asyncio.create_task(self._run(request))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    async def _run(self, request: PostRequest) -> None:
        job_dir = Path(self._config.work_dir) / "jobs" / uuid.uuid4().hex
        try:
            async with self._slots:
                job_dir.mkdir(parents=True)
                message = await asyncio.wait_for(self._post(request, job_dir), self._config.job_timeout_s)
            await self._reply(request, message)
        except UserFacingError as ex:
            await self._reply(request, f"❌ {ex}")
        except TimeoutError:
            log.warning("job for %s timed out", request.url)
            await self._reply(request, "❌ That took too long, so I gave up.")
        except Exception:
            log.exception("job for %s failed", request.url)
            await self._reply(request, "❌ Something went wrong posting that.")
        finally:
            self._pending -= 1
            shutil.rmtree(job_dir, ignore_errors=True)

    async def _reply(self, request: PostRequest, content: str) -> None:
        try:
            await self._discord.edit_original_response(request.app_id, request.token, content)
        except Exception:
            log.exception("couldn't update the interaction response")

    async def _post(self, request: PostRequest, job_dir: Path) -> str:
        if not await resolves_to_public(request.url):
            raise UserFacingError("That link doesn't point at a public website.")

        await self._ytdlp.ensure_fresh()
        remaining = self._config.job_timeout_s
        video = await self._ytdlp.download(request.url, job_dir, request.size_limit, timeout=remaining)
        video = await fit_to_limit(video, request.size_limit, self._config.ffmpeg_threads, timeout=remaining)

        target = await self._target(request)
        upload = Upload(path=video, filename="video.mp4")
        content = "\n".join(filter(None, [request.caption, f"-# [source](<{request.url}>)"]))

        message = await self._post_as_user(request, target, content, upload)
        if message is None:
            message = await self._discord.create_message(
                target.thread_id or target.channel_id,
                {"content": f"Posted by <@{request.poster.user_id}>\n{content}", "allowed_mentions": NO_MENTIONS,
                 "attachments": [{"id": 0, "filename": upload.filename}]},
                upload,
            )
        where = target.thread_id or target.channel_id
        return f"✅ Posted: https://discord.com/channels/{request.guild_id}/{where}/{message['id']}"

    async def _post_as_user(self, request: PostRequest, target: Target, content: str,
                            upload: Upload) -> dict[str, Any] | None:
        payload = {
            "content": content,
            "username": request.poster.display_name,
            "avatar_url": request.poster.avatar_url,
            "allowed_mentions": NO_MENTIONS,
            "attachments": [{"id": 0, "filename": upload.filename}],
        }
        for _ in range(2):
            webhook = await self._webhook(target.channel_id, request.app_id)
            if webhook is None:
                return None
            try:
                return await self._discord.execute_webhook(webhook, payload, upload, target.thread_id)
            except DiscordError as ex:
                if ex.status != 404:
                    raise
                # Someone deleted the webhook; make a new one.
                self._webhooks.pop(target.channel_id, None)
        return None

    async def _webhook(self, channel_id: int, app_id: int) -> Webhook | None:
        if cached := self._webhooks.get(channel_id):
            return cached
        try:
            existing = await self._discord.channel_webhooks(channel_id)
            mine = next((w for w in existing if w.get("application_id") == str(app_id) and w.get("token")), None)
            data = mine or await self._discord.create_webhook(channel_id, self._config.webhook_name)
        except DiscordError as ex:
            if ex.status == 403:
                log.warning("missing Manage Webhooks in channel %s, posting as the bot instead", channel_id)
                return None
            raise
        webhook = Webhook(id=int(data["id"]), token=data["token"])
        self._webhooks[channel_id] = webhook
        return webhook

    async def _target(self, request: PostRequest) -> Target:
        channel_id = self._config.post_channel_id or await self._channel_by_name(request.guild_id)
        if channel_id is not None:
            return Target(channel_id=channel_id, thread_id=None)
        if request.channel_type in THREAD_TYPES and request.parent_channel_id is not None:
            return Target(channel_id=request.parent_channel_id, thread_id=request.channel_id)
        return Target(channel_id=request.channel_id, thread_id=None)

    async def _channel_by_name(self, guild_id: int) -> int | None:
        if self._named_channel is None:
            channels = await self._discord.guild_channels(guild_id)
            self._named_channel = find_channel(channels, self._config.post_channel_name)
            if self._named_channel is None:
                log.warning("no channel named %r; posting where the command is used", self._config.post_channel_name)
        return self._named_channel


def find_channel(channels: list[dict[str, Any]], name: str) -> int | None:
    postable = [c for c in channels if c.get("type") in POSTABLE_TYPES]
    wanted = name.lower()
    for match in (lambda n: n == wanted, lambda n: wanted in n):
        found = next((c for c in postable if match(c.get("name", "").lower())), None)
        if found is not None:
            return int(found["id"])
    return None

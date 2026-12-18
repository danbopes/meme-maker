import asyncio
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .discord_api import LOADING, NO_MENTIONS, DiscordApi, Upload
from .errors import UserFacingError
from .media import fit_to_limit
from .urlguard import resolves_to_public
from .ytdlp import YtDlp

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PostRequest:
    app_id: int
    token: str
    user_id: int
    url: str
    caption: str | None
    size_limit: int


def post_content(request: PostRequest) -> str:
    return "\n".join(filter(None, [request.caption, f"-# [source](<{request.url}>)"]))


class PostService:
    """Runs /post jobs. The command's deferred reply is public, so Discord shows "<user> used /post" above
    it; the job fills that reply in with the video. Nothing here needs a bot permission, only the
    interaction token."""

    def __init__(self, config: Config, discord: DiscordApi, ytdlp: YtDlp) -> None:
        self._config = config
        self._discord = discord
        self._ytdlp = ytdlp
        self._slots = asyncio.Semaphore(config.max_concurrent_jobs)
        self._pending = 0
        self._tasks: set[asyncio.Task[None]] = set()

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
                await asyncio.wait_for(self._post(request, job_dir), self._config.job_timeout_s)
            log.info("posted %s for user %s", request.url, request.user_id)
        except UserFacingError as ex:
            await self._fail(request, f"❌ {ex}")
        except TimeoutError:
            log.warning("job for %s timed out", request.url)
            await self._fail(request, "❌ That took too long, so I gave up.")
        except Exception:
            log.exception("job for %s failed", request.url)
            await self._fail(request, "❌ Something went wrong posting that.")
        finally:
            self._pending -= 1
            shutil.rmtree(job_dir, ignore_errors=True)

    async def _post(self, request: PostRequest, job_dir: Path) -> None:
        if not await resolves_to_public(request.url):
            raise UserFacingError("That link doesn't point at a public website.")

        await self._ytdlp.ensure_fresh()
        timeout = self._config.job_timeout_s
        video = await self._ytdlp.download(request.url, job_dir, request.size_limit, timeout=timeout)
        log.info("downloaded %s: %.1f MB, limit %.1f MB", request.url, video.stat().st_size / 2**20,
                 request.size_limit / 2**20)
        video = await fit_to_limit(video, request.size_limit, self._config.ffmpeg_threads, timeout=timeout)

        upload = Upload(path=video, filename="video.mp4")
        message = await self._discord.edit_original_response(
            request.app_id, request.token,
            {"content": post_content(request), "allowed_mentions": NO_MENTIONS,
             "attachments": [{"id": 0, "filename": upload.filename}]},
            upload,
        ) or {}
        # Discord has answered this edit with a 2xx while the reply stayed on "thinking…"; what it sent
        # back is the only record of whether the edit took.
        flags = int(message.get("flags") or 0)
        attachments = message.get("attachments") or []
        log.log(logging.WARNING if flags & LOADING or not attachments else logging.INFO,
                "edited message %s in channel %s: flags=%s attachments=%s edited_timestamp=%s",
                message.get("id"), message.get("channel_id"), flags,
                [(a.get("filename"), a.get("size")) for a in attachments], message.get("edited_timestamp"))

    async def _fail(self, request: PostRequest, message: str) -> None:
        # The public "thinking…" reply goes away and only the person who ran the command sees why.
        try:
            await self._discord.delete_original_response(request.app_id, request.token)
            await self._discord.create_followup(request.app_id, request.token, message, ephemeral=True)
        except Exception:
            log.exception("couldn't report the failure to the user")

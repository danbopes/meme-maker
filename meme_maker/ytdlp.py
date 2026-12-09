import asyncio
import logging
import os
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path

from .config import Config
from .errors import UserFacingError
from .proc import ProcResult, run

log = logging.getLogger(__name__)

# A failed update is retried sooner, so one GitHub/PyPI hiccup doesn't pin an old build for a day.
FAILURE_RETRY_S = 3600

# h264/aac first because they play everywhere, including Discord on iOS; then the largest file that
# still fits; then resolution, capped at 1080p. yt-dlp applies the size cap to the video and audio
# streams separately, so the video gets most of the limit and the remainder is left for audio.
FORMAT_SORT = "vcodec:h264,acodec:aac,size:{video_limit},res:1080,ext:mp4:m4a"
VIDEO_SHARE = 0.9


class YtDlp:
    """The image ships a baseline yt-dlp in site-packages. Fresh builds from the configured channel are
    pip-installed into a target directory on the emptyDir, which PYTHONPATH puts in front of the baseline,
    so updates apply to the next run without a restart."""

    def __init__(self, config: Config, runner: Callable[..., "asyncio.Future[ProcResult]"] = run,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._config = config
        self._run = runner
        self._clock = clock
        self._lock = asyncio.Lock()
        self._next_update_at: float | None = None
        self._installs = Path(config.work_dir) / "yt-dlp"
        self._generation = 0
        self.target: Path | None = None

    @property
    def is_stale(self) -> bool:
        return self._next_update_at is None or self._clock() >= self._next_update_at

    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [self.target and str(self.target), env.get("PYTHONPATH")]))
        return env

    async def ensure_fresh(self) -> None:
        if not self.is_stale:
            return
        async with self._lock:
            if self.is_stale:
                await self._update()

    async def _update(self) -> None:
        # Each update goes into a new directory and is swapped in once complete, so a download that is
        # already running keeps a consistent install. The generation before the current one is removed.
        self._generation += 1
        fresh = self._installs / str(self._generation)
        pre = ["--pre"] if self._config.ytdlp_channel == "nightly" else []
        result = await self._run(
            [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-cache-dir",
             *pre, "--target", str(fresh), "yt-dlp[default]"],
            timeout=300,
        )
        if result.ok:
            previous, self.target = self.target, fresh
            self._next_update_at = self._clock() + self._config.ytdlp_update_interval_s
            if previous is not None:
                for old in self._installs.iterdir():
                    if old not in (previous, fresh):
                        shutil.rmtree(old, ignore_errors=True)
            log.info("yt-dlp updated to %s", await self.version())
        else:
            shutil.rmtree(fresh, ignore_errors=True)
            self._next_update_at = self._clock() + FAILURE_RETRY_S
            log.warning("yt-dlp update failed (exit %s), keeping current build: %s", result.returncode, result.stderr.strip()[-2000:])

    async def version(self) -> str:
        result = await self._run([sys.executable, "-m", "yt_dlp", "--version"], timeout=60, env=self.env())
        return result.stdout.strip() or "unknown"

    def download_args(self, url: str, job_dir: Path, size_limit: int) -> list[str]:
        args = [
            sys.executable, "-m", "yt_dlp",
            "--ignore-config", "--no-playlist", "--no-warnings", "--no-progress", "--no-mtime",
            "--socket-timeout", "30",
            "-S", FORMAT_SORT.format(video_limit=int(size_limit * VIDEO_SHARE)),
            "--merge-output-format", "mp4",
            "--match-filter", f"!is_live & duration <=? {self._config.max_duration_s}",
            "--max-filesize", "2G",
            "--paths", f"temp:{job_dir}",
            "-o", str(job_dir / "video.%(ext)s"),
            "--print", "after_move:filepath",
        ]
        if self._config.ytdlp_cookies_file and Path(self._config.ytdlp_cookies_file).is_file():
            args += ["--cookies", self._config.ytdlp_cookies_file]
        return [*args, "--", url]

    async def download(self, url: str, job_dir: Path, size_limit: int, timeout: float) -> Path:
        result = await self._run(self.download_args(url, job_dir, size_limit), timeout=timeout, env=self.env())
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        if not result.ok:
            log.warning("yt-dlp failed for %s: %s", url, result.stderr.strip()[-2000:])
            raise UserFacingError(describe_failure(result.stderr))
        if not lines:
            raise UserFacingError(f"That video is a livestream or longer than {self._config.max_duration_s // 60} minutes.")
        path = Path(lines[-1])
        if not path.is_file():
            raise UserFacingError("yt-dlp finished but didn't produce a video file.")
        return path


def describe_failure(stderr: str) -> str:
    errors = [line for line in stderr.splitlines() if line.startswith("ERROR:")]
    if not errors:
        return "yt-dlp couldn't download that link."
    message = errors[-1].removeprefix("ERROR:").strip()
    if "Unsupported URL" in message:
        return "That site isn't supported, or the link doesn't point at a video."
    if "There's no video in this post" in message or "No video formats found" in message:
        return "There's no video at that link."
    return f"yt-dlp couldn't download that: {message[:300]}"

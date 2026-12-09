import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    bot_token: str
    public_key: str
    guild_id: int
    post_channel_id: int | None = None
    post_channel_name: str = "memes"
    command_name: str = "post"
    webhook_name: str = "Meme Maker"
    work_dir: str = "/work"
    ytdlp_channel: str = "nightly"
    ytdlp_update_interval_s: int = 24 * 3600
    ytdlp_cookies_file: str | None = None
    max_duration_s: int = 900
    default_attachment_limit: int = 10 * 1024 * 1024
    max_concurrent_jobs: int = 1
    max_queued_jobs: int = 10
    job_timeout_s: int = 12 * 60
    ffmpeg_threads: int = 2
    port: int = 8080

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Config":
        def get(name: str) -> str | None:
            value = env.get(name, "").strip()
            return value or None

        def required(name: str) -> str:
            value = get(name)
            if value is None:
                raise ValueError(f"{name} is required")
            return value

        def integer(name: str, fallback: int | None) -> int | None:
            value = get(name)
            if value is None:
                return fallback
            if not value.isdigit() or int(value) <= 0:
                raise ValueError(f"{name} must be a positive integer")
            return int(value)

        def pick[T](name: str, fallback: T, convert: Callable[[str], T] = str) -> T:
            value = get(name)
            return fallback if value is None else convert(value)

        return cls(
            bot_token=required("DISCORD_BOT_TOKEN"),
            public_key=required("DISCORD_PUBLIC_KEY"),
            guild_id=integer("DISCORD_GUILD_ID", None) or _missing("DISCORD_GUILD_ID"),
            post_channel_id=integer("DISCORD_POST_CHANNEL_ID", None),
            post_channel_name=pick("DISCORD_POST_CHANNEL_NAME", cls.post_channel_name),
            command_name=pick("DISCORD_COMMAND_NAME", cls.command_name),
            webhook_name=pick("DISCORD_WEBHOOK_NAME", cls.webhook_name),
            work_dir=pick("WORK_DIR", cls.work_dir),
            ytdlp_channel=pick("YTDLP_CHANNEL", cls.ytdlp_channel),
            ytdlp_update_interval_s=integer("YTDLP_UPDATE_INTERVAL_HOURS", 24) * 3600,
            ytdlp_cookies_file=get("YTDLP_COOKIES_FILE"),
            max_duration_s=integer("MAX_DURATION_SECONDS", cls.max_duration_s),
            default_attachment_limit=integer("DEFAULT_ATTACHMENT_LIMIT_MB", 10) * 1024 * 1024,
            max_concurrent_jobs=integer("MAX_CONCURRENT_JOBS", cls.max_concurrent_jobs),
            max_queued_jobs=integer("MAX_QUEUED_JOBS", cls.max_queued_jobs),
            job_timeout_s=integer("JOB_TIMEOUT_SECONDS", cls.job_timeout_s),
            ffmpeg_threads=integer("FFMPEG_THREADS", cls.ffmpeg_threads),
            port=integer("PORT", cls.port),
        )


def _missing(name: str) -> int:
    raise ValueError(f"{name} is required")

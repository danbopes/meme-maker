import json
import logging
from dataclasses import dataclass
from pathlib import Path

from .errors import UserFacingError
from .proc import run

log = logging.getLogger(__name__)

# Container overhead and x264's rate control both overshoot a little; aim under the limit.
SIZE_HEADROOM = 0.92
MIN_VIDEO_KBPS = 200


@dataclass(frozen=True, slots=True)
class EncodePlan:
    video_kbps: int
    audio_kbps: int
    short_side: int


def plan_encode(duration_s: float, size_limit: int, factor: float = 1.0) -> EncodePlan | None:
    """Pick bitrates that fit the limit and a resolution that suits the bitrate; None when the result
    would be unwatchable."""
    total_kbps = size_limit * 8 * SIZE_HEADROOM * factor / max(duration_s, 1.0) / 1000
    audio_kbps = 128 if total_kbps >= 1500 else 96 if total_kbps >= 600 else 64
    video_kbps = int(total_kbps - audio_kbps)
    if video_kbps < MIN_VIDEO_KBPS:
        return None
    short_side = 1080 if video_kbps >= 3500 else 720 if video_kbps >= 1500 else 480 if video_kbps >= 600 else 360
    return EncodePlan(video_kbps=video_kbps, audio_kbps=audio_kbps, short_side=short_side)


def scale_filter(short_side: int) -> str:
    # Caps the shorter side so portrait videos are treated like landscape ones, and never upscales.
    s = short_side
    return f"scale='if(gte(iw,ih),-2,min(iw,{s}))':'if(gte(iw,ih),min(ih,{s}),-2)',format=yuv420p"


async def probe_video(path: Path) -> float:
    """Duration in seconds. Refuses anything that isn't a real video, so whatever yt-dlp fetched is never
    uploaded unless it decodes as one."""
    result = await run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
        timeout=60,
    )
    try:
        info = json.loads(result.stdout)
        has_video = any(s.get("codec_type") == "video" for s in info.get("streams", []))
        duration = float(info["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        has_video, duration = False, 0.0
    if not result.ok or not has_video or duration <= 0:
        raise UserFacingError("That link didn't give me a playable video.")
    return duration


async def fit_to_limit(path: Path, size_limit: int, threads: int, timeout: float) -> Path:
    duration = await probe_video(path)
    if path.stat().st_size <= size_limit:
        return path

    limit_mb = size_limit // (1024 * 1024)
    for attempt, factor in enumerate((1.0, 0.85), start=1):
        plan = plan_encode(duration, size_limit, factor)
        if plan is None:
            raise UserFacingError(f"That video is too long to fit in Discord's {limit_mb} MB upload limit.")
        output = path.with_name(f"fit-{attempt}.mp4")
        await _two_pass(path, output, plan, threads, timeout)
        size = output.stat().st_size
        log.info("re-encoded %s: %.1f MB -> %.1f MB (%s)", path.name, path.stat().st_size / 1e6, size / 1e6, plan)
        if size <= size_limit:
            return output
    raise UserFacingError(f"Couldn't shrink that video under Discord's {limit_mb} MB upload limit.")


async def _two_pass(source: Path, output: Path, plan: EncodePlan, threads: int, timeout: float) -> None:
    passlog = str(output.with_suffix(""))
    common = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", scale_filter(plan.short_side),
        "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{plan.video_kbps}k",
        "-threads", str(threads), "-passlogfile:v", passlog,
    ]
    first = await run([*common, "-pass:v", "1", "-an", "-f", "null", "/dev/null"], timeout=timeout)
    if not first.ok:
        log.error("ffmpeg pass 1 failed: %s", first.stderr[-2000:])
        raise UserFacingError("Re-encoding the video failed.")
    second = await run(
        [*common, "-pass:v", "2", "-c:a", "aac", "-b:a", f"{plan.audio_kbps}k", "-movflags", "+faststart", str(output)],
        timeout=timeout,
    )
    if not second.ok:
        log.error("ffmpeg pass 2 failed: %s", second.stderr[-2000:])
        raise UserFacingError("Re-encoding the video failed.")

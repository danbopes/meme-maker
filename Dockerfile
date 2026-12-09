# syntax=docker/dockerfile:1.7

# yt-dlp's own static ffmpeg builds: no runtime library dependencies, and patched for yt-dlp's use.
FROM debian:trixie-slim AS ffmpeg
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils \
 && curl -fsSL https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz \
  | tar -xJ --strip-components=2 -C /usr/local/bin --wildcards '*/bin/ffmpeg' '*/bin/ffprobe'

# yt-dlp needs a JavaScript runtime for YouTube. It is only started for YouTube links.
FROM denoland/deno:bin-2.6.0 AS deno

FROM python:3.13-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app
COPY --from=ffmpeg /usr/local/bin/ffmpeg /usr/local/bin/ffprobe /usr/local/bin/
COPY --from=deno /deno /usr/local/bin/deno

# The yt-dlp installed here is only a fallback; the bot installs the current nightly into its
# work directory at startup and refreshes it every 24 hours.
RUN --mount=from=ghcr.io/astral-sh/uv:0.9,source=/uv,target=/bin/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv export --frozen --no-dev --no-emit-project --no-header -o /tmp/requirements.txt \
 && uv pip install --system --no-cache -r /tmp/requirements.txt \
 && uv pip install --system --no-cache --prerelease=allow "yt-dlp[default]" \
 && rm /tmp/requirements.txt

COPY meme_maker ./meme_maker

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin bot
USER 10001
ENV WORK_DIR=/work HOME=/work
EXPOSE 8080
CMD ["python", "-m", "meme_maker"]

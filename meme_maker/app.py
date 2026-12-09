import asyncio
import contextlib
import json
import logging
import os
from typing import Any

import aiohttp
from aiohttp import web

from .config import Config
from .discord_api import DiscordApi
from .interactions import (APPLICATION_COMMAND, DEFERRED_CHANNEL_MESSAGE, PING, PONG, SignatureVerifier,
                           command_definition, ephemeral, parse_post)
from .posting import PostService
from .ytdlp import YtDlp

log = logging.getLogger("meme_maker")

CONFIG = web.AppKey("config", Config)
VERIFIER = web.AppKey("verifier", SignatureVerifier)
POSTS = web.AppKey("posts", PostService)


async def interactions(request: web.Request) -> web.Response:
    body = await request.read()
    verifier = request.app[VERIFIER]
    if not verifier.verify(request.headers.get("X-Signature-Ed25519"), request.headers.get("X-Signature-Timestamp"), body):
        return web.Response(status=401, text="invalid request signature")

    interaction: dict[str, Any] = json.loads(body)
    if interaction.get("type") == PING:
        return web.json_response({"type": PONG})

    config = request.app[CONFIG]
    if interaction.get("type") != APPLICATION_COMMAND or interaction["data"].get("name") != config.command_name:
        return web.json_response(ephemeral("I don't know that command."))

    parsed = parse_post(interaction, config.max_upload_bytes)
    if isinstance(parsed, str):
        return web.json_response(ephemeral(parsed))
    if not request.app[POSTS].try_submit(parsed):
        return web.json_response(ephemeral("I'm busy with a pile of videos right now, try again in a minute."))

    log.info("queued %s from user %s in guild %s (attachment_size_limit=%s, using %s)", parsed.url, parsed.user_id,
             interaction.get("guild_id"), interaction.get("attachment_size_limit"), parsed.size_limit)
    # Public on purpose: Discord labels the reply with "<user> used /post", which is the attribution.
    return web.json_response({"type": DEFERRED_CHANNEL_MESSAGE})


async def healthz(_: web.Request) -> web.Response:
    return web.Response(text="ok")


async def _register_commands(discord: DiscordApi, config: Config) -> None:
    delay = 5
    while True:
        try:
            app_id = await discord.application_id()
            await discord.register_global_commands(app_id, [command_definition(config.command_name)])
            log.info("registered /%s", config.command_name)
            return
        except Exception:
            log.exception("command registration failed, retrying in %ss", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)


def create_app(config: Config) -> web.Application:
    app = web.Application(client_max_size=1024 * 1024)
    app[CONFIG] = config
    app[VERIFIER] = SignatureVerifier(config.public_key)
    app.router.add_post("/interactions", interactions)
    app.router.add_get("/healthz", healthz)

    async def lifecycle(app: web.Application):
        timeout = aiohttp.ClientTimeout(total=config.job_timeout_s, sock_connect=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            discord = DiscordApi(session, config.bot_token)
            ytdlp = YtDlp(config)
            app[POSTS] = PostService(config, discord, ytdlp)
            background = [
                asyncio.create_task(_register_commands(discord, config)),
                asyncio.create_task(ytdlp.ensure_fresh()),
            ]
            yield
            for task in background:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    app.cleanup_ctx.append(lifecycle)
    return app


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    config = Config.from_env()
    web.run_app(create_app(config), port=config.port, print=None)


if __name__ == "__main__":
    main()

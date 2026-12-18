import asyncio
from pathlib import Path

import pytest

from meme_maker import posting
from meme_maker.config import Config
from meme_maker.errors import UserFacingError
from meme_maker.posting import PostRequest, PostService, post_content


class FakeDiscord:
    def __init__(self, edited: dict | None = None) -> None:
        self.calls: list[tuple] = []
        self.edited = edited if edited is not None else {"id": "9", "flags": 0, "attachments": [{"filename": "video.mp4"}]}

    async def edit_original_response(self, app_id, token, payload, upload=None):
        self.calls.append(("edit", payload["content"], upload.path.name if upload else None))
        return self.edited

    async def delete_original_response(self, app_id, token):
        self.calls.append(("delete",))

    async def create_followup(self, app_id, token, content, ephemeral):
        self.calls.append(("followup", content, ephemeral))


class FakeYtDlp:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def ensure_fresh(self):
        pass

    async def download(self, url, job_dir: Path, size_limit, timeout):
        if self.error:
            raise self.error
        video = job_dir / "video.mp4"
        video.write_bytes(b"x")
        return video


REQUEST = PostRequest(app_id=1, token="tok", user_id=5, url="https://www.facebook.com/share/r/1Z4LttVnSj/",
                      caption="frog", size_limit=50 * 1024 * 1024)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def public(url):
        return True

    async def fit(path, limit, threads, timeout):
        return path

    monkeypatch.setattr(posting, "resolves_to_public", public)
    monkeypatch.setattr(posting, "fit_to_limit", fit)


async def run_job(tmp_path, ytdlp, discord=None):
    discord = discord or FakeDiscord()
    service = PostService(Config(bot_token="t", public_key="k", work_dir=str(tmp_path)), discord, ytdlp)
    assert service.try_submit(REQUEST)
    await asyncio.gather(*service._tasks)
    return discord


async def test_video_fills_in_the_public_reply(tmp_path):
    discord = await run_job(tmp_path, FakeYtDlp())
    assert discord.calls == [("edit", post_content(REQUEST), "video.mp4")]
    assert not any((tmp_path / "jobs").iterdir())


async def test_failure_removes_the_public_reply_and_tells_only_the_poster(tmp_path):
    discord = await run_job(tmp_path, FakeYtDlp(UserFacingError("There's no video at that link.")))
    assert discord.calls == [("delete",), ("followup", "❌ There's no video at that link.", True)]


async def test_unexpected_errors_get_a_generic_message(tmp_path):
    discord = await run_job(tmp_path, FakeYtDlp(RuntimeError("boom")))
    assert discord.calls[-1] == ("followup", "❌ Something went wrong posting that.", True)


def test_content_has_caption_and_unembedded_source():
    assert post_content(REQUEST) == "frog\n-# [source](<https://www.facebook.com/share/r/1Z4LttVnSj/>)"


@pytest.mark.parametrize("edited", [
    {"id": "9", "flags": 128, "attachments": [{"filename": "video.mp4"}]},
    {"id": "9", "flags": 0, "attachments": []},
])
async def test_an_edit_that_left_the_reply_loading_or_empty_is_a_warning(tmp_path, caplog, edited):
    await run_job(tmp_path, FakeYtDlp(), FakeDiscord(edited))
    assert [r.levelname for r in caplog.records if r.getMessage().startswith("edited message 9")] == ["WARNING"]

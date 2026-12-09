from pathlib import Path

from meme_maker.config import Config
from meme_maker.proc import ProcResult
from meme_maker.ytdlp import FAILURE_RETRY_S, YtDlp, describe_failure


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.pip_ok = True

    async def __call__(self, args, timeout, env=None):
        self.calls.append(args)
        if "pip" in args:
            target = Path(args[args.index("--target") + 1])
            target.mkdir(parents=True)
            return ProcResult(0 if self.pip_ok else 1, "", "" if self.pip_ok else "network down")
        return ProcResult(0, "2026.12.08.232658\n", "")

    @property
    def pip_calls(self):
        return [c for c in self.calls if "pip" in c]


def make(tmp_path):
    config = Config(bot_token="t", public_key="00" * 32, guild_id=1, work_dir=str(tmp_path))
    runner, clock = FakeRunner(), FakeClock()
    return YtDlp(config, runner=runner, clock=clock), runner, clock


async def test_updates_on_first_use_then_only_after_a_day(tmp_path):
    ytdlp, runner, clock = make(tmp_path)

    await ytdlp.ensure_fresh()
    await ytdlp.ensure_fresh()
    clock.now += 23 * 3600
    await ytdlp.ensure_fresh()
    assert len(runner.pip_calls) == 1

    clock.now += 3600
    await ytdlp.ensure_fresh()
    assert len(runner.pip_calls) == 2
    assert "--pre" in runner.pip_calls[0]


async def test_failed_update_keeps_current_build_and_retries_within_the_hour(tmp_path):
    ytdlp, runner, clock = make(tmp_path)
    await ytdlp.ensure_fresh()
    working = ytdlp.target

    runner.pip_ok = False
    clock.now += 24 * 3600
    await ytdlp.ensure_fresh()
    assert ytdlp.target == working

    clock.now += FAILURE_RETRY_S
    runner.pip_ok = True
    await ytdlp.ensure_fresh()
    assert ytdlp.target != working
    assert len(runner.pip_calls) == 3


async def test_old_installs_are_cleaned_up_but_the_previous_one_is_kept(tmp_path):
    ytdlp, _, clock = make(tmp_path)
    for _ in range(3):
        await ytdlp.ensure_fresh()
        clock.now += 24 * 3600
    assert sorted(p.name for p in (tmp_path / "yt-dlp").iterdir()) == ["2", "3"]


def test_new_install_comes_before_the_bundled_one_on_pythonpath(tmp_path):
    ytdlp, _, _ = make(tmp_path)
    ytdlp.target = tmp_path / "yt-dlp" / "1"
    assert ytdlp.env()["PYTHONPATH"].split(":")[0] == str(ytdlp.target)


def test_download_args_put_the_url_after_a_separator(tmp_path):
    ytdlp, _, _ = make(tmp_path)
    args = ytdlp.download_args("https://x.com/a/status/1", tmp_path, 50 * 1024 * 1024)
    assert args[-2:] == ["--", "https://x.com/a/status/1"]
    assert "--ignore-config" in args


def test_failure_messages_are_readable():
    assert "isn't supported" in describe_failure("ERROR: Unsupported URL: https://example.com")
    assert describe_failure("") == "yt-dlp couldn't download that link."

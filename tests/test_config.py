import pytest

from meme_maker.config import Config

BASE = {"DISCORD_BOT_TOKEN": "t", "DISCORD_PUBLIC_KEY": "k"}


def test_defaults():
    config = Config.from_env(BASE)
    assert config.command_name == "post"
    assert config.max_upload_bytes == 10 * 1024 * 1024
    assert config.ytdlp_update_interval_s == 24 * 3600


def test_overrides():
    config = Config.from_env({**BASE, "MAX_UPLOAD_MB": "50", "YTDLP_CHANNEL": "stable"})
    assert config.max_upload_bytes == 50 * 1024 * 1024
    assert config.ytdlp_channel == "stable"


@pytest.mark.parametrize("missing", list(BASE))
def test_required_values(missing):
    with pytest.raises(ValueError, match=missing):
        Config.from_env({k: v for k, v in BASE.items() if k != missing})


def test_rejects_bad_numbers():
    with pytest.raises(ValueError):
        Config.from_env({**BASE, "MAX_CONCURRENT_JOBS": "-1"})

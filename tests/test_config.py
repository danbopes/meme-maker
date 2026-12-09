import pytest

from meme_maker.config import Config

BASE = {"DISCORD_BOT_TOKEN": "t", "DISCORD_PUBLIC_KEY": "k", "DISCORD_GUILD_ID": "111111111111111111"}


def test_defaults():
    config = Config.from_env(BASE)
    assert config.post_channel_name == "memes"
    assert config.ytdlp_update_interval_s == 24 * 3600
    assert config.post_channel_id is None


def test_overrides():
    config = Config.from_env({**BASE, "DEFAULT_ATTACHMENT_LIMIT_MB": "50", "DISCORD_POST_CHANNEL_ID": "42"})
    assert config.default_attachment_limit == 50 * 1024 * 1024
    assert config.post_channel_id == 42


@pytest.mark.parametrize("missing", list(BASE))
def test_required_values(missing):
    with pytest.raises(ValueError, match=missing):
        Config.from_env({k: v for k, v in BASE.items() if k != missing})


def test_rejects_bad_numbers():
    with pytest.raises(ValueError):
        Config.from_env({**BASE, "MAX_CONCURRENT_JOBS": "-1"})

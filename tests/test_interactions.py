from nacl.signing import SigningKey

from meme_maker.interactions import SignatureVerifier, parse_post
from meme_maker.posting import find_channel

KEY = SigningKey.generate()
VERIFIER = SignatureVerifier(KEY.verify_key.encode().hex())


def signed(body: bytes, timestamp: str = "1733770000"):
    return KEY.sign(timestamp.encode() + body).signature.hex(), timestamp


def test_valid_signature_is_accepted():
    sig, ts = signed(b'{"type":1}')
    assert VERIFIER.verify(sig, ts, b'{"type":1}')


def test_tampered_or_missing_signature_is_rejected():
    sig, ts = signed(b'{"type":1}')
    assert not VERIFIER.verify(sig, ts, b'{"type":2}')
    assert not VERIFIER.verify(None, ts, b'{"type":1}')
    assert not VERIFIER.verify("zz", ts, b'{"type":1}')


def interaction(url="https://www.facebook.com/share/r/1Z4LttVnSj/", **extra):
    return {
        "application_id": "11", "token": "tok", "guild_id": "22", "channel_id": "33",
        "channel": {"id": "33", "type": 11, "parent_id": "44"},
        "member": {"user": {"id": "55", "username": "frogfan"}, "nick": "Frog"},
        "data": {"name": "post", "options": [{"name": "url", "value": url}, {"name": "caption", "value": "  lol "}]},
        **extra,
    }


def test_uses_the_servers_upload_limit():
    request = parse_post(interaction(attachment_size_limit=52428800), default_limit=10)
    assert request.size_limit == 52428800
    assert request.caption == "lol"
    assert request.parent_channel_id == 44 and request.channel_type == 11


def test_falls_back_to_the_configured_limit():
    assert parse_post(interaction(), default_limit=123).size_limit == 123


def test_bad_link_and_dms_get_a_message():
    assert isinstance(parse_post(interaction(url="not a link"), 1), str)
    dm = interaction()
    del dm["guild_id"], dm["member"]
    assert isinstance(parse_post(dm, 1), str)


def test_post_channel_found_by_exact_name_before_partial():
    channels = [
        {"id": "1", "type": 2, "name": "memes"},
        {"id": "2", "type": 0, "name": "dank-memes"},
        {"id": "3", "type": 0, "name": "Memes"},
    ]
    assert find_channel(channels, "memes") == 3
    assert find_channel(channels[:2], "memes") == 2
    assert find_channel(channels[:1], "memes") is None

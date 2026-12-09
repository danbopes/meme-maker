from nacl.signing import SigningKey

from meme_maker.interactions import BASE_ATTACHMENT_LIMIT, SignatureVerifier, parse_post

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


MB = 1024 * 1024


def test_configured_cap_wins_over_discords_huge_limit():
    request = parse_post(interaction(attachment_size_limit=1024 * MB), max_upload=50 * MB)
    assert request.size_limit == 50 * MB
    assert request.caption == "lol"
    assert request.user_id == 55


def test_discords_limit_wins_when_it_is_lower():
    assert parse_post(interaction(attachment_size_limit=8 * MB), max_upload=50 * MB).size_limit == 8 * MB


def test_missing_limit_falls_back_to_discords_unboosted_limit():
    assert parse_post(interaction(), max_upload=50 * MB).size_limit == BASE_ATTACHMENT_LIMIT


def test_bad_link_and_dms_get_a_message():
    assert isinstance(parse_post(interaction(url="not a link"), MB), str)
    dm = interaction()
    del dm["guild_id"], dm["member"]
    assert isinstance(parse_post(dm, MB), str)

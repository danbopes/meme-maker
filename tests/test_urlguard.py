import pytest

from meme_maker.urlguard import is_public_ip, parse_url, resolves_to_public


@pytest.mark.parametrize("raw", ["https://www.facebook.com/share/r/1Z4LttVnSj/", "<https://youtu.be/x>", "  http://a.com/v "])
def test_accepts_web_links(raw):
    assert parse_url(raw) is not None


@pytest.mark.parametrize("raw", [None, "", "facebook.com/x", "file:///etc/passwd", "ftp://a.com/x", "https://a.com/x y", "https://"])
def test_rejects_non_web_links(raw):
    assert parse_url(raw) is None


@pytest.mark.parametrize("ip", ["10.43.0.1", "127.0.0.1", "169.254.169.254", "192.168.1.5", "172.20.0.1", "100.64.1.1", "::1", "fd00::1", "::ffff:10.0.0.1"])
def test_private_addresses_are_not_public(ip):
    assert not is_public_ip(ip)


@pytest.mark.parametrize("ip", ["157.240.3.35", "2a03:2880:f12f:83:face:b00c::25de"])
def test_internet_addresses_are_public(ip):
    assert is_public_ip(ip)


async def test_literal_internal_ip_url_is_refused():
    assert not await resolves_to_public("http://10.43.0.10/metrics")
    assert not await resolves_to_public("http://localhost:8080/")

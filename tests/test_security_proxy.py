from __future__ import annotations

import socket

import pytest

from backend.fetchers.web_clip import _is_cloudflare_challenge, _validate_public_url
from backend.image_proxy import validate_image_url


def _mock_dns(monkeypatch, ip_addr: str) -> None:
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip_addr, port or 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://user:pass@pbs.twimg.com/a.jpg",
        "http://localhost/x.png",
        "http://foo.local/x.png",
        "http://127.0.0.1/a.png",
        "http://10.0.0.1/a.png",
        "http://169.254.169.254/latest/meta-data",
        "https://untrusted.example/image.png",
    ],
)
def test_image_proxy_rejects_unsafe_or_unallowlisted_urls(monkeypatch, bad_url: str) -> None:
    _mock_dns(monkeypatch, "93.184.216.34")
    ok, _reason, _is_wx = validate_image_url(bad_url, extra_allowed_hosts=set())
    assert ok is False


@pytest.mark.parametrize("private_ip", ["127.0.0.1", "127.0.0.254", "10.0.0.5"])
def test_image_proxy_blocks_private_dns_resolution(monkeypatch, private_ip: str) -> None:
    _mock_dns(monkeypatch, private_ip)
    ok, _reason, _is_wx = validate_image_url(
        "https://pbs.twimg.com/media/demo.jpg",
        extra_allowed_hosts=set(),
    )
    assert ok is False


@pytest.mark.parametrize("resolved_ip", ["93.184.216.34", "198.18.0.10", "127.187.1.2"])
def test_image_proxy_allows_allowlisted_hosts_and_fake_ip(monkeypatch, resolved_ip: str) -> None:
    _mock_dns(monkeypatch, resolved_ip)

    ok_wx, _r, is_wx = validate_image_url(
        "https://mmbiz.qpic.cn/sz_mmbiz_jpg/sample/0",
        extra_allowed_hosts=set(),
    )
    assert ok_wx is True
    assert is_wx is True

    ok_x, _r, is_wx_x = validate_image_url(
        "https://pbs.twimg.com/media/sample.jpg",
        extra_allowed_hosts=set(),
    )
    assert ok_x is True
    assert is_wx_x is False

    ok_ext, _r, is_wx_ext = validate_image_url(
        "https://blog.example.com/assets/pic.png",
        extra_allowed_hosts={"blog.example.com"},
    )
    assert ok_ext is True
    assert is_wx_ext is False


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://user:pass@example.com/post",
        "http://localhost/post",
        "http://intranet.local/post",
        "http://127.0.0.1/post",
        "http://10.0.0.1/post",
        "http://169.254.169.254/latest/meta-data",
    ],
)
def test_web_clip_rejects_non_public_urls(monkeypatch, bad_url: str) -> None:
    _mock_dns(monkeypatch, "93.184.216.34")
    ok, _reason = _validate_public_url(bad_url)
    assert ok is False


def test_web_clip_dns_and_fake_ip_boundaries(monkeypatch) -> None:
    _mock_dns(monkeypatch, "127.0.0.1")
    assert _validate_public_url("https://example.com/post")[0] is False

    _mock_dns(monkeypatch, "127.0.0.254")
    assert _validate_public_url("https://example.com/post")[0] is False

    _mock_dns(monkeypatch, "10.0.0.5")
    assert _validate_public_url("https://example.com/post")[0] is False

    _mock_dns(monkeypatch, "93.184.216.34")
    assert _validate_public_url("https://example.com/post")[0] is True

    _mock_dns(monkeypatch, "198.18.0.10")
    assert _validate_public_url("https://example.com/post")[0] is True

    _mock_dns(monkeypatch, "127.187.1.2")
    assert _validate_public_url("https://example.com/post")[0] is True


def test_cloudflare_challenge_detection() -> None:
    assert _is_cloudflare_challenge(403, {"cf-mitigated": "challenge"}, "") is True
    assert (
        _is_cloudflare_challenge(403, {}, "<html><title>Just a moment...</title></html>")
        is True
    )
    assert _is_cloudflare_challenge(200, {}, "<html><body>Hello article</body></html>") is False

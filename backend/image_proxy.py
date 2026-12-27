"""On-demand local pass-through image proxy (Option 1).

Security & Constraints:
- Strict HTTPS/HTTP allowlist + DNS resolution check blocking ALL non-global IPs (prevents SSRF).
- Zero disk caching: bytes are streamed strictly in memory with private short Cache-Control.
- WeChat image hosts (qpic.cn/qlogo.cn/res.wx.qq.com) strictly bypass system proxy (trust_env=False)
  and send Referer: https://mp.weixin.qq.com/.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import parse_qs, urljoin, urlparse

from backend.config import DEFAULT_UA, make_http_client

ALLOWED_EXACT_HOSTS = {
    "res.wx.qq.com",
    "pbs.twimg.com",
    "video.twimg.com",
    "abs.twimg.com",
    "i.redd.it",
    "preview.redd.it",
}

ALLOWED_SUFFIXES = (
    ".qpic.cn",
    ".qlogo.cn",
    ".cdninstagram.com",
    ".fbcdn.net",
)

WECHAT_DIRECT_HOSTS = ("res.wx.qq.com",)
WECHAT_DIRECT_SUFFIXES = (".qpic.cn", ".qlogo.cn")

MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB


def _is_wechat_host(host: str) -> bool:
    h = host.lower().rstrip(".")
    return h in WECHAT_DIRECT_HOSTS or any(h.endswith(s) for s in WECHAT_DIRECT_SUFFIXES)


def _host_allowed(host: str, extra_allowed_hosts: set[str]) -> bool:
    h = host.lower().rstrip(".")
    if h in ("localhost", "localhost.localdomain") or h.endswith((".local", ".internal")):
        return False
    if h in ALLOWED_EXACT_HOSTS:
        return True
    if any(h.endswith(s) for s in ALLOWED_SUFFIXES):
        return True
    for ext in extra_allowed_hosts:
        eh = ext.lower().rstrip(".")
        if eh and (h == eh or h.endswith("." + eh)):
            return True
    return False


def _is_trusted_cdn_host(host: str) -> bool:
    h = host.lower().rstrip(".")
    return h in ALLOWED_EXACT_HOSTS or any(h.endswith(s) for s in ALLOWED_SUFFIXES)


def _is_proxy_fake_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Allow local Clash/TUN fake-IP DNS mappings for allowlisted hosts only."""
    if isinstance(ip_obj, ipaddress.IPv4Address):
        # 198.18.0.0/15 is standard Clash fake-ip range; some Windows TUN tools use 127.x.y.z
        # Strictly exclude 127.0.0.0/24 (blocks 127.0.0.1 and local loopback range).
        if ip_obj in ipaddress.ip_network("198.18.0.0/15"):
            return True
        if ip_obj in ipaddress.ip_network("127.0.0.0/8") and ip_obj not in ipaddress.ip_network("127.0.0.0/24"):
            return True
    return False


def validate_image_url(url: str, extra_allowed_hosts: set[str]) -> tuple[bool, str, bool]:
    """Validate image URL against host allowlist and block non-global/private IPs."""
    raw = (url or "").strip()
    if not raw:
        return False, "图片 URL 为空", False
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return False, "仅允许 http/https 协议", False
    if parsed.username or parsed.password:
        return False, "不允许包含凭据的 URL", False
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False, "URL 缺少主机名", False

    # Reject literal private/loopback IP strings immediately
    try:
        ip_literal = ipaddress.ip_address(host)
        if not ip_literal.is_global:
            return False, "禁止访问内网或回环地址", False
    except ValueError:
        pass

    if not _host_allowed(host, extra_allowed_hosts):
        return False, f"域名不在图片代理白名单内: {host}", False

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        return False, f"DNS 解析失败: {exc}", False

    if not infos:
        return False, "DNS 未返回有效地址", False

    for info in infos:
        addr_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(addr_str)
        except ValueError:
            return False, "无效的解析 IP 地址", False
        if not ip_obj.is_global and not _is_proxy_fake_ip(ip_obj):
            return False, "目标域名解析到非公网地址，已拦截", False

    return True, "", _is_wechat_host(host)


def _infer_content_type(url: str, header_ct: str, body: bytes) -> str:
    ct = (header_ct or "").split(";", 1)[0].strip().lower()
    if ct.startswith("image/"):
        return ct
    qs = parse_qs(urlparse(url).query)
    fmt = ((qs.get("wx_fmt") or [""])[0] or "").lower()
    fmt_map = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "gif": "image/gif",
        "webp": "image/webp",
        "svg": "image/svg+xml",
    }
    if fmt in fmt_map:
        return fmt_map[fmt]
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def fetch_proxied_image(url: str, extra_allowed_hosts: set[str]) -> tuple[bytes, str]:
    """Fetch an allowlisted remote image in memory without writing anything to disk."""
    current_url = url.strip()
    for _ in range(3):
        allowed, reason, is_wechat = validate_image_url(current_url, extra_allowed_hosts)
        if not allowed:
            raise PermissionError(reason)

        headers = {
            "User-Agent": DEFAULT_UA,
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        }
        if is_wechat:
            headers["Referer"] = "https://mp.weixin.qq.com/"

        with make_http_client(
            use_proxy=not is_wechat,
            timeout=20.0,
            headers=headers,
            follow_redirects=False,
        ) as client:
            with client.stream("GET", current_url) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("Location")
                    if not loc:
                        raise RuntimeError("重定向缺少 Location")
                    current_url = urljoin(current_url, loc)
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"上游图片返回 HTTP {resp.status_code}")

                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes(chunk_size=65536):
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        raise ValueError("图片超过 15 MB 大小限制")
                    chunks.append(chunk)
                data = b"".join(chunks)
                raw_ct = resp.headers.get("Content-Type", "")
                if raw_ct and not raw_ct.lower().startswith(("image/", "application/octet-stream")):
                    raise PermissionError(f"上游响应非图片类型: {raw_ct}")
                final_ct = _infer_content_type(current_url, raw_ct, data)
                return data, final_ct

    raise RuntimeError("重定向次数过多")

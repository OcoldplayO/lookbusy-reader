"""Universal single-URL web article clipper with SSRF guards and Cloudflare challenge detection."""

from __future__ import annotations

import html as html_lib
import ipaddress
import json
import re
import socket
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from backend.config import DEFAULT_UA, make_http_client
from backend.fetchers.base import (
    blocks_to_plain_text,
    extract_images_from_soup,
    soup_to_blocks,
)
from backend.fetchers.rss import _extract_full_article_from_html

MAX_HTML_BYTES = 5 * 1024 * 1024  # 5 MB

_BLOCKED_LOOPBACK_24 = ipaddress.ip_network("127.0.0.0/24")
_FAKE_IP_198 = ipaddress.ip_network("198.18.0.0/15")
_LOOPBACK_8 = ipaddress.ip_network("127.0.0.0/8")

_CF_BODY_MARKERS = (
    "just a moment...",
    "attention required! | cloudflare",
    "cf-browser-verification",
    "/cdn-cgi/challenge-platform",
    "enable javascript and cookies to continue",
)

_CONTENT_SELECTORS = (
    "article",
    "main",
    ".Post-body",
    ".topic-body .cooked",
    ".thread-content",
    ".post-content",
    ".entry-content",
    ".markdown-body",
    "#content",
)

CLOUDFLARE_MESSAGE = (
    "该站点启用了 Cloudflare 或防爬验证（无法自动抓取），"
    "请在浏览器打开该页面后复制正文粘贴到下方输入框归档。"
)


def _is_proxy_fake_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Allow local Clash/TUN fake-IP ranges while strictly blocking 127.0.0.0/24."""
    if isinstance(ip_obj, ipaddress.IPv4Address):
        if ip_obj in _FAKE_IP_198:
            return True
        if ip_obj in _LOOPBACK_8 and ip_obj not in _BLOCKED_LOOPBACK_24:
            return True
    return False


def _validate_public_url(url: str) -> tuple[bool, str]:
    raw = (url or "").strip()
    if not raw:
        return False, "链接为空"
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return False, "仅支持 http:// 或 https:// 链接"
    if parsed.username or parsed.password:
        return False, "链接不允许包含账号凭据"

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False, "链接缺少主机名"
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal", ".lan")):
        return False, "禁止抓取本地或内网地址"

    # Reject literal non-global IP addresses immediately
    try:
        ip_literal = ipaddress.ip_address(host)
        if not ip_literal.is_global:
            return False, "禁止抓取内网、保留或回环 IP 地址"
    except ValueError:
        if "." not in host:
            return False, "仅支持公网域名链接"

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        return False, f"域名解析失败: {exc}"

    if not infos:
        return False, "域名未解析到有效地址"

    for info in infos:
        addr_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(addr_str)
        except ValueError:
            return False, "域名解析返回了无效地址"
        if not ip_obj.is_global and not _is_proxy_fake_ip(ip_obj):
            return False, "目标域名解析到非公网地址，已拦截"

    return True, ""


def _is_cloudflare_challenge(status_code: int, headers: dict[str, str], text: str) -> bool:
    cf_mitigated = (headers.get("cf-mitigated") or "").lower()
    if cf_mitigated == "challenge":
        return True
    if status_code in (403, 429, 503):
        sample = (text or "")[:12000].lower()
        if any(marker in sample for marker in _CF_BODY_MARKERS):
            return True
    return False


def _parse_iso_to_local(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        pass
    m = re.search(r"(\d{4}-\d{2}-\d{2})", val)
    if m:
        return f"{m.group(1)} 00:00:00"
    return ""


def _extract_json_ld_meta(soup: BeautifulSoup) -> tuple[str, str]:
    author = ""
    published = ""
    for tag in soup.select('script[type="application/ld+json"]'):
        raw = (tag.string or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                candidates.extend(x for x in graph if isinstance(x, dict))
            if not author:
                auth = item.get("author")
                if isinstance(auth, dict) and auth.get("name"):
                    author = str(auth["name"]).strip()
                elif isinstance(auth, list) and auth and isinstance(auth[0], dict) and auth[0].get("name"):
                    author = str(auth[0]["name"]).strip()
                elif isinstance(auth, str):
                    author = auth.strip()
            if not published and item.get("datePublished"):
                published = _parse_iso_to_local(str(item["datePublished"]))
            if author and published:
                return author, published
    return author, published


def _extract_metadata(soup: BeautifulSoup, final_url: str) -> tuple[str, str, str]:
    title = ""
    for sel, attr in (
        ('meta[property="og:title"]', "content"),
        ('meta[name="twitter:title"]', "content"),
    ):
        el = soup.select_one(sel)
        if el and (el.get(attr) or "").strip():
            title = html_lib.unescape(str(el.get(attr)).strip())
            break
    if not title:
        for sel in ("article h1", "h1", "title"):
            el = soup.select_one(sel)
            if el and el.get_text(strip=True):
                title = html_lib.unescape(el.get_text(" ", strip=True))
                break
    title = re.sub(r"\s+", " ", title).strip()

    ld_author, ld_pub = _extract_json_ld_meta(soup)

    author = ""
    for sel, attr in (
        ('meta[name="author"]', "content"),
        ('meta[property="article:author"]', "content"),
    ):
        el = soup.select_one(sel)
        if el and (el.get(attr) or "").strip():
            author = html_lib.unescape(str(el.get(attr)).strip())
            break
    if not author:
        author = ld_author
    if not author:
        el = soup.select_one('meta[property="og:site_name"]')
        if el and (el.get("content") or "").strip():
            author = html_lib.unescape(str(el.get("content")).strip())
    if not author:
        author = (urlparse(final_url).hostname or "").removeprefix("www.")

    published_at = ""
    el = soup.select_one('meta[property="article:published_time"]')
    if el and (el.get("content") or "").strip():
        published_at = _parse_iso_to_local(str(el.get("content")))
    if not published_at:
        el = soup.select_one("time[datetime]")
        if el and (el.get("datetime") or "").strip():
            published_at = _parse_iso_to_local(str(el.get("datetime")))
    if not published_at:
        published_at = ld_pub

    return title, author, published_at


def _fetch_html(url: str) -> dict[str, Any]:
    last_err = ""
    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    for use_proxy in (True, False):
        try:
            with make_http_client(
                use_proxy=use_proxy,
                timeout=18.0,
                headers=headers,
                follow_redirects=True,
            ) as client:
                with client.stream("GET", url) as resp:
                    final_url = str(resp.url)
                    ok, reason = _validate_public_url(final_url)
                    if not ok:
                        return {"error": f"重定向地址被拦截：{reason}"}

                    resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes(chunk_size=65536):
                        total += len(chunk)
                        if total > MAX_HTML_BYTES:
                            return {"error": "页面体积超过 5 MB 限制，请手动复制正文归档。"}
                        chunks.append(chunk)
                    raw_bytes = b"".join(chunks)
                    encoding = resp.encoding or "utf-8"
                    try:
                        text = raw_bytes.decode(encoding, errors="replace")
                    except LookupError:
                        text = raw_bytes.decode("utf-8", errors="replace")

                    if _is_cloudflare_challenge(resp.status_code, resp_headers, text):
                        return {"error": CLOUDFLARE_MESSAGE, "blocked": True}

                    if resp.status_code >= 400:
                        last_err = f"目标站点返回 HTTP {resp.status_code}"
                        if resp.status_code in (403, 404, 429, 503):
                            continue
                        return {"error": last_err}

                    ct = (resp_headers.get("content-type") or "").lower()
                    if ct and not any(t in ct for t in ("text/html", "application/xhtml", "text/plain", "xml")):
                        return {"error": f"不支持的响应类型：{ct.split(';', 1)[0]}"}

                    return {"html": text, "final_url": final_url}
        except Exception as exc:
            last_err = str(exc)
            continue

    return {"error": f"抓取页面失败：{last_err or '网络异常'}"}


def fetch_single_web_article(url: str) -> dict[str, Any]:
    """Fetch and extract a single public web page/forum thread into structured blocks."""
    target = (url or "").strip()
    ok, reason = _validate_public_url(target)
    if not ok:
        return {"error": reason}

    fetched = _fetch_html(target)
    if fetched.get("error"):
        return fetched

    raw_html = fetched["html"]
    final_url = fetched["final_url"]
    soup = BeautifulSoup(raw_html, "lxml")

    title, author, published_at = _extract_metadata(soup, final_url)

    blocks: list[dict[str, str]] = []
    images: list[str] = []
    for sel in _CONTENT_SELECTORS:
        node = soup.select_one(sel)
        if node is None:
            continue
        cand_blocks = soup_to_blocks(node)
        cand_text = blocks_to_plain_text(cand_blocks)
        if len(cand_text) > len(blocks_to_plain_text(blocks)):
            blocks = cand_blocks
            images = extract_images_from_soup(node, final_url)
        if len(cand_text) >= 200:
            break

    if len(blocks_to_plain_text(blocks)) < 200:
        fallback_blocks, fallback_images = _extract_full_article_from_html(raw_html, final_url)
        if len(blocks_to_plain_text(fallback_blocks)) > len(blocks_to_plain_text(blocks)):
            blocks = fallback_blocks
        if fallback_images:
            images = list(dict.fromkeys(fallback_images + images))

    content_text = blocks_to_plain_text(blocks)
    if not content_text.strip() and not images:
        return {"error": "未能从该页面提取到有效正文，请手动复制正文粘贴归档。"}

    return {
        "url": final_url,
        "title": title,
        "author": author,
        "published_at": published_at,
        "blocks": blocks,
        "content_text": content_text,
        "images": images,
        "image_count": len(images),
    }

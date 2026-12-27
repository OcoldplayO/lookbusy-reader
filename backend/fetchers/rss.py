"""RSS / Atom fetcher with auto-discovery and optional trafilatura full-text extraction."""

from __future__ import annotations

import calendar
import html as html_lib
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

from backend.config import make_http_client
from backend.fetchers.base import (
    FetchedArticle,
    blocks_to_plain_text,
    build_article,
    extract_images_from_soup,
    plain_text_to_blocks,
    soup_to_blocks,
)


def _http_get_with_fallback(url: str, timeout: float = 18.0) -> tuple[bytes, str, str]:
    """Try proxy first (handles overseas sites), fall back to direct domestic connection."""
    last_exc: Exception | None = None
    for use_proxy in (True, False):
        try:
            with make_http_client(
                use_proxy=use_proxy,
                timeout=timeout,
                headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html, */*"},
            ) as client:
                r = client.get(url)
                if r.status_code < 400:
                    return r.content, r.text, str(r.url)
                last_exc = RuntimeError(f"HTTP {r.status_code}")
                if r.status_code in (403, 404):
                    continue
        except Exception as exc:
            last_exc = exc
            continue
    raise last_exc or RuntimeError(f"无法获取 {url}")


def _entry_published_local(entry: Any) -> str:
    for field in ("published_parsed", "updated_parsed"):
        st = getattr(entry, field, None)
        if st:
            try:
                ts = calendar.timegm(st)
                dt = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone()
                return dt.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
    return ""


def discover_rss_url(site_url: str) -> str:
    url = site_url.strip()
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    raw_bytes, raw_text, final_url = _http_get_with_fallback(url, timeout=15.0)
    parsed = feedparser.parse(raw_bytes)
    if parsed.entries and not parsed.bozo:
        return final_url
    if parsed.entries and (parsed.feed or {}).get("title"):
        return final_url

    soup = BeautifulSoup(raw_text, "lxml")
    for link in soup.select('link[rel="alternate"]'):
        ltype = (link.get("type") or "").lower()
        href = (link.get("href") or "").strip()
        if href and any(t in ltype for t in ("rss+xml", "atom+xml", "xml")):
            return urljoin(final_url, href)

    base = final_url.rstrip("/")
    for suffix in ("/rss.xml", "/index.xml", "/feed", "/atom.xml", "/feed.xml"):
        cand = base + suffix
        try:
            cb, _, cfinal = _http_get_with_fallback(cand, timeout=10.0)
            cp = feedparser.parse(cb)
            if cp.entries:
                return cfinal
        except Exception:
            continue
    return ""


def _extract_full_article_from_html(raw_html: str, page_url: str) -> tuple[list[dict[str, str]], list[str]]:
    soup = BeautifulSoup(raw_html, "lxml")
    images: list[str] = []
    blocks: list[dict[str, str]] = []

    main_node = (
        soup.select_one("article")
        or soup.select_one("main")
        or soup.select_one(".post-content")
        or soup.select_one(".entry-content")
        or soup.select_one("#content")
    )
    if main_node is not None:
        blocks = soup_to_blocks(main_node)
        images = extract_images_from_soup(main_node, page_url)

    joined = blocks_to_plain_text(blocks)
    if len(joined) < 200:
        try:
            import trafilatura

            extracted = trafilatura.extract(
                raw_html,
                url=page_url,
                include_comments=False,
                include_tables=True,
                favor_recall=True,
            )
            if extracted and len(extracted.strip()) > len(joined):
                blocks = plain_text_to_blocks(extracted)
        except Exception:
            pass
    return blocks, images


def fetch_rss_source(
    source: dict[str, Any],
    existing_urls: set[str],
    max_items: int = 15,
) -> list[FetchedArticle]:
    cfg = source.get("config") or {}
    rss_url = (cfg.get("rss_url") or source.get("url") or "").strip()
    if not rss_url:
        raise ValueError(f"订阅源 {source.get('name')} 缺少 RSS URL")

    fetch_fulltext = bool(cfg.get("fetch_fulltext", False))
    raw_bytes, _, _ = _http_get_with_fallback(rss_url, timeout=20.0)
    feed = feedparser.parse(raw_bytes)
    if not feed.entries and feed.bozo:
        raise RuntimeError(f"RSS 解析失败: {feed.bozo_exception}")

    items: list[FetchedArticle] = []
    for entry in (feed.entries or [])[:max_items]:
        link = (getattr(entry, "link", "") or "").strip()
        if not link:
            continue
        title = html_lib.unescape((getattr(entry, "title", "") or "").strip())
        author = html_lib.unescape((getattr(entry, "author", "") or source.get("name") or "").strip())
        published_at = _entry_published_local(entry)

        inline_html = ""
        contents = getattr(entry, "content", None)
        if contents and isinstance(contents, list) and contents[0].get("value"):
            inline_html = contents[0]["value"]
        elif getattr(entry, "summary", None):
            inline_html = entry.summary

        blocks: list[dict[str, str]] = []
        images: list[str] = []
        if inline_html:
            isoup = BeautifulSoup(inline_html, "lxml")
            root = isoup.body or isoup
            blocks = soup_to_blocks(root)
            images = extract_images_from_soup(root, link)

        inline_text = blocks_to_plain_text(blocks)
        if (fetch_fulltext or len(inline_text) < 400) and link not in existing_urls:
            try:
                _, page_html, final_url = _http_get_with_fallback(link, timeout=15.0)
                full_blocks, full_images = _extract_full_article_from_html(page_html, final_url)
                full_text = blocks_to_plain_text(full_blocks)
                if len(full_text) > len(inline_text):
                    blocks = full_blocks
                if full_images:
                    images = list(dict.fromkeys(full_images + images))
            except Exception:
                # Keep inline RSS content if full-page fetch fails
                pass

        ext_id = str(getattr(entry, "id", "") or link)
        items.append(
            build_article(
                url=link,
                title=title,
                author=author,
                external_id=ext_id,
                blocks=blocks,
                images=images,
                published_at=published_at,
            )
        )
    return items

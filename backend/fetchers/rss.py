"""RSS / Atom fetcher with auto-discovery and optional trafilatura full-text extraction."""

from __future__ import annotations

import calendar
import html as html_lib
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

from backend.config import make_http_client
from backend.fetchers.base import (
    FetchedArticle,
    blocks_to_plain_text,
    build_article,
    extract_images_from_soup,
    is_article_within_age,
    plain_text_to_blocks,
    soup_to_blocks,
)


def _header_get(headers: dict[str, str], name: str) -> str:
    target = name.lower()
    for k, v in headers.items():
        if k.lower() == target and v:
            return str(v).strip()
    return ""


def _http_get_detailed(
    url: str,
    *,
    timeout: float = 18.0,
    extra_headers: dict[str, str] | None = None,
    preferred_proxy: bool | None = None,
) -> dict[str, Any]:
    """Try preferred transport first (proxy by default), fall back to the alternate transport."""
    order = (False, True) if preferred_proxy is False else (True, False)
    headers = {
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html, */*",
    }
    if extra_headers:
        headers.update(extra_headers)

    last_exc: Exception | None = None
    for use_proxy in order:
        try:
            with make_http_client(
                use_proxy=use_proxy,
                timeout=timeout,
                headers=headers,
            ) as client:
                r = client.get(url)
                if r.status_code == 304:
                    return {
                        "status_code": 304,
                        "content": b"",
                        "text": "",
                        "url": str(r.url),
                        "headers": dict(r.headers),
                        "used_proxy": use_proxy,
                    }
                if r.status_code < 400:
                    return {
                        "status_code": r.status_code,
                        "content": r.content,
                        "text": r.text,
                        "url": str(r.url),
                        "headers": dict(r.headers),
                        "used_proxy": use_proxy,
                    }
                last_exc = RuntimeError(f"HTTP {r.status_code}")
                if r.status_code in (403, 404):
                    continue
        except Exception as exc:
            last_exc = exc
            continue
    raise last_exc or RuntimeError(f"无法获取 {url}")


def _http_get_with_fallback(url: str, timeout: float = 18.0) -> tuple[bytes, str, str]:
    """Try proxy first (handles overseas sites), fall back to direct domestic connection."""
    resp = _http_get_detailed(url, timeout=timeout)
    return resp["content"], resp["text"], resp["url"]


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


def _clean_title_text(raw: Any) -> str:
    if not raw:
        return ""
    text = html_lib.unescape(str(raw)).strip()
    return " ".join(text.split())[:120]


def discover_rss_with_meta(site_url: str) -> tuple[str, str, str]:
    """Discover RSS/Atom feed URL and best title for a website or direct feed URL.

    Returns (rss_url, title, final_url).
    When the site is reachable but no valid feed is found, rss_url is "".
    """
    url = site_url.strip()
    if not url:
        return "", "", ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    raw_bytes, raw_text, final_url = _http_get_with_fallback(url, timeout=15.0)
    parsed = feedparser.parse(raw_bytes)
    feed_title = _clean_title_text((parsed.feed or {}).get("title"))
    if parsed.entries and (not parsed.bozo or feed_title):
        return final_url, feed_title, final_url

    soup = BeautifulSoup(raw_text, "lxml")
    page_title = ""
    if soup.title is not None:
        page_title = _clean_title_text(soup.title.get_text(" ", strip=True))

    seen_candidates: set[str] = set()
    for link in soup.select('link[rel="alternate"]'):
        ltype = (link.get("type") or "").lower()
        href = (link.get("href") or "").strip()
        if not href or not any(t in ltype for t in ("rss+xml", "atom+xml", "xml")):
            continue
        cand = urljoin(final_url, href)
        if cand in seen_candidates:
            continue
        seen_candidates.add(cand)
        try:
            cb, _, cfinal = _http_get_with_fallback(cand, timeout=12.0)
            cp = feedparser.parse(cb)
            c_title = _clean_title_text((cp.feed or {}).get("title"))
            if cp.entries or (not cp.bozo and c_title):
                return cfinal, c_title or page_title, final_url
        except Exception:
            continue

    base = final_url.rstrip("/")
    for suffix in ("/rss.xml", "/index.xml", "/feed", "/atom.xml", "/feed.xml"):
        cand = base + suffix
        if cand in seen_candidates:
            continue
        seen_candidates.add(cand)
        try:
            cb, _, cfinal = _http_get_with_fallback(cand, timeout=10.0)
            cp = feedparser.parse(cb)
            if cp.entries:
                c_title = _clean_title_text((cp.feed or {}).get("title"))
                return cfinal, c_title or page_title, final_url
        except Exception:
            continue
    return "", page_title, final_url


def discover_rss_url(site_url: str) -> str:
    rss_url, _, _ = discover_rss_with_meta(site_url)
    return rss_url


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


def fetch_rss_source_with_meta(
    source: dict[str, Any],
    existing_urls: set[str],
    max_items: int = 15,
    *,
    max_age_days: int = 0,
    fulltext_mode: str = "smart",
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[list[FetchedArticle], dict[str, Any]]:
    cfg = source.get("config") or {}
    rss_url = (cfg.get("rss_url") or source.get("url") or "").strip()
    if not rss_url:
        raise ValueError(f"订阅源 {source.get('name')} 缺少 RSS URL")

    mode = (fulltext_mode or "smart").strip().lower()
    if mode not in ("rss_only", "smart", "always"):
        mode = "smart"

    fetch_fulltext = bool(cfg.get("fetch_fulltext", False))
    pref_proxy_raw = cfg.get("preferred_proxy")
    preferred_proxy: bool | None = pref_proxy_raw if isinstance(pref_proxy_raw, bool) else None

    cond_headers: dict[str, str] = {}
    if existing_urls and mode != "always":
        etag = str(cfg.get("etag") or "").strip()
        last_mod = str(cfg.get("last_modified") or "").strip()
        if etag:
            cond_headers["If-None-Match"] = etag
        if last_mod:
            cond_headers["If-Modified-Since"] = last_mod

    if progress_cb is not None:
        progress_cb("拉取 RSS 订阅…")

    resp = _http_get_detailed(
        rss_url,
        timeout=18.0,
        extra_headers=cond_headers or None,
        preferred_proxy=preferred_proxy,
    )
    resp_headers = resp.get("headers") or {}
    used_proxy = bool(resp.get("used_proxy", True))
    new_etag = _header_get(resp_headers, "etag")
    new_last_mod = _header_get(resp_headers, "last-modified")

    if resp.get("status_code") == 304:
        return [], {
            "not_modified": True,
            "etag": new_etag or str(cfg.get("etag") or "").strip(),
            "last_modified": new_last_mod or str(cfg.get("last_modified") or "").strip(),
            "preferred_proxy": used_proxy,
            "filtered_old": 0,
            "fulltext_fetched": 0,
        }

    raw_bytes = resp["content"]
    feed = feedparser.parse(raw_bytes)
    if not feed.entries and feed.bozo:
        raise RuntimeError(f"RSS 解析失败: {feed.bozo_exception}")

    limit = max(1, int(max_items or 15))
    filtered_old = 0
    ref_now = datetime.now()
    candidates: list[dict[str, Any]] = []

    for entry in feed.entries or []:
        link = (getattr(entry, "link", "") or "").strip()
        if not link:
            continue
        published_at = _entry_published_local(entry)
        if not is_article_within_age(published_at, max_age_days, now=ref_now):
            filtered_old += 1
            continue

        title = html_lib.unescape((getattr(entry, "title", "") or "").strip())
        author = html_lib.unescape((getattr(entry, "author", "") or source.get("name") or "").strip())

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
        if mode == "rss_only":
            needs_fulltext = False
        elif mode == "always":
            needs_fulltext = link not in existing_urls
        else:
            needs_fulltext = (fetch_fulltext or len(inline_text) < 400) and (link not in existing_urls)

        candidates.append(
            {
                "link": link,
                "title": title,
                "author": author,
                "published_at": published_at,
                "blocks": blocks,
                "images": images,
                "inline_text": inline_text,
                "ext_id": str(getattr(entry, "id", "") or link),
                "needs_fulltext": needs_fulltext,
            }
        )
        if len(candidates) >= limit:
            break

    to_backfill = [idx for idx, c in enumerate(candidates) if c["needs_fulltext"]]
    fulltext_fetched = 0
    if to_backfill and not (cancel_event and cancel_event.is_set()):
        total_bf = len(to_backfill)
        if progress_cb is not None:
            progress_cb(f"补全正文 0/{total_bf}…")

        def _fetch_one(idx: int) -> tuple[int, list[dict[str, str]], list[str]]:
            if cancel_event and cancel_event.is_set():
                return idx, [], []
            cand = candidates[idx]
            try:
                page = _http_get_detailed(
                    cand["link"],
                    timeout=12.0,
                    preferred_proxy=used_proxy,
                )
                full_blocks, full_images = _extract_full_article_from_html(page["text"], page["url"])
                return idx, full_blocks, full_images
            except Exception:
                return idx, [], []

        done_bf = 0
        with ThreadPoolExecutor(max_workers=min(3, total_bf)) as pool:
            futs = [pool.submit(_fetch_one, idx) for idx in to_backfill]
            for fut in as_completed(futs):
                idx, full_blocks, full_images = fut.result()
                done_bf += 1
                cand = candidates[idx]
                if full_blocks or full_images:
                    fulltext_fetched += 1
                if len(blocks_to_plain_text(full_blocks)) > len(cand["inline_text"]):
                    cand["blocks"] = full_blocks
                if full_images:
                    cand["images"] = list(dict.fromkeys(full_images + cand["images"]))
                if progress_cb is not None and not (cancel_event and cancel_event.is_set()):
                    progress_cb(f"补全正文 {done_bf}/{total_bf}…")

    items: list[FetchedArticle] = [
        build_article(
            url=c["link"],
            title=c["title"],
            author=c["author"],
            external_id=c["ext_id"],
            blocks=c["blocks"],
            images=c["images"],
            published_at=c["published_at"],
        )
        for c in candidates
    ]
    return items, {
        "not_modified": False,
        "etag": new_etag,
        "last_modified": new_last_mod,
        "preferred_proxy": used_proxy,
        "filtered_old": filtered_old,
        "fulltext_fetched": fulltext_fetched,
    }


def fetch_rss_source(
    source: dict[str, Any],
    existing_urls: set[str],
    max_items: int = 15,
    **kwargs: Any,
) -> list[FetchedArticle]:
    items, _ = fetch_rss_source_with_meta(
        source,
        existing_urls=existing_urls,
        max_items=max_items,
        **kwargs,
    )
    return items

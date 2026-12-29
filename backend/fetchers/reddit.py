"""Reddit native RSS fetcher (no login required, uses proxy)."""

from __future__ import annotations

import calendar
import html as html_lib
import re
from datetime import datetime, timezone
from typing import Any

import feedparser
from bs4 import BeautifulSoup

from backend.config import make_http_client
from backend.fetchers.base import (
    FetchedArticle,
    build_article,
    extract_images_from_soup,
    is_article_within_age,
    soup_to_blocks,
)


def normalize_reddit_rss(raw: str) -> str:
    val = raw.strip()
    if val.endswith(".rss"):
        return val
    m = re.search(r"reddit\.com/(r/[A-Za-z0-9_]+|user/[A-Za-z0-9_-]+|u/[A-Za-z0-9_-]+)", val)
    if m:
        path = m.group(1)
        if path.startswith("u/"):
            path = "user/" + path[2:]
        return f"https://www.reddit.com/{path}/.rss"
    clean = val.strip("/")
    if clean.startswith(("r/", "user/", "u/")):
        if clean.startswith("u/"):
            clean = "user/" + clean[2:]
        return f"https://www.reddit.com/{clean}/.rss"
    return f"https://www.reddit.com/r/{clean}/.rss"


def fetch_reddit_source(
    source: dict[str, Any],
    max_items: int = 15,
    *,
    max_age_days: int = 0,
) -> list[FetchedArticle]:
    cfg = source.get("config") or {}
    rss_url = normalize_reddit_rss(cfg.get("rss_url") or source.get("url") or source.get("handle") or "")
    headers = {"User-Agent": "LookBusyReader/1.0 (local personal reader)"}
    with make_http_client(use_proxy=True, timeout=20.0, headers=headers) as client:
        r = client.get(rss_url)
        if r.status_code >= 400:
            raise RuntimeError(f"Reddit RSS HTTP {r.status_code}")
        raw_bytes = r.content

    feed = feedparser.parse(raw_bytes)
    limit = max(1, int(max_items or 15))
    ref_now = datetime.now()
    items: list[FetchedArticle] = []
    for entry in feed.entries or []:
        link = (getattr(entry, "link", "") or "").strip()
        if not link:
            continue
        published_at = ""
        for field in ("published_parsed", "updated_parsed"):
            st = getattr(entry, field, None)
            if st:
                try:
                    dt = datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc).astimezone()
                    published_at = dt.strftime("%Y-%m-%d %H:%M:%S")
                    break
                except Exception:
                    pass
        if not is_article_within_age(published_at, max_age_days, now=ref_now):
            continue
        title = html_lib.unescape((getattr(entry, "title", "") or "").strip())
        author = html_lib.unescape((getattr(entry, "author", "") or source.get("name") or "").strip())
        html_body = ""
        contents = getattr(entry, "content", None)
        if contents and isinstance(contents, list) and contents[0].get("value"):
            html_body = contents[0]["value"]
        elif getattr(entry, "summary", None):
            html_body = entry.summary
        blocks = []
        images = []
        if html_body:
            soup = BeautifulSoup(html_body, "lxml")
            root = soup.body or soup
            blocks = soup_to_blocks(root)
            images = extract_images_from_soup(root, link)
        items.append(
            build_article(
                url=link,
                title=title,
                author=author,
                external_id=str(getattr(entry, "id", "") or link),
                blocks=blocks,
                images=images,
                published_at=published_at,
            )
        )
        if len(items) >= limit:
            break
    return items

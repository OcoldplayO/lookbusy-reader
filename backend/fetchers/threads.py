"""Threads (threads.com) public profile fetcher using <script data-sjs> parser (uses proxy)."""

from __future__ import annotations

import json
from typing import Any

from bs4 import BeautifulSoup

from backend.config import format_timestamp, make_http_client
from backend.fetchers.base import (
    FetchedArticle,
    build_article,
    derive_short_title,
    is_article_within_age,
)

THREADS_BASE = "https://www.threads.com"


def _find_thread_items(node: Any, acc: list[dict[str, Any]]) -> None:
    if isinstance(node, dict):
        items = node.get("thread_items")
        if isinstance(items, list):
            acc.extend(x for x in items if isinstance(x, dict))
        for val in node.values():
            _find_thread_items(val, acc)
    elif isinstance(node, list):
        for val in node:
            _find_thread_items(val, acc)


def _extract_images(post: dict[str, Any]) -> list[str]:
    urls: list[str] = []

    def pick_best(media: dict[str, Any]) -> str | None:
        cands = ((media.get("image_versions2") or {}).get("candidates")) or []
        if not cands:
            return None
        best = max(cands, key=lambda c: int(c.get("width") or 0) * int(c.get("height") or 0))
        return best.get("url")

    carousel = post.get("carousel_media")
    if isinstance(carousel, list) and carousel:
        for media in carousel:
            if isinstance(media, dict):
                u = pick_best(media)
                if u and u not in urls:
                    urls.append(u)
    else:
        u = pick_best(post)
        if u:
            urls.append(u)
    return urls


def fetch_threads_source(
    source: dict[str, Any],
    max_items: int = 15,
    *,
    max_age_days: int = 0,
) -> list[FetchedArticle]:
    cfg = source.get("config") or {}
    user = str(cfg.get("username") or source.get("handle") or source.get("name") or "").lstrip("@").strip()
    if not user:
        raise ValueError("Threads 用户名不能为空")
    url = f"{THREADS_BASE}/@{user}"
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
    }
    with make_http_client(use_proxy=True, timeout=25.0, headers=headers) as client:
        resp = client.get(url)
    if resp.status_code >= 400:
        raise RuntimeError(f"Threads HTTP {resp.status_code}")

    soup = BeautifulSoup(resp.text, "lxml")
    raw_items: list[dict[str, Any]] = []
    for tag in soup.select("script[data-sjs]"):
        content = tag.string or tag.get_text() or ""
        if "thread_items" not in content:
            continue
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            continue
        _find_thread_items(data, raw_items)
        if raw_items:
            break

    if not raw_items:
        raise RuntimeError(f"Threads @{user} 未解析到 thread_items（可能遇登录墙或无公开贴）")

    limit = max(1, int(max_items or 15))
    items: list[FetchedArticle] = []
    seen: set[str] = set()
    for entry in raw_items:
        post = entry.get("post") or {}
        author_name = str((post.get("user") or {}).get("username") or "")
        if author_name and author_name.lower() != user.lower():
            continue
        code = str(post.get("code") or "")
        if not code or code in seen:
            continue
        seen.add(code)
        published_at = format_timestamp(post.get("taken_at"))
        if not is_article_within_age(published_at, max_age_days):
            continue
        caption = ((post.get("caption") or {}).get("text")) or ""
        images = _extract_images(post)
        items.append(
            build_article(
                url=f"{THREADS_BASE}/t/{code}",
                title=derive_short_title(caption, 72) if caption else f"@{user} 图文动态",
                author=f"@{author_name or user}",
                external_id=code,
                content_text=caption,
                images=images,
                published_at=published_at,
            )
        )
        if len(items) >= limit:
            break
    return items

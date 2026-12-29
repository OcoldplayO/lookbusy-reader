"""Shared fetcher types, HTML/text block parsers, and idempotent SQLite upsert."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from backend.config import now_local_str

WECHAT_BOILERPLATE_EXACT = {
    "在小说阅读器读本章",
    "在小说阅读器中沉浸阅读",
    "微信扫一扫",
    "使用小程序",
    "预览时标签不可点",
    "轻点两下取消赞",
    "轻点两下取消在看",
    "继续滑动看下一个",
    "阅读原文",
    "视频小程序",
    "赞",
    "在看",
    "分享",
    "收藏",
    "听过",
    "已关注",
    "关注",
    "留言",
    "写留言",
    "收录于合集",
    "上一篇",
    "下一篇",
    "不喜欢",
    "确定",
    "取消",
    "发送",
    "我知道了",
}

WECHAT_BOILERPLATE_PREFIXES = (
    "轻点两下取消",
    "微信扫一扫",
    "预览时标签不可点",
    "当前内容可能存在",
    "在小说阅读器",
)

BLOCK_TAGS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "blockquote",
    "pre",
    "li",
    "ul",
    "ol",
    "div",
    "section",
    "article",
    "main",
    "table",
    "figure",
}


@dataclass
class FetchedArticle:
    url: str
    title: str
    author: str = ""
    external_id: str = ""
    summary: str = ""
    content_text: str = ""
    content_blocks: list[dict[str, str]] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    image_count: int = 0
    word_count: int = 0
    published_at: str = ""


def canonical_article_id(url: str) -> str:
    return "art_" + hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:16]


def is_article_within_age(
    published_at: str,
    max_age_days: int,
    now: datetime | None = None,
) -> bool:
    """Return True if published_at is within the last max_age_days days.

    Fail-open (returns True) when max_age_days <= 0, published_at is empty,
    or the date string cannot be parsed, so dateless entries are not dropped.
    """
    if max_age_days <= 0:
        return True
    raw = (published_at or "").strip()
    if not raw:
        return True

    parsed: datetime | None = None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(raw, fmt)
            break
        except ValueError:
            continue
    if parsed is None:
        try:
            iso_val = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
            dt = datetime.fromisoformat(iso_val)
            if dt.tzinfo is not None:
                parsed = dt.astimezone().replace(tzinfo=None)
            else:
                parsed = dt
        except ValueError:
            return True

    ref = now if now is not None else datetime.now()
    if ref.tzinfo is not None:
        ref = ref.astimezone().replace(tzinfo=None)
    return parsed >= ref - timedelta(days=max_age_days)


def filter_articles_by_age(
    items: list[FetchedArticle],
    max_age_days: int,
) -> list[FetchedArticle]:
    """Filter fetched articles by max_age_days (0 disables filtering)."""
    if max_age_days <= 0:
        return items
    ref = datetime.now()
    return [it for it in items if is_article_within_age(it.published_at, max_age_days, now=ref)]


def count_words(text: str) -> int:
    if not text:
        return 0
    return len(re.findall(r"[\u4e00-\u9fff]|[A-Za-z0-9_]+", text))


def make_snippet(text: str, max_len: int = 96) -> str:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def derive_short_title(text: str, max_len: int = 68) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    first = lines[0] if lines else ""
    first = re.sub(r"\s+", " ", first).strip()
    if not first:
        return "无标题"
    if len(first) <= max_len:
        return first
    return first[: max_len - 1].rstrip() + "…"


def _is_boilerplate(text: str) -> bool:
    s = re.sub(r"\s+", " ", text).strip()
    if not s:
        return True
    if s in WECHAT_BOILERPLATE_EXACT:
        return True
    for pref in WECHAT_BOILERPLATE_PREFIXES:
        if s.startswith(pref):
            return True
    return False


def _clean_inline_text(text: str) -> str:
    t = text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _has_block_children(tag: Tag) -> bool:
    for child in tag.children:
        if isinstance(child, Tag) and child.name in BLOCK_TAGS:
            return True
    return False


def soup_to_blocks(container: Tag | None) -> list[dict[str, str]]:
    """Extract clean structured blocks ({t: 'p'|'h3'|'q'|'code', v: str}) from a BS4 element."""
    if container is None:
        return []

    blocks: list[dict[str, str]] = []

    def emit(btype: str, raw: str) -> None:
        val = raw.strip() if btype == "code" else _clean_inline_text(raw)
        if not val:
            return
        if btype != "code" and _is_boilerplate(val):
            return
        if blocks and blocks[-1]["t"] == btype and blocks[-1]["v"] == val:
            return
        blocks.append({"t": btype, "v": val})

    def walk(node: Tag) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                continue
            if not isinstance(child, Tag):
                continue
            name = (child.name or "").lower()
            if name in ("script", "style", "noscript", "svg", "iframe", "button", "form", "nav", "footer", "aside"):
                continue
            style = (child.get("style") or "").lower().replace(" ", "")
            if "display:none" in style or "visibility:hidden" in style:
                continue

            if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                emit("h3", child.get_text(" ", strip=True))
            elif name == "pre":
                emit("code", child.get_text("", strip=False))
            elif name == "blockquote":
                text = child.get_text("\n", strip=True)
                emit("q", text)
            elif name == "p":
                # Keep inline line breaks if <br> is used inside a paragraph
                if child.find("br"):
                    parts = [p.strip() for p in child.get_text("\n").splitlines() if p.strip()]
                    for part in parts:
                        emit("p", part)
                else:
                    emit("p", child.get_text(" ", strip=True))
            elif name == "li":
                txt = child.get_text(" ", strip=True)
                if txt:
                    emit("p", f"• {txt}")
            elif name == "table":
                for tr in child.select("tr"):
                    cells = [c.get_text(" ", strip=True) for c in tr.select("th, td")]
                    cells = [c for c in cells if c]
                    if cells:
                        emit("p", " | ".join(cells))
            elif name in ("ul", "ol", "article", "main", "figure", "section", "div"):
                if name in ("div", "section", "figure") and not _has_block_children(child):
                    raw_txt = child.get_text("\n", strip=True)
                    if raw_txt:
                        for line in raw_txt.splitlines():
                            emit("p", line)
                else:
                    # Flush any direct non-empty text sitting next to child block elements
                    direct_chunks: list[str] = []
                    for sub in child.children:
                        if isinstance(sub, NavigableString):
                            txt = _clean_inline_text(str(sub))
                            if txt:
                                direct_chunks.append(txt)
                        elif isinstance(sub, Tag) and (sub.name or "").lower() not in BLOCK_TAGS:
                            if (sub.name or "").lower() not in ("script", "style", "noscript", "svg", "br", "img"):
                                txt = _clean_inline_text(sub.get_text(" ", strip=True))
                                if txt:
                                    direct_chunks.append(txt)
                        else:
                            if direct_chunks:
                                emit("p", " ".join(direct_chunks))
                                direct_chunks.clear()
                            if isinstance(sub, Tag):
                                walk_single(sub)
                    if direct_chunks:
                        emit("p", " ".join(direct_chunks))
            else:
                emit("p", child.get_text(" ", strip=True))

    def walk_single(tag: Tag) -> None:
        wrapper = BeautifulSoup("", "lxml")
        # Handle tag directly via a small dispatch
        name = (tag.name or "").lower()
        if name in ("script", "style", "noscript", "svg", "iframe", "button", "form", "nav", "footer", "aside"):
            return
        style = (tag.get("style") or "").lower().replace(" ", "")
        if "display:none" in style or "visibility:hidden" in style:
            return
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            emit("h3", tag.get_text(" ", strip=True))
        elif name == "pre":
            emit("code", tag.get_text("", strip=False))
        elif name == "blockquote":
            emit("q", tag.get_text("\n", strip=True))
        elif name == "p":
            if tag.find("br"):
                for part in [p.strip() for p in tag.get_text("\n").splitlines() if p.strip()]:
                    emit("p", part)
            else:
                emit("p", tag.get_text(" ", strip=True))
        elif name == "li":
            txt = tag.get_text(" ", strip=True)
            if txt:
                emit("p", f"• {txt}")
        elif name == "table":
            for tr in tag.select("tr"):
                cells = [c.get_text(" ", strip=True) for c in tr.select("th, td") if c.get_text(" ", strip=True)]
                if cells:
                    emit("p", " | ".join(cells))
        elif name in ("div", "section", "figure") and not _has_block_children(tag):
            for line in tag.get_text("\n", strip=True).splitlines():
                emit("p", line)
        else:
            walk(tag)
        del wrapper

    walk(container)
    return blocks


def plain_text_to_blocks(text: str) -> list[dict[str, str]]:
    if not text:
        return []
    blocks: list[dict[str, str]] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        line = _clean_inline_text(raw_line)
        if not line or _is_boilerplate(line):
            continue
        if line.startswith("#"):
            blocks.append({"t": "h3", "v": line.lstrip("#").strip()})
        elif line.startswith(">"):
            blocks.append({"t": "q", "v": line.lstrip(">").strip()})
        else:
            blocks.append({"t": "p", "v": line})
    return blocks


def blocks_to_plain_text(blocks: list[dict[str, str]]) -> str:
    return "\n\n".join(b["v"] for b in blocks if b.get("v")).strip()


def extract_images_from_soup(container: Tag | None, base_url: str = "") -> list[str]:
    if container is None:
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for img in container.select("img"):
        src = (
            img.get("data-src")
            or img.get("data-original")
            or img.get("src")
            or ""
        ).strip()
        if not src or src.startswith("data:"):
            continue
        if src.startswith("//"):
            src = "https:" + src
        elif base_url and not src.startswith(("http://", "https://")):
            src = urljoin(base_url, src)
        if not src.startswith(("http://", "https://")):
            continue
        if "mmbiz.qpic.cn" in src or "mmbiz.qlogo.cn" in src:
            src = src.replace("http://", "https://", 1)
        if src not in seen:
            seen.add(src)
            urls.append(src)
    return urls


def build_article(
    *,
    url: str,
    title: str,
    author: str = "",
    external_id: str = "",
    blocks: list[dict[str, str]] | None = None,
    content_text: str = "",
    images: list[str] | None = None,
    image_count: int | None = None,
    published_at: str = "",
    summary: str = "",
) -> FetchedArticle:
    final_blocks = blocks if blocks is not None else plain_text_to_blocks(content_text)
    final_text = content_text.strip() if content_text.strip() else blocks_to_plain_text(final_blocks)
    if not final_blocks and final_text:
        final_blocks = plain_text_to_blocks(final_text)
    final_images = list(dict.fromkeys(images or []))
    final_img_count = image_count if image_count is not None else len(final_images)
    wc = count_words(final_text)
    final_summary = summary.strip() if summary.strip() else make_snippet(final_text)
    if not final_summary and final_img_count > 0:
        final_summary = f"原文以图文内容为主（含 {final_img_count} 张配图，可点击临时展开查看）"
    final_title = title.strip() or derive_short_title(final_text, 68)
    return FetchedArticle(
        external_id=external_id,
        url=url.strip(),
        title=final_title,
        author=author.strip(),
        summary=final_summary,
        content_text=final_text,
        content_blocks=final_blocks,
        images=final_images,
        image_count=final_img_count,
        word_count=wc,
        published_at=published_at.strip(),
    )


def upsert_articles(
    conn: sqlite3.Connection,
    source_id: str,
    platform: str,
    items: list[FetchedArticle],
) -> int:
    """Insert new articles or enrich existing ones without overwriting read/star flags."""
    added = 0
    fetched_at = now_local_str()
    for it in items:
        if not it.url:
            continue
        existing = conn.execute(
            "SELECT id, content_text, word_count, image_count, published_at, title FROM articles WHERE url = ?",
            (it.url,),
        ).fetchone()
        if existing is None:
            art_id = canonical_article_id(it.url)
            # Guard against theoretical SHA1 prefix collision
            coll = conn.execute("SELECT url FROM articles WHERE id = ?", (art_id,)).fetchone()
            if coll and coll["url"] != it.url:
                art_id = "art_" + hashlib.sha256(it.url.encode("utf-8")).hexdigest()[:20]
            conn.execute(
                """
                INSERT INTO articles (
                    id, source_id, platform, external_id, url, title, author,
                    summary, content_text, content_blocks_json, images_json,
                    image_count, word_count, published_at, fetched_at, is_read, is_starred
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0)
                """,
                (
                    art_id,
                    source_id,
                    platform,
                    it.external_id,
                    it.url,
                    it.title,
                    it.author,
                    it.summary,
                    it.content_text,
                    json.dumps(it.content_blocks, ensure_ascii=False),
                    json.dumps(it.images, ensure_ascii=False),
                    it.image_count,
                    it.word_count,
                    it.published_at,
                    fetched_at,
                ),
            )
            added += 1
        else:
            old_wc = int(existing["word_count"] or 0)
            old_ic = int(existing["image_count"] or 0)
            old_pub = existing["published_at"] or ""
            should_upgrade_body = (it.word_count > old_wc and it.word_count > 0) or (
                it.image_count > old_ic and it.image_count > 0
            )
            new_pub = it.published_at if (not old_pub and it.published_at) else old_pub
            if should_upgrade_body:
                conn.execute(
                    """
                    UPDATE articles SET
                        title = ?,
                        summary = ?,
                        content_text = ?,
                        content_blocks_json = ?,
                        images_json = ?,
                        image_count = ?,
                        word_count = ?,
                        published_at = ?
                    WHERE id = ?
                    """,
                    (
                        it.title or existing["title"],
                        it.summary,
                        it.content_text,
                        json.dumps(it.content_blocks, ensure_ascii=False),
                        json.dumps(it.images, ensure_ascii=False),
                        it.image_count,
                        it.word_count,
                        new_pub,
                        existing["id"],
                    ),
                )
            elif new_pub != old_pub:
                conn.execute(
                    "UPDATE articles SET published_at = ? WHERE id = ?",
                    (new_pub, existing["id"]),
                )
    return added

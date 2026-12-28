"""LookBusy Reader FastAPI application serving REST API + built local React SPA."""

from __future__ import annotations

import json
import re
import uuid
import xml.sax.saxutils as xml_utils
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import anyio
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import config as cfg
from backend.config import (
    FRONTEND_DIST_DIR,
    ensure_dirs_and_migrate_secrets,
    now_local_str,
)
from backend.db import (
    get_conn,
    get_settings,
    init_db,
    normalize_close_behavior,
    normalize_shortcut_name,
    normalize_skin_id,
    normalize_skin_overrides,
    seed_default_data,
    serialize_article,
    serialize_source,
    set_setting,
)
from backend.fetchers.base import build_article, upsert_articles
from backend.fetchers.reddit import normalize_reddit_rss
from backend.fetchers.rss import discover_rss_url
from backend.fetchers.web_clip import fetch_single_web_article
from backend.fetchers.wechat_weread import (
    fetch_single_wechat_article,
    get_wechat_status,
    qr_manager,
    resolve_weread_book_id,
)
from backend.image_proxy import fetch_proxied_image
from backend.sync_service import sync_service


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_dirs_and_migrate_secrets()
    init_db()
    seed_default_data()
    yield


app = FastAPI(title="LookBusy Reader API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|https?://tauri\.localhost|tauri://localhost)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class ArticlePatch(BaseModel):
    is_read: bool | None = None
    is_starred: bool | None = None


class MarkAllReadBody(BaseModel):
    ids: list[str] | None = None
    platform: str | None = None
    source_id: str | None = None


class SourceCreateBody(BaseModel):
    platform: str
    name: str = ""
    alias: str = ""
    url: str = ""
    handle: str = ""


class SourcePatchBody(BaseModel):
    name: str | None = None
    alias: str | None = None
    enabled: bool | None = None


class SyncBody(BaseModel):
    scope: str = "non_wechat"


class ClipBody(BaseModel):
    platform: str = "clip"
    title: str = ""
    author: str = ""
    url: str = ""
    content_text: str = ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _source_counts(conn) -> dict[str, tuple[int, int]]:
    rows = conn.execute(
        """
        SELECT source_id,
               COUNT(*) AS total,
               SUM(CASE WHEN is_read = 0 THEN 1 ELSE 0 END) AS unread
        FROM articles
        GROUP BY source_id
        """
    ).fetchall()
    return {r["source_id"]: (int(r["total"] or 0), int(r["unread"] or 0)) for r in rows}


def _extra_image_hosts(conn) -> set[str]:
    hosts: set[str] = set()
    rows = conn.execute(
        "SELECT url, config_json FROM sources WHERE enabled = 1 AND platform IN ('blog', 'clip')"
    ).fetchall()
    for r in rows:
        for raw in (r["url"],):
            if raw:
                h = (urlparse(raw).hostname or "").lower()
                if h:
                    hosts.add(h)
        try:
            cfg = json.loads(r["config_json"] or "{}")
            rss_h = (urlparse(cfg.get("rss_url") or "").hostname or "").lower()
            if rss_h:
                hosts.add(rss_h)
        except ValueError:
            pass
    img_rows = conn.execute("SELECT images_json FROM articles WHERE image_count > 0").fetchall()
    for r in img_rows:
        try:
            imgs = json.loads(r["images_json"] or "[]")
            if isinstance(imgs, list):
                for img_url in imgs:
                    if isinstance(img_url, str) and img_url.startswith(("http://", "https://")):
                        h = (urlparse(img_url).hostname or "").lower()
                        if h:
                            hosts.add(h)
        except ValueError:
            pass
    return hosts


def _slug_source_id(platform: str) -> str:
    return f"{platform}_{uuid.uuid4().hex[:8]}"


# ---------------------------------------------------------------------------
# Health & Bootstrap
# ---------------------------------------------------------------------------


@app.get("/api/health")
def api_health():
    return {"ok": True, "service": "lookbusy-reader", "version": "1.0.0"}


@app.get("/api/bootstrap")
def api_bootstrap():
    conn = get_conn()
    try:
        settings = get_settings(conn)
        counts = _source_counts(conn)
        src_rows = conn.execute("SELECT * FROM sources ORDER BY created_at ASC").fetchall()
        sources = [serialize_source(r, counts) for r in src_rows]
        stat_row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN is_read = 0 THEN 1 ELSE 0 END) AS unread,
                   SUM(CASE WHEN is_starred = 1 THEN 1 ELSE 0 END) AS starred
            FROM articles
            """
        ).fetchone()
        stats = {
            "total": int(stat_row["total"] or 0),
            "unread": int(stat_row["unread"] or 0),
            "starred": int(stat_row["starred"] or 0),
        }
    finally:
        conn.close()

    # Check local session presence quickly without blocking bootstrap on WeRead network timeout
    wx_info = {"valid": False, "vid": "", "saved_at": "", "detail": "未登录"}
    from backend.config import WEREAD_SESSION_PATH

    if WEREAD_SESSION_PATH.exists():
        try:
            s = json.loads(WEREAD_SESSION_PATH.read_text(encoding="utf-8"))
            wx_info = {
                "valid": bool(s.get("cookies")),
                "vid": str(s.get("vid") or ""),
                "saved_at": str(s.get("saved_at") or ""),
                "detail": "本地已保存会话（点击同步时自动校验续期）",
            }
        except Exception:
            pass

    return {
        "settings": settings,
        "sources": sources,
        "stats": stats,
        "wechat_status": wx_info,
    }


# ---------------------------------------------------------------------------
# Articles
# ---------------------------------------------------------------------------


@app.get("/api/articles")
def api_list_articles(
    platform: str | None = None,
    source_id: str | None = None,
    unread_only: bool = False,
    starred_only: bool = False,
    q: str | None = None,
    limit: int = Query(default=300, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):
    where: list[str] = []
    params: list[Any] = []
    if platform:
        where.append("platform = ?")
        params.append(platform)
    if source_id:
        where.append("source_id = ?")
        params.append(source_id)
    if unread_only:
        where.append("is_read = 0")
    if starred_only:
        where.append("is_starred = 1")
    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(title LIKE ? OR author LIKE ? OR summary LIKE ? OR content_text LIKE ?)")
        params.extend([like, like, like, like])

    clause = ("WHERE " + " AND ".join(where)) if where else ""
    sql = f"""
        SELECT * FROM articles
        {clause}
        ORDER BY
            CASE WHEN published_at != '' THEN published_at ELSE fetched_at END DESC,
            fetched_at DESC
        LIMIT ? OFFSET ?
    """
    conn = get_conn()
    try:
        rows = conn.execute(sql, (*params, limit, offset)).fetchall()
        items = [serialize_article(r) for r in rows]
        return {"items": items, "count": len(items)}
    finally:
        conn.close()


@app.get("/api/articles/{article_id}")
def api_get_article(article_id: str):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="文章不存在")
        return serialize_article(row)
    finally:
        conn.close()


@app.patch("/api/articles/{article_id}")
def api_patch_article(article_id: str, body: ArticlePatch):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="文章不存在")
        if body.is_read is not None:
            conn.execute(
                "UPDATE articles SET is_read = ? WHERE id = ?",
                (1 if body.is_read else 0, article_id),
            )
        if body.is_starred is not None:
            conn.execute(
                "UPDATE articles SET is_starred = ? WHERE id = ?",
                (1 if body.is_starred else 0, article_id),
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        return serialize_article(updated)
    finally:
        conn.close()


@app.post("/api/articles/mark-all-read")
def api_mark_all_read(body: MarkAllReadBody):
    conn = get_conn()
    try:
        if body.ids:
            placeholders = ",".join("?" for _ in body.ids)
            cur = conn.execute(
                f"UPDATE articles SET is_read = 1 WHERE id IN ({placeholders}) AND is_read = 0",
                tuple(body.ids),
            )
        elif body.source_id:
            cur = conn.execute(
                "UPDATE articles SET is_read = 1 WHERE source_id = ? AND is_read = 0",
                (body.source_id,),
            )
        elif body.platform:
            cur = conn.execute(
                "UPDATE articles SET is_read = 1 WHERE platform = ? AND is_read = 0",
                (body.platform,),
            )
        else:
            cur = conn.execute("UPDATE articles SET is_read = 1 WHERE is_read = 0")
        conn.commit()
        return {"ok": True, "updated": cur.rowcount}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Sources CRUD
# ---------------------------------------------------------------------------


@app.get("/api/sources")
def api_list_sources():
    conn = get_conn()
    try:
        counts = _source_counts(conn)
        rows = conn.execute("SELECT * FROM sources ORDER BY created_at ASC").fetchall()
        return {"items": [serialize_source(r, counts) for r in rows]}
    finally:
        conn.close()


@app.post("/api/sources")
async def api_create_source(body: SourceCreateBody):
    platform = body.platform.strip().lower()
    if platform not in ("blog", "x", "wechat", "threads", "reddit", "clip"):
        raise HTTPException(status_code=400, detail="不支持的平台类型")

    raw_url = body.url.strip()
    raw_name = body.name.strip()
    raw_handle = body.handle.strip()
    raw_alias = body.alias.strip()

    if not raw_url and not raw_name and not raw_handle:
        raise HTTPException(status_code=400, detail="请至少填写名称、账号或链接")

    config: dict[str, Any] = {}
    name = raw_name
    handle = raw_handle
    email = f"{platform}@digest.local"
    url = raw_url

    if platform == "x":
        m = re.search(r"(?:x\.com|twitter\.com)/([A-Za-z0-9_]+)", raw_url or raw_name)
        uname = (m.group(1) if m else (raw_handle or raw_name)).lstrip("@").strip()
        if not uname:
            raise HTTPException(status_code=400, detail="无法识别 X 用户名")
        name = raw_name or f"@{uname}"
        if not name.startswith("@"):
            name = f"@{uname}"
        handle = uname
        url = f"https://x.com/{uname}"
        email = f"{uname.lower()}@updates.local"
        config = {"username": uname}

    elif platform == "threads":
        m = re.search(r"threads\.(?:com|net)/@?([A-Za-z0-9_.]+)", raw_url or raw_name)
        uname = (m.group(1) if m else (raw_handle or raw_name)).lstrip("@").strip()
        name = raw_name or f"@{uname}"
        handle = uname
        url = f"https://www.threads.com/@{uname}"
        email = f"{uname.lower()}@threads.local"
        config = {"username": uname}

    elif platform == "reddit":
        rss_url = normalize_reddit_rss(raw_url or raw_handle or raw_name)
        m = re.search(r"reddit\.com/(r/[A-Za-z0-9_]+|user/[A-Za-z0-9_-]+)", rss_url)
        label = m.group(1) if m else (raw_name or "reddit")
        name = raw_name or label
        handle = label
        url = rss_url.removesuffix("/.rss")
        email = "reddit@updates.local"
        config = {"rss_url": rss_url}

    elif platform == "wechat":
        candidate = raw_url or raw_handle or raw_name
        book_id = resolve_weread_book_id(candidate)
        if not book_id.startswith("MP_WXS_") and "mp.weixin.qq.com/s/" in raw_url:
            parsed = await anyio.to_thread.run_sync(fetch_single_wechat_article, raw_url)
            if parsed.get("book_id"):
                book_id = parsed["book_id"]
            if not name and parsed.get("author"):
                name = parsed["author"]
        if not book_id.startswith("MP_WXS_"):
            raise HTTPException(
                status_code=400,
                detail="请提供 MP_WXS_* 编号、含 __biz 的链接，或任意一篇公众号文章链接以自动识别",
            )
        name = name or book_id
        handle = handle or book_id
        email = "wechat@digest.local"
        config = {"book_id": book_id}

    elif platform == "blog":
        if not raw_url:
            raise HTTPException(status_code=400, detail="请填写博客网址或 RSS 链接")
        if not raw_url.startswith(("http://", "https://")):
            raw_url = "https://" + raw_url
        url = raw_url
        rss_url = await anyio.to_thread.run_sync(discover_rss_url, raw_url)
        if not rss_url:
            rss_url = raw_url
        host = (urlparse(raw_url).hostname or raw_url).removeprefix("www.")
        name = name or host
        handle = handle or "RSS + 正文提取"
        email = f"feed@{host}"
        config = {"rss_url": rss_url, "fetch_fulltext": True}

    else:  # clip
        name = name or "手动剪藏"
        handle = handle or "手动剪藏"
        email = "archive@clip.local"
        config = {"manual_only": True}

    alias = raw_alias or f"{name}（周报）"
    sid = _slug_source_id(platform)
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sources (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (sid, platform, name, alias, handle, email, url, json.dumps(config, ensure_ascii=False), now_local_str()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchone()
        return serialize_source(row, {})
    finally:
        conn.close()


@app.patch("/api/sources/{source_id}")
def api_patch_source(source_id: str, body: SourcePatchBody):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="订阅源不存在")
        if body.name is not None:
            conn.execute("UPDATE sources SET name = ? WHERE id = ?", (body.name.strip(), source_id))
        if body.alias is not None:
            conn.execute("UPDATE sources SET alias = ? WHERE id = ?", (body.alias.strip(), source_id))
        if body.enabled is not None:
            conn.execute("UPDATE sources SET enabled = ? WHERE id = ?", (1 if body.enabled else 0, source_id))
        conn.commit()
        updated = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        counts = _source_counts(conn)
        return serialize_source(updated, counts)
    finally:
        conn.close()


@app.delete("/api/sources/{source_id}")
def api_delete_source(source_id: str):
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="订阅源不存在")
        return {"ok": True, "deleted_id": source_id}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Sync & WeChat QR login
# ---------------------------------------------------------------------------


@app.post("/api/sync")
async def api_sync(body: SyncBody):
    res = await anyio.to_thread.run_sync(sync_service.run_sync, body.scope)
    return res


@app.get("/api/wechat/status")
async def api_wechat_status():
    return await anyio.to_thread.run_sync(get_wechat_status)


@app.post("/api/wechat/qr/start")
async def api_wechat_qr_start():
    try:
        return await anyio.to_thread.run_sync(qr_manager.start_session)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"生成微信读书二维码失败: {exc}")


@app.get("/api/wechat/qr/poll/{session_id}")
def api_wechat_qr_poll(session_id: str):
    return qr_manager.poll_session(session_id)


# ---------------------------------------------------------------------------
# Manual Clip & Single WeChat Article Catch-Up
# ---------------------------------------------------------------------------


@app.post("/api/clip")
async def api_clip(body: ClipBody):
    url = body.url.strip()
    title = body.title.strip()
    author = body.author.strip()
    content_text = body.content_text.strip()
    platform = body.platform.strip().lower() or "clip"

    blocks = None
    images: list[str] = []
    image_count = 0
    published_at = now_local_str()

    # Auto-extract full text when pasting a public URL with empty body
    if url.startswith(("http://", "https://")) and not content_text:
        if "mp.weixin.qq.com/s/" in url:
            platform = "wechat"
            parsed = await anyio.to_thread.run_sync(fetch_single_wechat_article, url)
            if parsed.get("error") and not parsed.get("blocks") and not parsed.get("images"):
                raise HTTPException(status_code=422, detail=f"公众号单篇抓取失败: {parsed['error']}")
            title = title or parsed.get("title") or "微信文章补录"
            author = author or parsed.get("author") or "微信公众号"
            blocks = parsed.get("blocks") or []
            content_text = parsed.get("content_text") or ""
            images = parsed.get("images") or []
            image_count = int(parsed.get("image_count") or len(images))
            if parsed.get("published_at"):
                published_at = parsed["published_at"]
        else:
            parsed = await anyio.to_thread.run_sync(fetch_single_web_article, url)
            if parsed.get("error") and not parsed.get("blocks") and not parsed.get("images"):
                raise HTTPException(status_code=422, detail=parsed["error"])
            url = parsed.get("url") or url
            host_fallback = (urlparse(url).hostname or "").removeprefix("www.") or "网页剪藏"
            title = title or parsed.get("title") or host_fallback
            author = author or parsed.get("author") or host_fallback
            blocks = parsed.get("blocks") or []
            content_text = parsed.get("content_text") or ""
            images = parsed.get("images") or []
            image_count = int(parsed.get("image_count") or len(images))
            if parsed.get("published_at"):
                published_at = parsed["published_at"]

    if not url:
        url = f"clip://local/{uuid.uuid4().hex[:12]}"
    if not title and not content_text:
        raise HTTPException(status_code=400, detail="请填写标题、正文或公开文章链接")

    default_author = "linux.do" if "linux.do" in url else "手动剪藏"
    art = build_article(
        url=url,
        title=title,
        author=author or default_author,
        blocks=blocks,
        content_text=content_text,
        images=images,
        image_count=image_count,
        published_at=published_at,
    )

    conn = get_conn()
    try:
        target_platform = platform if platform in ("wechat", "blog", "clip") else "clip"
        src_row = None

        if target_platform == "wechat":
            if art.author:
                src_row = conn.execute(
                    "SELECT id FROM sources WHERE platform = 'wechat' AND (lower(name) = lower(?) OR lower(handle) = lower(?)) LIMIT 1",
                    (art.author, art.author),
                ).fetchone()
            if src_row is not None:
                source_id = src_row["id"]
            else:
                source_id = _slug_source_id("wechat")
                s_name = art.author or "微信公众号补录"
                conn.execute(
                    """
                    INSERT INTO sources (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
                    VALUES (?, 'wechat', ?, ?, '单篇补录', 'wechat@clip.local', '', '{}', 1, ?)
                    """,
                    (source_id, s_name, f"{s_name}（归档）", now_local_str()),
                )
        elif "linux.do" in url:
            src_row = conn.execute("SELECT id FROM sources WHERE id = 'clip_linuxdo'").fetchone()
            if src_row is not None:
                source_id = src_row["id"]
            else:
                source_id = "clip_linuxdo"
                conn.execute(
                    """
                    INSERT INTO sources (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
                    VALUES ('clip_linuxdo', 'clip', 'linux.do', '社区精选剪藏', '手动剪藏', 'archive@clip.local', 'https://linux.do/', '{"manual_only": true}', 1, ?)
                    """,
                    (now_local_str(),),
                )
            target_platform = "clip"
        else:
            if target_platform == "blog" and url.startswith(("http://", "https://")):
                clip_host = (urlparse(url).hostname or "").lower().removeprefix("www.")
                if clip_host:
                    blog_rows = conn.execute("SELECT id, url FROM sources WHERE platform = 'blog'").fetchall()
                    for br in blog_rows:
                        bh = (urlparse(br["url"] or "").hostname or "").lower().removeprefix("www.")
                        if bh and (clip_host == bh or clip_host.endswith("." + bh)):
                            src_row = br
                            break
            if src_row is not None:
                source_id = src_row["id"]
            else:
                target_platform = "clip"
                src_row = conn.execute("SELECT id FROM sources WHERE id = 'clip_web'").fetchone()
                if src_row is not None:
                    source_id = src_row["id"]
                else:
                    source_id = "clip_web"
                    conn.execute(
                        """
                        INSERT INTO sources (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
                        VALUES ('clip_web', 'clip', '单篇精选剪藏', '专题参考资料', '单篇链接/摘录', 'clip@archive.local', '', '{"manual_only": true}', 1, ?)
                        """,
                        (now_local_str(),),
                    )

        upsert_articles(conn, source_id, target_platform, [art])
        conn.commit()
        row = conn.execute("SELECT * FROM articles WHERE url = ?", (art.url,)).fetchone()
        return serialize_article(row)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Option 1 On-Demand Image Pass-Through Proxy (Zero Disk Cache)
# ---------------------------------------------------------------------------


@app.get("/api/proxy/image")
async def api_proxy_image(url: str = Query(..., min_length=8, max_length=2048)):
    conn = get_conn()
    try:
        extra_hosts = _extra_image_hosts(conn)
    finally:
        conn.close()

    try:
        data, content_type = await anyio.to_thread.run_sync(fetch_proxied_image, url, extra_hosts)
    except PermissionError as exc:
        return JSONResponse(status_code=403, content={"detail": str(exc)})
    except ValueError as exc:
        return JSONResponse(status_code=413, content={"detail": str(exc)})
    except Exception as exc:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------------------------------------------------------------------------
# Settings & OPML export
# ---------------------------------------------------------------------------


@app.get("/api/settings")
def api_get_settings():
    conn = get_conn()
    try:
        return get_settings(conn)
    finally:
        conn.close()


_CUSTOM_ICON_MEDIA_TYPES: dict[str, str] = {
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}
_MAX_CUSTOM_ICON_BYTES = 2 * 1024 * 1024


@app.get("/api/appearance/icon/{skin_id}")
def api_get_appearance_icon(skin_id: str):
    canonical = normalize_skin_id(skin_id)
    if canonical not in {"mail", "docs", "writer", "app"}:
        raise HTTPException(status_code=404, detail="未知的皮肤图标标识")

    if canonical != "app":
        conn = get_conn()
        try:
            settings = get_settings(conn)
            overrides = normalize_skin_overrides(settings.get("skin_overrides"))
        except ValueError:
            overrides = {}
        finally:
            conn.close()

        raw_path = (overrides.get(canonical) or {}).get("icon_path", "")
        if raw_path:
            candidate = Path(raw_path).expanduser()
            suffix = candidate.suffix.lower()
            try:
                if (
                    suffix in _CUSTOM_ICON_MEDIA_TYPES
                    and candidate.is_file()
                    and candidate.stat().st_size <= _MAX_CUSTOM_ICON_BYTES
                ):
                    return FileResponse(
                        str(candidate),
                        media_type=_CUSTOM_ICON_MEDIA_TYPES[suffix],
                        headers={
                            "Cache-Control": "no-store",
                            "X-Icon-Source": "custom",
                        },
                    )
            except OSError:
                pass

    builtin_name = "app.png" if canonical == "app" else f"skin_{canonical}.png"
    builtin_path = cfg.ICONS_DIR / builtin_name
    if not builtin_path.is_file():
        raise HTTPException(status_code=404, detail="内置图标资源缺失")
    return FileResponse(
        str(builtin_path),
        media_type="image/png",
        headers={
            "Cache-Control": "no-store",
            "X-Icon-Source": "builtin",
        },
    )


@app.patch("/api/settings")
def api_patch_settings(body: dict[str, Any]):
    allowed = {
        "active_skin",
        "alias_mode",
        "auto_sync_on_startup",
        "skin_overrides",
        "sync_desktop_shortcut",
        "desktop_shortcut_name",
        "close_behavior",
    }
    conn = get_conn()
    try:
        for k, v in body.items():
            if k not in allowed:
                continue
            if k == "active_skin":
                set_setting(conn, k, normalize_skin_id(str(v)))
            elif k == "desktop_shortcut_name":
                set_setting(conn, k, normalize_shortcut_name(None if v is None else str(v)))
            elif k == "close_behavior":
                try:
                    set_setting(conn, k, normalize_close_behavior(None if v is None else str(v)))
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            elif k == "skin_overrides":
                try:
                    normalized = normalize_skin_overrides(v)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                set_setting(
                    conn,
                    k,
                    json.dumps(normalized, ensure_ascii=False, separators=(",", ":")),
                )
            else:
                val = str(v).lower() if isinstance(v, bool) else str(v)
                set_setting(conn, k, val)
        conn.commit()
        return get_settings(conn)
    finally:
        conn.close()


@app.get("/api/opml")
def api_export_opml():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT name, url, config_json FROM sources WHERE platform = 'blog' ORDER BY name ASC").fetchall()
    finally:
        conn.close()

    outlines: list[str] = []
    for r in rows:
        try:
            cfg = json.loads(r["config_json"] or "{}")
        except ValueError:
            cfg = {}
        xml_url = cfg.get("rss_url") or r["url"] or ""
        html_url = r["url"] or xml_url
        name = xml_utils.escape(r["name"], {'"': "&quot;"})
        outlines.append(
            f'      <outline text="{name}" title="{name}" type="rss" '
            f'xmlUrl="{xml_utils.escape(xml_url, {chr(34): "&quot;"})}" '
            f'htmlUrl="{xml_utils.escape(html_url, {chr(34): "&quot;"})}"/>'
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<opml version="2.0">\n'
        '  <head><title>LookBusy Reader Subscriptions</title></head>\n'
        '  <body>\n'
        '    <outline text="Blogs" title="Blogs">\n'
        + "\n".join(outlines)
        + "\n    </outline>\n  </body>\n</opml>\n"
    )
    return Response(
        content=xml,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="lookbusy-reader-subscriptions.opml"'},
    )


# ---------------------------------------------------------------------------
# Static frontend serving (SPA fallback)
# ---------------------------------------------------------------------------

if (FRONTEND_DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    index_path = FRONTEND_DIST_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse(
            status_code=200,
            content={"message": "LookBusy Reader backend is running. Run frontend build or use ./start.ps1 (Windows) or ./start.sh (macOS/Linux)."},
        )
    candidate = (FRONTEND_DIST_DIR / full_path).resolve()
    if full_path and candidate.is_file() and FRONTEND_DIST_DIR.resolve() in candidate.parents:
        return FileResponse(str(candidate))
    return FileResponse(str(index_path))

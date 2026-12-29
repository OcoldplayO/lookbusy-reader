"""LookBusy Reader FastAPI application serving REST API + built local React SPA."""

from __future__ import annotations

import json
import re
import uuid
import xml.sax.saxutils as xml_utils
from concurrent.futures import ThreadPoolExecutor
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
    normalize_auto_sync_interval,
    normalize_blog_fulltext_mode,
    normalize_close_behavior,
    normalize_reader_font_family,
    normalize_reader_font_size,
    normalize_shortcut_name,
    normalize_skin_id,
    normalize_skin_overrides,
    normalize_sync_max_age_days,
    normalize_sync_max_items,
    seed_default_data,
    serialize_article,
    serialize_source,
    set_setting,
    validate_slug,
)
from backend.extensions import (
    ensure_default_plugins_seeded,
    import_custom_skin,
    import_local_plugin,
    install_catalog_plugin,
    install_catalog_skin,
    is_known_skin_id,
    list_custom_skins,
    list_plugins,
    resolve_plugin_asset,
    resolve_skin_asset,
    uninstall_custom_skin,
    uninstall_plugin,
    update_plugin,
)
from backend.fetchers.base import build_article, upsert_articles
from backend.fetchers.reddit import normalize_reddit_rss
from backend.fetchers.rss import discover_rss_url, discover_rss_with_meta
from backend.fetchers.web_clip import fetch_single_web_article
from backend.fetchers.wechat_weread import (
    fetch_single_wechat_article,
    get_wechat_status,
    qr_manager,
    resolve_weread_book_id,
)
from backend.image_proxy import fetch_proxied_image
from backend.source_importer import (
    compute_source_fingerprints,
    detect_platform_and_target,
    find_duplicate_name,
    load_existing_fingerprints,
    parse_batch_lines,
    parse_json_sources_text,
    parse_opml_text,
    probe_reddit_rss,
    probe_threads_account,
    probe_x_account,
    resolve_source_spec,
)
from backend.sync_service import sync_service

_DEFAULT_DISCOVER_RSS_URL = discover_rss_url
_DEFAULT_DISCOVER_RSS_META = discover_rss_with_meta
_DEFAULT_FETCH_WECHAT = fetch_single_wechat_article
_DEFAULT_PROBE_REDDIT = probe_reddit_rss
_DEFAULT_PROBE_X = probe_x_account
_DEFAULT_PROBE_THREADS = probe_threads_account
_MAX_BATCH_ITEMS = 200


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_dirs_and_migrate_secrets()
    init_db()
    seed_default_data()
    conn = get_conn()
    try:
        ensure_default_plugins_seeded(conn)
    finally:
        conn.close()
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
    platform: str = "auto"
    name: str = ""
    alias: str = ""
    url: str = ""
    handle: str = ""
    verify: bool = True


class SourceBatchBody(BaseModel):
    text: str
    verify: bool = True


class SourceImportBody(BaseModel):
    content: str
    format: str = "auto"
    filename: str = ""
    verify: bool | None = None


class SourcePatchBody(BaseModel):
    name: str | None = None
    alias: str | None = None
    enabled: bool | None = None


class SyncBody(BaseModel):
    scope: str = "non_wechat"
    source_ids: list[str] | None = None


class ClipBody(BaseModel):
    platform: str = "clip"
    title: str = ""
    author: str = ""
    url: str = ""
    content_text: str = ""


class PluginImportBody(BaseModel):
    manifest: dict[str, Any] | None = None
    main_js: str | None = None
    styles_css: str | None = None
    zip_base64: str | None = None


class PluginPatchBody(BaseModel):
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class CustomSkinImportBody(BaseModel):
    manifest: dict[str, Any] | None = None
    css: str | None = None
    zip_base64: str | None = None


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


def _resolve_with_active_hooks(
    raw_input: str,
    *,
    platform: str = "auto",
    name: str = "",
    alias: str = "",
    handle: str = "",
    email: str = "",
    explicit_rss_url: str = "",
    explicit_config: dict[str, Any] | None = None,
    enabled: bool = True,
    verify: bool = True,
) -> dict[str, Any]:
    discover_fn = discover_rss_url if discover_rss_url is not _DEFAULT_DISCOVER_RSS_URL else None
    return resolve_source_spec(
        raw_input,
        platform=platform,
        name=name,
        alias=alias,
        handle=handle,
        email=email,
        explicit_rss_url=explicit_rss_url,
        explicit_config=explicit_config,
        enabled=enabled,
        verify=verify,
        discover_rss_fn=discover_fn,
        discover_rss_meta_fn=discover_rss_with_meta,
        fetch_wechat_fn=fetch_single_wechat_article,
        probe_reddit_fn=probe_reddit_rss,
        probe_x_fn=probe_x_account,
        probe_threads_fn=probe_threads_account,
    )


def _insert_resolved_source(
    conn,
    spec: dict[str, Any],
    preferred_id: str = "",
    existing_ids: set[str] | None = None,
) -> str:
    sid = preferred_id.strip() if preferred_id else ""
    if not sid or (existing_ids is not None and sid in existing_ids):
        sid = _slug_source_id(spec["platform"])
    elif existing_ids is None:
        hit = conn.execute("SELECT 1 FROM sources WHERE id = ?", (sid,)).fetchone()
        if hit is not None:
            sid = _slug_source_id(spec["platform"])
    conn.execute(
        """
        INSERT INTO sources (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
            spec["platform"],
            spec["name"],
            spec["alias"],
            spec["handle"],
            spec["email"],
            spec["url"],
            json.dumps(spec["config"], ensure_ascii=False),
            1 if spec.get("enabled", True) else 0,
            now_local_str(),
        ),
    )
    if existing_ids is not None:
        existing_ids.add(sid)
    return sid


def _run_batch_resolution(
    entries: list[dict[str, Any]],
    *,
    existing_snapshot: dict[str, str],
    verify: bool,
    source_kind: str = "batch",
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    to_resolve: list[tuple[int, dict[str, Any]]] = []

    for idx, entry in enumerate(entries):
        if entry.get("invalid"):
            results.append(
                {
                    "idx": idx,
                    "line": entry["line"],
                    "raw": entry["raw"],
                    "platform": "",
                    "name": "",
                    "status": "failed",
                    "reason": str(entry["invalid"]),
                    "warning": "",
                    "spec": None,
                }
            )
            continue

        raw_input = str(entry.get("input") or "").strip()
        explicit_plat = str(entry.get("platform") or "auto").strip().lower() or "auto"
        explicit_rss = str(entry.get("rss_url") or "").strip()
        explicit_cfg = entry.get("config") if isinstance(entry.get("config"), dict) else None
        raw_name = str(entry.get("name") or "").strip()
        raw_handle = str(entry.get("handle") or "").strip()

        # Quick pre-check for obvious syntactic duplicates before hitting the network
        try:
            detected_plat, detected_target = detect_platform_and_target(
                raw_input or raw_handle or raw_name, explicit_plat
            )
        except ValueError as exc:
            results.append(
                {
                    "idx": idx,
                    "line": entry["line"],
                    "raw": entry["raw"],
                    "platform": "",
                    "name": raw_name,
                    "status": "failed",
                    "reason": str(exc),
                    "warning": "",
                    "spec": None,
                }
            )
            continue

        pre_cfg = dict(explicit_cfg) if explicit_cfg else {}
        if explicit_rss:
            pre_cfg.setdefault("rss_url", explicit_rss)
        pre_fps = compute_source_fingerprints(
            detected_plat,
            url=detected_target if detected_plat != "wechat" else "",
            handle=raw_handle or (detected_target if detected_plat in ("x", "threads", "reddit") else ""),
            config=pre_cfg,
            name=raw_name,
        )
        # Skip pre-network dedup for raw WeChat article URLs without book_id yet
        if detected_plat == "wechat" and not any(fp.startswith("wechat:mp_wxs_") for fp in pre_fps):
            pre_fps = set()
        dup = find_duplicate_name(pre_fps, existing_snapshot)
        if dup is not None:
            results.append(
                {
                    "idx": idx,
                    "line": entry["line"],
                    "raw": entry["raw"],
                    "platform": detected_plat,
                    "name": raw_name or dup,
                    "status": "skipped",
                    "reason": f"已存在相同订阅源：{dup}",
                    "warning": "",
                    "spec": None,
                }
            )
            continue

        to_resolve.append((idx, entry))

    def _worker(pair: tuple[int, dict[str, Any]]) -> dict[str, Any]:
        idx, entry = pair
        raw_input = str(entry.get("input") or "").strip()
        try:
            spec = _resolve_with_active_hooks(
                raw_input,
                platform=str(entry.get("platform") or "auto"),
                name=str(entry.get("name") or ""),
                alias=str(entry.get("alias") or ""),
                handle=str(entry.get("handle") or ""),
                email=str(entry.get("email") or ""),
                explicit_rss_url=str(entry.get("rss_url") or ""),
                explicit_config=entry.get("config") if isinstance(entry.get("config"), dict) else None,
                enabled=bool(entry.get("enabled", True)),
                verify=verify,
            )
            if source_kind == "json" and not verify:
                spec["reason"] = "已从 JSON 导入"
            elif source_kind == "opml" and not verify:
                spec["reason"] = "已从 OPML 导入"
            return {
                "idx": idx,
                "line": entry["line"],
                "raw": entry["raw"],
                "platform": spec["platform"],
                "name": spec["name"],
                "status": "pending_insert",
                "reason": spec["reason"],
                "warning": spec.get("warning", ""),
                "preferred_id": str(entry.get("id") or ""),
                "spec": spec,
            }
        except ValueError as exc:
            return {
                "idx": idx,
                "line": entry["line"],
                "raw": entry["raw"],
                "platform": str(entry.get("platform") or ""),
                "name": str(entry.get("name") or ""),
                "status": "failed",
                "reason": str(exc),
                "warning": "",
                "spec": None,
            }
        except Exception as exc:
            return {
                "idx": idx,
                "line": entry["line"],
                "raw": entry["raw"],
                "platform": str(entry.get("platform") or ""),
                "name": str(entry.get("name") or ""),
                "status": "failed",
                "reason": f"解析失败：{exc}",
                "warning": "",
                "spec": None,
            }

    if to_resolve:
        max_workers = 4 if verify else 1
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for item in pool.map(_worker, to_resolve):
                results.append(item)

    results.sort(key=lambda r: r["idx"])
    return results


def _commit_batch_results(conn, resolved_items: list[dict[str, Any]]) -> dict[str, Any]:
    existing_fps = load_existing_fingerprints(conn)
    existing_ids = {r[0] for r in conn.execute("SELECT id FROM sources").fetchall()}
    added = 0
    skipped = 0
    failed = 0
    out_items: list[dict[str, Any]] = []

    for item in resolved_items:
        status = item["status"]
        if status == "pending_insert" and item["spec"] is not None:
            spec = item["spec"]
            dup = find_duplicate_name(spec["fingerprints"], existing_fps)
            if dup is not None:
                status = "skipped"
                reason = f"已存在相同订阅源：{dup}"
                skipped += 1
            else:
                _insert_resolved_source(
                    conn,
                    spec,
                    preferred_id=str(item.get("preferred_id") or ""),
                    existing_ids=existing_ids,
                )
                for fp in spec["fingerprints"]:
                    existing_fps.setdefault(fp, spec["name"])
                status = "added"
                reason = item["reason"]
                added += 1
            out_items.append(
                {
                    "line": item["line"],
                    "raw": item["raw"],
                    "platform": spec["platform"],
                    "name": spec["name"],
                    "status": status,
                    "reason": reason,
                    "warning": item.get("warning", ""),
                }
            )
        else:
            if status == "skipped":
                skipped += 1
            else:
                failed += 1
            out_items.append(
                {
                    "line": item["line"],
                    "raw": item["raw"],
                    "platform": item["platform"],
                    "name": item["name"],
                    "status": status,
                    "reason": item["reason"],
                    "warning": item.get("warning", ""),
                }
            )

    if added > 0:
        conn.commit()
    return {
        "ok": True,
        "total": len(out_items),
        "added": added,
        "skipped": skipped,
        "failed": failed,
        "items": out_items,
    }


@app.post("/api/sources")
async def api_create_source(body: SourceCreateBody):
    raw_input = body.url.strip() or body.handle.strip() or body.name.strip()
    if not raw_input:
        raise HTTPException(status_code=400, detail="请至少填写名称、账号或链接")

    try:
        spec = await anyio.to_thread.run_sync(
            lambda: _resolve_with_active_hooks(
                raw_input,
                platform=body.platform,
                name=body.name,
                alias=body.alias,
                handle=body.handle,
                verify=body.verify,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    conn = get_conn()
    try:
        existing_fps = load_existing_fingerprints(conn)
        dup_name = find_duplicate_name(spec["fingerprints"], existing_fps)
        if dup_name is not None:
            raise HTTPException(status_code=409, detail=f"已存在相同订阅源：{dup_name}")
        sid = _insert_resolved_source(conn, spec)
        conn.commit()
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchone()
        payload = serialize_source(row, {})
        payload["warning"] = spec.get("warning", "")
        return payload
    finally:
        conn.close()


@app.post("/api/sources/batch")
async def api_batch_create_sources(body: SourceBatchBody):
    entries = parse_batch_lines(body.text)
    if not entries:
        raise HTTPException(status_code=400, detail="未检测到有效的订阅源行（空行和 # 注释会自动忽略）")
    if len(entries) > _MAX_BATCH_ITEMS:
        raise HTTPException(status_code=400, detail=f"单次最多支持导入 {_MAX_BATCH_ITEMS} 条订阅源")

    conn = get_conn()
    try:
        existing_snapshot = load_existing_fingerprints(conn)
    finally:
        conn.close()

    resolved = await anyio.to_thread.run_sync(
        lambda: _run_batch_resolution(
            entries,
            existing_snapshot=existing_snapshot,
            verify=body.verify,
            source_kind="batch",
        )
    )

    conn = get_conn()
    try:
        return _commit_batch_results(conn, resolved)
    finally:
        conn.close()


@app.post("/api/sources/import")
async def api_import_sources(body: SourceImportBody):
    raw_content = (body.content or "").lstrip("\ufeff").strip()
    if not raw_content:
        raise HTTPException(status_code=400, detail="导入内容为空")

    fmt = (body.format or "auto").strip().lower()
    if fmt == "auto":
        fname = (body.filename or "").strip().lower()
        if fname.endswith(".json"):
            fmt = "json"
        elif fname.endswith((".opml", ".xml")):
            fmt = "opml"
        elif raw_content.startswith(("{", "[")):
            fmt = "json"
        elif raw_content.startswith("<"):
            fmt = "opml"
        else:
            raise HTTPException(status_code=400, detail="无法识别文件格式，请上传 .opml / .xml / .json 文件")

    if fmt not in ("json", "opml"):
        raise HTTPException(status_code=400, detail=f"不支持的导入格式：{body.format}")

    try:
        entries = parse_json_sources_text(raw_content) if fmt == "json" else parse_opml_text(raw_content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if len(entries) > _MAX_BATCH_ITEMS:
        raise HTTPException(status_code=400, detail=f"单次最多支持导入 {_MAX_BATCH_ITEMS} 条订阅源")

    should_verify = (fmt == "opml") if body.verify is None else bool(body.verify)

    conn = get_conn()
    try:
        existing_snapshot = load_existing_fingerprints(conn)
    finally:
        conn.close()

    resolved = await anyio.to_thread.run_sync(
        lambda: _run_batch_resolution(
            entries,
            existing_snapshot=existing_snapshot,
            verify=should_verify,
            source_kind=fmt,
        )
    )

    conn = get_conn()
    try:
        return _commit_batch_results(conn, resolved)
    finally:
        conn.close()


@app.get("/api/sources/export")
def api_export_sources_json():
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT id, platform, name, alias, handle, email, url, config_json, enabled
            FROM sources
            ORDER BY rowid ASC
            """
        ).fetchall()
    finally:
        conn.close()

    sources = []
    for r in rows:
        try:
            src_cfg = json.loads(r["config_json"] or "{}")
            if not isinstance(src_cfg, dict):
                src_cfg = {}
        except ValueError:
            src_cfg = {}
        sources.append(
            {
                "id": r["id"],
                "platform": r["platform"],
                "name": r["name"],
                "alias": r["alias"],
                "handle": r["handle"] or "",
                "email": r["email"] or "feed@digest.local",
                "url": r["url"] or "",
                "config": src_cfg,
                "enabled": bool(r["enabled"]),
            }
        )
    payload = json.dumps({"version": 1, "sources": sources}, ensure_ascii=False, indent=2) + "\n"
    return Response(
        content=payload,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="lookbusy-reader-sources.json"'},
    )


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
    res = await anyio.to_thread.run_sync(sync_service.run_sync, body.scope, body.source_ids)
    return res


@app.post("/api/sync/start")
async def api_sync_start(body: SyncBody):
    res = await anyio.to_thread.run_sync(
        sync_service.start_sync_async,
        body.scope,
        body.source_ids,
    )
    return res


@app.get("/api/sync/status")
def api_sync_status():
    return sync_service.get_status()


@app.post("/api/sync/cancel")
def api_sync_cancel():
    return sync_service.cancel_sync()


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
    try:
        canonical = validate_slug(canonical)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="未知的皮肤图标标识") from exc
    if not is_known_skin_id(canonical):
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

        # Check installed S1 custom skin pack icon
        skin_pack_icon = cfg.get_user_skins_dir() / canonical / "icon.png"
        if skin_pack_icon.is_file():
            return FileResponse(
                str(skin_pack_icon),
                media_type="image/png",
                headers={
                    "Cache-Control": "no-store",
                    "X-Icon-Source": "skin-pack",
                },
            )

    stem = canonical.replace("-", "_")
    builtin_name = "app.png" if canonical == "app" else f"skin_{stem}.png"
    builtin_path = cfg.ICONS_DIR / builtin_name
    if not builtin_path.is_file():
        builtin_path = cfg.ICONS_DIR / "app.png"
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
        "sync_max_items",
        "sync_max_age_days",
        "sync_blog_fulltext_mode",
        "auto_sync_interval_min",
        "reader_font_size",
        "reader_font_family",
        "skin_overrides",
        "sync_desktop_shortcut",
        "desktop_shortcut_name",
        "close_behavior",
    }
    validators = {
        "sync_max_items": normalize_sync_max_items,
        "sync_max_age_days": normalize_sync_max_age_days,
        "sync_blog_fulltext_mode": normalize_blog_fulltext_mode,
        "auto_sync_interval_min": normalize_auto_sync_interval,
        "reader_font_size": normalize_reader_font_size,
        "reader_font_family": normalize_reader_font_family,
    }
    conn = get_conn()
    try:
        for k, v in body.items():
            if k not in allowed:
                continue
            if k == "active_skin":
                try:
                    set_setting(conn, k, validate_slug(normalize_skin_id(str(v))))
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            elif k == "desktop_shortcut_name":
                set_setting(conn, k, normalize_shortcut_name(None if v is None else str(v)))
            elif k == "close_behavior":
                try:
                    set_setting(conn, k, normalize_close_behavior(None if v is None else str(v)))
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            elif k in validators:
                try:
                    set_setting(conn, k, validators[k](v))
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            elif k == "auto_sync_on_startup":
                if isinstance(v, bool):
                    set_setting(conn, k, "true" if v else "false")
                else:
                    set_setting(conn, k, "true" if str(v).strip().lower() == "true" else "false")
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
# P1 Offline Hot-Pluggable Plugins
# ---------------------------------------------------------------------------


@app.get("/api/plugins")
def api_list_plugins():
    conn = get_conn()
    try:
        return list_plugins(conn)
    finally:
        conn.close()


@app.post("/api/plugins/install/{plugin_id}")
def api_install_plugin(plugin_id: str):
    conn = get_conn()
    try:
        return install_catalog_plugin(conn, plugin_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@app.post("/api/plugins/import")
def api_import_plugin(body: PluginImportBody):
    conn = get_conn()
    try:
        return import_local_plugin(
            conn,
            zip_base64=body.zip_base64,
            manifest=body.manifest,
            main_js=body.main_js,
            styles_css=body.styles_css,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.patch("/api/plugins/{plugin_id}")
def api_patch_plugin(plugin_id: str, body: PluginPatchBody):
    conn = get_conn()
    try:
        return update_plugin(conn, plugin_id, enabled=body.enabled, config=body.config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@app.delete("/api/plugins/{plugin_id}")
def api_delete_plugin(plugin_id: str):
    conn = get_conn()
    try:
        return uninstall_plugin(conn, plugin_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.get("/api/plugins/{plugin_id}/assets/{filename}")
def api_get_plugin_asset(plugin_id: str, filename: str):
    try:
        asset_path, media_type = resolve_plugin_asset(plugin_id, filename)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        str(asset_path),
        media_type=media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------------------------------------------------------------------------
# S1 Custom Skin Packs
# ---------------------------------------------------------------------------


@app.get("/api/skins/custom")
def api_list_custom_skins():
    return list_custom_skins()


@app.post("/api/skins/custom/install/{skin_id}")
def api_install_custom_skin(skin_id: str):
    try:
        return install_catalog_skin(skin_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/skins/custom/import")
def api_import_custom_skin(body: CustomSkinImportBody):
    try:
        return import_custom_skin(
            zip_base64=body.zip_base64,
            manifest=body.manifest,
            css=body.css,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/skins/custom/{skin_id}")
def api_delete_custom_skin(skin_id: str):
    try:
        result = uninstall_custom_skin(skin_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    conn = get_conn()
    try:
        settings = get_settings(conn)
        if settings.get("active_skin") == result["uninstalled_id"]:
            set_setting(conn, "active_skin", "mono-dark")
            conn.commit()
            result["reset_active_skin"] = "mono-dark"
    finally:
        conn.close()
    return result


@app.get("/api/skins/custom/{skin_id}/assets/{filename}")
def api_get_custom_skin_asset(skin_id: str, filename: str):
    try:
        asset_path, media_type = resolve_skin_asset(skin_id, filename)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        str(asset_path),
        media_type=media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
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

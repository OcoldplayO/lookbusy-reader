"""Thread-safe, concurrent, cancellable sync orchestrator with live task progress."""

from __future__ import annotations

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from backend.config import now_local_str
from backend.db import (
    DEFAULT_SETTINGS,
    get_conn,
    get_settings,
    set_setting,
)
from backend.fetchers.base import upsert_articles
from backend.fetchers.reddit import fetch_reddit_source
from backend.fetchers.rss import fetch_rss_source_with_meta
from backend.fetchers.threads import fetch_threads_source
from backend.fetchers.wechat_weread import sync_wechat_sources
from backend.fetchers.x_guest import XGuestClient

_NON_WECHAT_PLATFORMS = ("blog", "x", "threads", "reddit")


def _idle_snapshot() -> dict[str, Any]:
    return {
        "task_id": "",
        "running": False,
        "cancelling": False,
        "cancelled": False,
        "scope": "",
        "source_ids": [],
        "started_at": "",
        "finished_at": "",
        "elapsed_ms": 0,
        "total": 0,
        "completed": 0,
        "ok_count": 0,
        "skipped_count": 0,
        "failed_count": 0,
        "cancelled_count": 0,
        "added_total": 0,
        "status": "idle",
        "need_login": False,
        "error": "",
        "synced_at": "",
        "items": [],
    }


def _copy_snapshot(state: dict[str, Any], started_mono: float | None) -> dict[str, Any]:
    snap = dict(state)
    snap["source_ids"] = list(state.get("source_ids") or [])
    snap["items"] = [dict(it) for it in (state.get("items") or [])]
    if snap.get("running") and started_mono is not None:
        snap["elapsed_ms"] = max(0, int((time.monotonic() - started_mono) * 1000))
    return snap


def _build_item_entry(src: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": src["id"],
        "name": src["name"],
        "alias": src.get("alias") or src["name"],
        "platform": src["platform"],
        "status": "waiting",
        "detail": "等待调度…",
        "fetched": 0,
        "added": 0,
        "elapsed_ms": 0,
        "error": "",
    }


def _row_to_source(row: Any) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    try:
        parsed = json.loads(row["config_json"] or "{}")
        if isinstance(parsed, dict):
            cfg = parsed
    except (ValueError, TypeError):
        cfg = {}
    return {
        "id": row["id"],
        "platform": row["platform"],
        "name": row["name"],
        "alias": row["alias"] or row["name"],
        "handle": row["handle"] or "",
        "url": row["url"] or "",
        "config": cfg,
    }


class SyncService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._db_write_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._started_mono: float | None = None
        self._task_state: dict[str, Any] = _idle_snapshot()

    def _load_plan(
        self,
        scope: str,
        source_ids: list[str] | None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        clean_scope = (scope or "non_wechat").strip()
        dedup_ids: list[str] = []
        if source_ids:
            seen: set[str] = set()
            for raw_id in source_ids:
                sid = str(raw_id or "").strip()
                if sid and sid not in seen:
                    seen.add(sid)
                    dedup_ids.append(sid)

        conn = get_conn()
        try:
            settings = get_settings(conn)
            if dedup_ids:
                placeholders = ",".join("?" for _ in dedup_ids)
                rows = conn.execute(
                    f"SELECT * FROM sources WHERE id IN ({placeholders})",
                    tuple(dedup_ids),
                ).fetchall()
                by_id = {r["id"]: _row_to_source(r) for r in rows}
                sources = [by_id[sid] for sid in dedup_ids if sid in by_id]
                if clean_scope == "non_wechat":
                    sources = [s for s in sources if s["platform"] in _NON_WECHAT_PLATFORMS]
                elif clean_scope == "wechat":
                    sources = [s for s in sources if s["platform"] == "wechat"]
                elif clean_scope != "selected":
                    raise ValueError(f"不支持的同步范围: {clean_scope}")
            elif clean_scope == "non_wechat":
                rows = conn.execute(
                    "SELECT * FROM sources WHERE enabled = 1 AND platform IN ('blog', 'x', 'threads', 'reddit') ORDER BY created_at ASC"
                ).fetchall()
                sources = [_row_to_source(r) for r in rows]
            elif clean_scope == "wechat":
                rows = conn.execute(
                    "SELECT * FROM sources WHERE enabled = 1 AND platform = 'wechat' ORDER BY created_at ASC"
                ).fetchall()
                sources = [_row_to_source(r) for r in rows]
            elif clean_scope.startswith("source:"):
                sid = clean_scope.split(":", 1)[1].strip()
                rows = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchall()
                sources = [_row_to_source(r) for r in rows]
            elif clean_scope == "selected":
                sources = []
            else:
                raise ValueError(f"不支持的同步范围: {clean_scope}")
        finally:
            conn.close()

        sync_opts = {
            "max_items": int(settings.get("sync_max_items") or DEFAULT_SETTINGS["sync_max_items"]),
            "max_age_days": int(
                settings.get("sync_max_age_days") or DEFAULT_SETTINGS["sync_max_age_days"]
            ),
            "fulltext_mode": str(
                settings.get("sync_blog_fulltext_mode") or DEFAULT_SETTINGS["sync_blog_fulltext_mode"]
            ),
        }
        return sources, sync_opts

    def _init_task_state(
        self,
        scope: str,
        sources: list[dict[str, Any]],
        source_ids: list[str] | None,
    ) -> tuple[str, str]:
        task_id = uuid.uuid4().hex[:12]
        started_at = now_local_str()
        self._cancel_event.clear()
        self._started_mono = time.monotonic()
        with self._state_lock:
            self._task_state = {
                "task_id": task_id,
                "running": True,
                "cancelling": False,
                "cancelled": False,
                "scope": scope,
                "source_ids": list(source_ids or [s["id"] for s in sources]),
                "started_at": started_at,
                "finished_at": "",
                "elapsed_ms": 0,
                "total": len(sources),
                "completed": 0,
                "ok_count": 0,
                "skipped_count": 0,
                "failed_count": 0,
                "cancelled_count": 0,
                "added_total": 0,
                "status": "running",
                "need_login": False,
                "error": "",
                "synced_at": "",
                "items": [_build_item_entry(s) for s in sources],
            }
        return task_id, started_at

    def _update_item(self, source_id: str, **fields: Any) -> None:
        with self._state_lock:
            for it in self._task_state["items"]:
                if it["source_id"] == source_id:
                    it.update(fields)
                    break

    def _recount_locked(self) -> None:
        items = self._task_state["items"]
        ok_cnt = sum(1 for it in items if it["status"] == "ok")
        skip_cnt = sum(1 for it in items if it["status"] == "skip")
        fail_cnt = sum(1 for it in items if it["status"] == "error")
        cancel_cnt = sum(1 for it in items if it["status"] == "cancelled")
        added = sum(int(it.get("added") or 0) for it in items)
        self._task_state["ok_count"] = ok_cnt
        self._task_state["skipped_count"] = skip_cnt
        self._task_state["failed_count"] = fail_cnt
        self._task_state["cancelled_count"] = cancel_cnt
        self._task_state["completed"] = ok_cnt + skip_cnt + fail_cnt + cancel_cnt
        self._task_state["added_total"] = added

    def _finish_item(self, source_id: str, **fields: Any) -> None:
        with self._state_lock:
            for it in self._task_state["items"]:
                if it["source_id"] == source_id:
                    it.update(fields)
                    break
            self._recount_locked()

    def get_status(self) -> dict[str, Any]:
        with self._state_lock:
            return _copy_snapshot(self._task_state, self._started_mono)

    def cancel_sync(self) -> dict[str, Any]:
        with self._state_lock:
            if self._task_state.get("running"):
                self._cancel_event.set()
                self._task_state["cancelling"] = True
            return _copy_snapshot(self._task_state, self._started_mono)

    def _record_source_error(self, source_id: str, err: str) -> None:
        with self._db_write_lock:
            conn = get_conn()
            try:
                conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", (err, source_id))
                conn.commit()
            finally:
                conn.close()

    def _run_non_wechat_source(
        self,
        source: dict[str, Any],
        sync_opts: dict[str, Any],
        xclient: XGuestClient | None,
        x_sem: threading.Semaphore | None,
    ) -> dict[str, Any]:
        sid = source["id"]
        plat = source["platform"]
        name = source["name"]

        if self._cancel_event.is_set():
            self._finish_item(sid, status="cancelled", detail="已取消", elapsed_ms=0, error="")
            return {
                "source_id": sid,
                "name": name,
                "platform": plat,
                "ok": False,
                "skipped": False,
                "cancelled": True,
                "fetched": 0,
                "added": 0,
                "elapsed_ms": 0,
                "error": "已取消",
            }

        t0 = time.monotonic()
        self._update_item(sid, status="running", detail="连接中…", error="")
        max_items = int(sync_opts["max_items"])
        max_age_days = int(sync_opts["max_age_days"])
        fulltext_mode = str(sync_opts["fulltext_mode"])

        try:
            if plat == "blog":
                conn = get_conn()
                try:
                    existing_urls = {
                        r["url"]
                        for r in conn.execute(
                            "SELECT url FROM articles WHERE source_id = ?", (sid,)
                        ).fetchall()
                    }
                finally:
                    conn.close()

                items, meta = fetch_rss_source_with_meta(
                    source,
                    existing_urls=existing_urls,
                    max_items=max_items,
                    max_age_days=max_age_days,
                    fulltext_mode=fulltext_mode,
                    cancel_event=self._cancel_event,
                    progress_cb=lambda msg: self._update_item(sid, detail=msg),
                )

                if self._cancel_event.is_set():
                    elapsed_ms = int((time.monotonic() - t0) * 1000)
                    self._finish_item(
                        sid,
                        status="cancelled",
                        detail="已取消",
                        elapsed_ms=elapsed_ms,
                        error="",
                    )
                    return {
                        "source_id": sid,
                        "name": name,
                        "platform": plat,
                        "ok": False,
                        "skipped": False,
                        "cancelled": True,
                        "fetched": 0,
                        "added": 0,
                        "elapsed_ms": elapsed_ms,
                        "error": "已取消",
                    }

                updated_cfg = dict(source.get("config") or {})
                if meta.get("etag"):
                    updated_cfg["etag"] = meta["etag"]
                if meta.get("last_modified"):
                    updated_cfg["last_modified"] = meta["last_modified"]
                if isinstance(meta.get("preferred_proxy"), bool):
                    updated_cfg["preferred_proxy"] = meta["preferred_proxy"]

                ts = now_local_str()
                if meta.get("not_modified"):
                    with self._db_write_lock:
                        conn = get_conn()
                        try:
                            conn.execute(
                                "UPDATE sources SET last_synced_at = ?, last_error = '', config_json = ? WHERE id = ?",
                                (ts, json.dumps(updated_cfg, ensure_ascii=False), sid),
                            )
                            conn.commit()
                        finally:
                            conn.close()
                    elapsed_ms = int((time.monotonic() - t0) * 1000)
                    self._finish_item(
                        sid,
                        status="skip",
                        detail="命中 304 未变更",
                        fetched=0,
                        added=0,
                        elapsed_ms=elapsed_ms,
                        error="",
                    )
                    return {
                        "source_id": sid,
                        "name": name,
                        "platform": plat,
                        "ok": True,
                        "skipped": True,
                        "fetched": 0,
                        "added": 0,
                        "elapsed_ms": elapsed_ms,
                        "error": "",
                    }

                with self._db_write_lock:
                    conn = get_conn()
                    try:
                        added = upsert_articles(conn, sid, plat, items)
                        conn.execute(
                            "UPDATE sources SET last_synced_at = ?, last_error = '', config_json = ? WHERE id = ?",
                            (ts, json.dumps(updated_cfg, ensure_ascii=False), sid),
                        )
                        conn.commit()
                    finally:
                        conn.close()

                elapsed_ms = int((time.monotonic() - t0) * 1000)
                filtered_old = int(meta.get("filtered_old") or 0)
                if added > 0:
                    detail = f"新增 {added} 条（共 {len(items)} 条）"
                elif items:
                    detail = f"无新内容（共 {len(items)} 条）"
                elif filtered_old > 0:
                    detail = f"时间窗口内无新内容（过滤 {filtered_old} 条旧文）"
                else:
                    detail = "当前无可用条目"
                self._finish_item(
                    sid,
                    status="ok",
                    detail=detail,
                    fetched=len(items),
                    added=added,
                    elapsed_ms=elapsed_ms,
                    error="",
                )
                return {
                    "source_id": sid,
                    "name": name,
                    "platform": plat,
                    "ok": True,
                    "skipped": False,
                    "fetched": len(items),
                    "added": added,
                    "elapsed_ms": elapsed_ms,
                    "error": "",
                }

            if plat == "x":
                username = (source["config"].get("username") or source["handle"] or name).lstrip("@").strip()
                self._update_item(sid, detail=f"拉取 @{username}…")
                if xclient is None:
                    raise RuntimeError("X 客户端未初始化")
                if x_sem is not None:
                    with x_sem:
                        if self._cancel_event.is_set():
                            elapsed_ms = int((time.monotonic() - t0) * 1000)
                            self._finish_item(
                                sid,
                                status="cancelled",
                                detail="已取消",
                                elapsed_ms=elapsed_ms,
                                error="",
                            )
                            return {
                                "source_id": sid,
                                "name": name,
                                "platform": plat,
                                "ok": False,
                                "skipped": False,
                                "cancelled": True,
                                "fetched": 0,
                                "added": 0,
                                "elapsed_ms": elapsed_ms,
                                "error": "已取消",
                            }
                        items = xclient.fetch_user(
                            username,
                            count=max_items,
                            max_age_days=max_age_days,
                        )
                else:
                    items = xclient.fetch_user(
                        username,
                        count=max_items,
                        max_age_days=max_age_days,
                    )
            elif plat == "threads":
                self._update_item(sid, detail="拉取 Threads 主页…")
                items = fetch_threads_source(
                    source,
                    max_items=max_items,
                    max_age_days=max_age_days,
                )
            elif plat == "reddit":
                self._update_item(sid, detail="拉取 Reddit RSS…")
                items = fetch_reddit_source(
                    source,
                    max_items=max_items,
                    max_age_days=max_age_days,
                )
            else:
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                self._finish_item(
                    sid,
                    status="skip",
                    detail="不支持自动同步",
                    elapsed_ms=elapsed_ms,
                    error="",
                )
                return {
                    "source_id": sid,
                    "name": name,
                    "platform": plat,
                    "ok": True,
                    "skipped": True,
                    "fetched": 0,
                    "added": 0,
                    "elapsed_ms": elapsed_ms,
                    "error": "",
                }

            if self._cancel_event.is_set():
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                self._finish_item(
                    sid,
                    status="cancelled",
                    detail="已取消",
                    elapsed_ms=elapsed_ms,
                    error="",
                )
                return {
                    "source_id": sid,
                    "name": name,
                    "platform": plat,
                    "ok": False,
                    "skipped": False,
                    "cancelled": True,
                    "fetched": 0,
                    "added": 0,
                    "elapsed_ms": elapsed_ms,
                    "error": "已取消",
                }

            ts = now_local_str()
            with self._db_write_lock:
                conn = get_conn()
                try:
                    added = upsert_articles(conn, sid, plat, items)
                    conn.execute(
                        "UPDATE sources SET last_synced_at = ?, last_error = '' WHERE id = ?",
                        (ts, sid),
                    )
                    conn.commit()
                finally:
                    conn.close()

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            if added > 0:
                detail = f"新增 {added} 条（共 {len(items)} 条）"
            elif items:
                detail = f"无新内容（共 {len(items)} 条）"
            else:
                detail = "时间窗口内无新内容"
            self._finish_item(
                sid,
                status="ok",
                detail=detail,
                fetched=len(items),
                added=added,
                elapsed_ms=elapsed_ms,
                error="",
            )
            return {
                "source_id": sid,
                "name": name,
                "platform": plat,
                "ok": True,
                "skipped": False,
                "fetched": len(items),
                "added": added,
                "elapsed_ms": elapsed_ms,
                "error": "",
            }
        except Exception as exc:
            err = str(exc)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            try:
                self._record_source_error(sid, err)
            except Exception:
                pass
            self._finish_item(
                sid,
                status="error",
                detail=err[:120] or "拉取失败",
                fetched=0,
                added=0,
                elapsed_ms=elapsed_ms,
                error=err,
            )
            return {
                "source_id": sid,
                "name": name,
                "platform": plat,
                "ok": False,
                "skipped": False,
                "fetched": 0,
                "added": 0,
                "elapsed_ms": elapsed_ms,
                "error": err,
            }

    def _execute_sync(
        self,
        scope: str,
        sources: list[dict[str, Any]],
        sync_opts: dict[str, Any],
        started_at: str,
    ) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        added_total = 0
        need_login = False
        overall_ok = True
        top_error = ""

        try:
            wx_sources = [s for s in sources if s["platform"] == "wechat"]
            non_wx_sources = [s for s in sources if s["platform"] in _NON_WECHAT_PLATFORMS]
            x_sources = [s for s in non_wx_sources if s["platform"] == "x"]

            # 1. Non-WeChat concurrent execution
            if non_wx_sources:
                xclient = XGuestClient() if x_sources else None
                x_sem = threading.Semaphore(3) if x_sources else None
                try:
                    if xclient is not None:
                        xclient.__enter__()
                    workers = max(1, min(4, len(non_wx_sources)))
                    result_map: dict[str, dict[str, Any]] = {}
                    with ThreadPoolExecutor(max_workers=workers) as pool:
                        futs = {
                            pool.submit(self._run_non_wechat_source, s, sync_opts, xclient, x_sem): s["id"]
                            for s in non_wx_sources
                        }
                        for fut in as_completed(futs):
                            sid = futs[fut]
                            res = fut.result()
                            result_map[sid] = res
                            added_total += int(res.get("added") or 0)
                    for s in non_wx_sources:
                        if s["id"] in result_map:
                            results.append(result_map[s["id"]])
                finally:
                    if xclient is not None:
                        xclient.__exit__(None, None, None)

            # 2. WeChat OAs via WeRead Web (strictly direct & manual)
            if wx_sources and not self._cancel_event.is_set():
                for s in wx_sources:
                    self._update_item(s["id"], status="running", detail="微信读书直连拉取…")
                t0_wx = time.monotonic()
                conn = get_conn()
                try:
                    existing_map = {
                        r["url"]: (
                            int(r["word_count"] or 0),
                            int(r["image_count"] or 0),
                            r["published_at"] or "",
                        )
                        for r in conn.execute(
                            "SELECT url, word_count, image_count, published_at FROM articles WHERE platform = 'wechat'"
                        ).fetchall()
                    }
                finally:
                    conn.close()

                wx_res = sync_wechat_sources(wx_sources, existing_map)
                wx_elapsed = int((time.monotonic() - t0_wx) * 1000)
                if not wx_res.get("ok"):
                    overall_ok = False
                    need_login = bool(wx_res.get("need_login"))
                    top_error = str(wx_res.get("error") or "微信读书同步失败")
                    for s in wx_sources:
                        self._finish_item(
                            s["id"],
                            status="error",
                            detail=top_error[:120],
                            elapsed_ms=wx_elapsed,
                            error=top_error,
                        )
                        results.append(
                            {
                                "source_id": s["id"],
                                "name": s["name"],
                                "platform": "wechat",
                                "ok": False,
                                "fetched": 0,
                                "added": 0,
                                "elapsed_ms": wx_elapsed,
                                "error": top_error,
                            }
                        )
                else:
                    per_src = wx_res.get("per_source") or {}
                    for s in wx_sources:
                        sid = s["id"]
                        info = per_src.get(sid) or {"ok": False, "error": "无响应", "items": [], "mode": ""}
                        items = info.get("items") or []
                        if info.get("ok"):
                            with self._db_write_lock:
                                conn = get_conn()
                                try:
                                    added = upsert_articles(conn, sid, "wechat", items)
                                    ts = now_local_str()
                                    conn.execute(
                                        "UPDATE sources SET last_synced_at = ?, last_error = ? WHERE id = ?",
                                        (ts, info.get("error") or "", sid),
                                    )
                                    conn.commit()
                                finally:
                                    conn.close()
                            added_total += added
                            detail = f"新增 {added} 条（共 {len(items)} 条）" if added > 0 else f"无新内容（共 {len(items)} 条）"
                            self._finish_item(
                                sid,
                                status="ok",
                                detail=detail,
                                fetched=len(items),
                                added=added,
                                elapsed_ms=wx_elapsed,
                                error=info.get("error") or "",
                            )
                            results.append(
                                {
                                    "source_id": sid,
                                    "name": s["name"],
                                    "platform": "wechat",
                                    "ok": True,
                                    "mode": info.get("mode", ""),
                                    "fetched": len(items),
                                    "added": added,
                                    "elapsed_ms": wx_elapsed,
                                    "error": info.get("error") or "",
                                }
                            )
                        else:
                            err = str(info.get("error") or "抓取失败")
                            self._record_source_error(sid, err)
                            self._finish_item(
                                sid,
                                status="error",
                                detail=err[:120],
                                fetched=0,
                                added=0,
                                elapsed_ms=wx_elapsed,
                                error=err,
                            )
                            results.append(
                                {
                                    "source_id": sid,
                                    "name": s["name"],
                                    "platform": "wechat",
                                    "ok": False,
                                    "mode": info.get("mode", ""),
                                    "fetched": 0,
                                    "added": 0,
                                    "elapsed_ms": wx_elapsed,
                                    "error": err,
                                }
                            )
            elif wx_sources and self._cancel_event.is_set():
                for s in wx_sources:
                    self._finish_item(s["id"], status="cancelled", detail="已取消", elapsed_ms=0, error="")
                    results.append(
                        {
                            "source_id": s["id"],
                            "name": s["name"],
                            "platform": "wechat",
                            "ok": False,
                            "cancelled": True,
                            "fetched": 0,
                            "added": 0,
                            "elapsed_ms": 0,
                            "error": "已取消",
                        }
                    )

            finished_at = now_local_str()
            elapsed_ms = max(
                0,
                int((time.monotonic() - (self._started_mono or time.monotonic())) * 1000),
            )
            cancelled = self._cancel_event.is_set()
            ok_any_non_wx = any(
                r.get("ok") and r.get("platform") in _NON_WECHAT_PLATFORMS for r in results
            )
            ok_any_wx = any(r.get("ok") and r.get("platform") == "wechat" for r in results)

            if not results:
                status = "cancelled" if cancelled else "ok"
            elif cancelled:
                status = "cancelled"
            elif overall_ok and all(r.get("ok") for r in results):
                status = "ok"
            elif any(r.get("ok") for r in results):
                status = "partial"
            else:
                status = "error"

            with self._db_write_lock:
                conn = get_conn()
                try:
                    if (
                        scope in ("non_wechat", "selected")
                        or (scope.startswith("source:") and bool(non_wx_sources))
                    ) and ok_any_non_wx:
                        set_setting(conn, "last_non_wechat_sync", finished_at)
                    if scope == "wechat" and overall_ok and ok_any_wx:
                        set_setting(conn, "last_wechat_sync", finished_at)
                    conn.execute(
                        """
                        INSERT INTO sync_logs (scope, started_at, finished_at, status, added_count, detail_json)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (scope, started_at, finished_at, status, added_total, json.dumps(results, ensure_ascii=False)),
                    )
                    conn.commit()
                finally:
                    conn.close()

            with self._state_lock:
                self._task_state["running"] = False
                self._task_state["cancelling"] = False
                self._task_state["cancelled"] = cancelled
                self._task_state["finished_at"] = finished_at
                self._task_state["synced_at"] = finished_at
                self._task_state["elapsed_ms"] = elapsed_ms
                self._task_state["status"] = status
                self._task_state["need_login"] = need_login
                self._task_state["error"] = top_error
                self._recount_locked()

            return {
                "ok": overall_ok and not cancelled,
                "busy": False,
                "cancelled": cancelled,
                "scope": scope,
                "status": status,
                "added_total": added_total,
                "need_login": need_login,
                "error": top_error,
                "synced_at": finished_at,
                "elapsed_ms": elapsed_ms,
                "results": results,
            }
        except Exception as exc:
            err = str(exc)
            finished_at = now_local_str()
            elapsed_ms = max(
                0,
                int((time.monotonic() - (self._started_mono or time.monotonic())) * 1000),
            )
            try:
                with self._db_write_lock:
                    conn = get_conn()
                    try:
                        conn.execute(
                            """
                            INSERT INTO sync_logs (scope, started_at, finished_at, status, added_count, detail_json)
                            VALUES (?, ?, ?, 'error', 0, ?)
                            """,
                            (scope, started_at, finished_at, json.dumps({"error": err}, ensure_ascii=False)),
                        )
                        conn.commit()
                    finally:
                        conn.close()
            except Exception:
                pass
            with self._state_lock:
                self._task_state["running"] = False
                self._task_state["cancelling"] = False
                self._task_state["finished_at"] = finished_at
                self._task_state["elapsed_ms"] = elapsed_ms
                self._task_state["status"] = "error"
                self._task_state["error"] = err
                self._recount_locked()
            return {
                "ok": False,
                "busy": False,
                "scope": scope,
                "status": "error",
                "added_total": 0,
                "need_login": False,
                "error": err,
                "elapsed_ms": elapsed_ms,
                "results": results,
            }

    def run_sync(
        self,
        scope: str = "non_wechat",
        source_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            return {
                "ok": False,
                "busy": True,
                "scope": scope,
                "added_total": 0,
                "need_login": False,
                "error": "正在执行另一项同步任务，请稍候",
                "results": [],
            }
        try:
            sources, sync_opts = self._load_plan(scope, source_ids)
            _, started_at = self._init_task_state(scope, sources, source_ids)
            return self._execute_sync(scope, sources, sync_opts, started_at)
        except Exception as exc:
            err = str(exc)
            with self._state_lock:
                self._task_state["running"] = False
                self._task_state["status"] = "error"
                self._task_state["error"] = err
            return {
                "ok": False,
                "busy": False,
                "scope": scope,
                "status": "error",
                "added_total": 0,
                "need_login": False,
                "error": err,
                "results": [],
            }
        finally:
            self._lock.release()

    def start_sync_async(
        self,
        scope: str = "non_wechat",
        source_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            snap = self.get_status()
            snap["ok"] = False
            snap["busy"] = True
            snap["error"] = "正在执行另一项同步任务，请稍候"
            return snap
        try:
            sources, sync_opts = self._load_plan(scope, source_ids)
            _, started_at = self._init_task_state(scope, sources, source_ids)
            snap = self.get_status()
            snap["ok"] = True
            snap["busy"] = False
        except Exception as exc:
            self._lock.release()
            return {
                "ok": False,
                "busy": False,
                "scope": scope,
                "status": "error",
                "error": str(exc),
                "running": False,
                "items": [],
            }

        def _worker() -> None:
            try:
                self._execute_sync(scope, sources, sync_opts, started_at)
            finally:
                self._lock.release()

        thread = threading.Thread(target=_worker, name="lookbusy-sync", daemon=True)
        thread.start()
        return snap


sync_service = SyncService()

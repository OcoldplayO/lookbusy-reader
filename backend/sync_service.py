"""Thread-safe sync orchestrator separating non-WeChat and manual WeChat sync flows."""

from __future__ import annotations

import json
import threading
from typing import Any

from backend.config import now_local_str
from backend.db import get_conn, set_setting
from backend.fetchers.base import upsert_articles
from backend.fetchers.reddit import fetch_reddit_source
from backend.fetchers.rss import fetch_rss_source
from backend.fetchers.threads import fetch_threads_source
from backend.fetchers.wechat_weread import sync_wechat_sources
from backend.fetchers.x_guest import XGuestClient


class SyncService:
    def __init__(self) -> None:
        self._lock = threading.Lock()

    def run_sync(self, scope: str = "non_wechat") -> dict[str, Any]:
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
        started_at = now_local_str()
        conn = get_conn()
        results: list[dict[str, Any]] = []
        added_total = 0
        need_login = False
        overall_ok = True
        top_error = ""

        try:
            if scope == "non_wechat":
                rows = conn.execute(
                    "SELECT * FROM sources WHERE enabled = 1 AND platform IN ('blog', 'x', 'threads', 'reddit') ORDER BY created_at ASC"
                ).fetchall()
            elif scope == "wechat":
                rows = conn.execute(
                    "SELECT * FROM sources WHERE enabled = 1 AND platform = 'wechat' ORDER BY created_at ASC"
                ).fetchall()
            elif scope.startswith("source:"):
                sid = scope.split(":", 1)[1].strip()
                rows = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchall()
            else:
                raise ValueError(f"不支持的同步范围: {scope}")

            sources: list[dict[str, Any]] = []
            for r in rows:
                cfg = {}
                try:
                    cfg = json.loads(r["config_json"] or "{}")
                except ValueError:
                    cfg = {}
                sources.append(
                    {
                        "id": r["id"],
                        "platform": r["platform"],
                        "name": r["name"],
                        "handle": r["handle"],
                        "url": r["url"],
                        "config": cfg,
                    }
                )

            # Separate WeChat vs non-WeChat
            wx_sources = [s for s in sources if s["platform"] == "wechat"]
            x_sources = [s for s in sources if s["platform"] == "x"]
            other_sources = [s for s in sources if s["platform"] in ("blog", "threads", "reddit")]

            # 1. Blogs / Threads / Reddit
            for s in other_sources:
                sid = s["id"]
                plat = s["platform"]
                try:
                    existing_urls = {
                        r["url"]
                        for r in conn.execute("SELECT url FROM articles WHERE source_id = ?", (sid,)).fetchall()
                    }
                    if plat == "blog":
                        items = fetch_rss_source(s, existing_urls=existing_urls)
                    elif plat == "threads":
                        items = fetch_threads_source(s)
                    elif plat == "reddit":
                        items = fetch_reddit_source(s)
                    else:
                        continue
                    added = upsert_articles(conn, sid, plat, items)
                    added_total += added
                    ts = now_local_str()
                    conn.execute(
                        "UPDATE sources SET last_synced_at = ?, last_error = '' WHERE id = ?",
                        (ts, sid),
                    )
                    conn.commit()
                    results.append(
                        {"source_id": sid, "name": s["name"], "platform": plat, "ok": True, "fetched": len(items), "added": added, "error": ""}
                    )
                except Exception as exc:
                    err = str(exc)
                    conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", (err, sid))
                    conn.commit()
                    results.append(
                        {"source_id": sid, "name": s["name"], "platform": plat, "ok": False, "fetched": 0, "added": 0, "error": err}
                    )

            # 2. X accounts (share single Guest token across batch)
            if x_sources:
                with XGuestClient() as xclient:
                    for s in x_sources:
                        sid = s["id"]
                        username = (s["config"].get("username") or s["handle"] or s["name"]).lstrip("@").strip()
                        try:
                            items = xclient.fetch_user(username, count=20)
                            added = upsert_articles(conn, sid, "x", items)
                            added_total += added
                            ts = now_local_str()
                            conn.execute(
                                "UPDATE sources SET last_synced_at = ?, last_error = '' WHERE id = ?",
                                (ts, sid),
                            )
                            conn.commit()
                            results.append(
                                {"source_id": sid, "name": s["name"], "platform": "x", "ok": True, "fetched": len(items), "added": added, "error": ""}
                            )
                        except Exception as exc:
                            err = str(exc)
                            conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", (err, sid))
                            conn.commit()
                            results.append(
                                {"source_id": sid, "name": s["name"], "platform": "x", "ok": False, "fetched": 0, "added": 0, "error": err}
                            )

            # 3. WeChat OAs via WeRead Web (strictly direct)
            if wx_sources:
                existing_map = {
                    r["url"]: (int(r["word_count"] or 0), int(r["image_count"] or 0), r["published_at"] or "")
                    for r in conn.execute(
                        "SELECT url, word_count, image_count, published_at FROM articles WHERE platform = 'wechat'"
                    ).fetchall()
                }
                wx_res = sync_wechat_sources(wx_sources, existing_map)
                if not wx_res.get("ok"):
                    overall_ok = False
                    need_login = bool(wx_res.get("need_login"))
                    top_error = str(wx_res.get("error") or "微信读书同步失败")
                else:
                    per_src = wx_res.get("per_source") or {}
                    for s in wx_sources:
                        sid = s["id"]
                        info = per_src.get(sid) or {"ok": False, "error": "无响应", "items": [], "mode": ""}
                        items = info.get("items") or []
                        if info.get("ok"):
                            added = upsert_articles(conn, sid, "wechat", items)
                            added_total += added
                            ts = now_local_str()
                            conn.execute(
                                "UPDATE sources SET last_synced_at = ?, last_error = ? WHERE id = ?",
                                (ts, info.get("error") or "", sid),
                            )
                            conn.commit()
                            results.append(
                                {
                                    "source_id": sid,
                                    "name": s["name"],
                                    "platform": "wechat",
                                    "ok": True,
                                    "mode": info.get("mode", ""),
                                    "fetched": len(items),
                                    "added": added,
                                    "error": info.get("error") or "",
                                }
                            )
                        else:
                            err = info.get("error") or "抓取失败"
                            conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", (err, sid))
                            conn.commit()
                            results.append(
                                {
                                    "source_id": sid,
                                    "name": s["name"],
                                    "platform": "wechat",
                                    "ok": False,
                                    "mode": info.get("mode", ""),
                                    "fetched": 0,
                                    "added": 0,
                                    "error": err,
                                }
                            )

            finished_at = now_local_str()
            if scope == "non_wechat" and any(r["ok"] for r in results):
                set_setting(conn, "last_non_wechat_sync", finished_at)
            if scope == "wechat" and overall_ok and any(r["ok"] for r in results):
                set_setting(conn, "last_wechat_sync", finished_at)

            status = "ok" if overall_ok and all(r["ok"] for r in results) else ("partial" if any(r["ok"] for r in results) else "error")
            conn.execute(
                """
                INSERT INTO sync_logs (scope, started_at, finished_at, status, added_count, detail_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (scope, started_at, finished_at, status, added_total, json.dumps(results, ensure_ascii=False)),
            )
            conn.commit()

            return {
                "ok": overall_ok,
                "busy": False,
                "scope": scope,
                "status": status,
                "added_total": added_total,
                "need_login": need_login,
                "error": top_error,
                "synced_at": finished_at,
                "results": results,
            }
        except Exception as exc:
            finished_at = now_local_str()
            conn.execute(
                """
                INSERT INTO sync_logs (scope, started_at, finished_at, status, added_count, detail_json)
                VALUES (?, ?, ?, 'error', 0, ?)
                """,
                (scope, started_at, finished_at, json.dumps({"error": str(exc)}, ensure_ascii=False)),
            )
            conn.commit()
            return {
                "ok": False,
                "busy": False,
                "scope": scope,
                "status": "error",
                "added_total": 0,
                "need_login": False,
                "error": str(exc),
                "results": results,
            }
        finally:
            conn.close()
            self._lock.release()


sync_service = SyncService()

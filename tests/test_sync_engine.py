from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import config as cfg
from backend.db import get_conn, init_db, seed_default_data
from backend.fetchers import rss as rss_mod
from backend.fetchers import x_guest as x_mod
from backend.fetchers.base import build_article, is_article_within_age
from backend.main import app
from backend.sync_service import SyncService


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "DB_PATH", tmp_path / "sync_test.db")
    monkeypatch.setattr(cfg, "SECRETS_DIR", tmp_path / ".secrets")
    monkeypatch.setattr(cfg, "WEREAD_SESSION_PATH", tmp_path / ".secrets" / "weread_session.json")
    monkeypatch.setattr(cfg, "MP_SESSION_PATH", tmp_path / ".secrets" / "wx_mp_session.json")
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", tmp_path / "missing_local.json")
    monkeypatch.delenv("LOOKBUSY_SOURCES_FILE", raising=False)
    monkeypatch.delenv("WORKFEED_SOURCES_FILE", raising=False)

    with TestClient(app) as c:
        yield c


def _insert_source(
    src_id: str,
    platform: str,
    name: str,
    url: str = "",
    handle: str = "",
    config: dict[str, Any] | None = None,
    enabled: bool = True,
) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sources (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
            VALUES (?, ?, ?, ?, ?, 'test@digest.local', ?, ?, ?, '2026-12-01 10:00:00')
            """,
            (
                src_id,
                platform,
                name,
                f"Alias {name}",
                handle,
                url,
                json.dumps(config or {}, ensure_ascii=False),
                1 if enabled else 0,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _make_rss_xml(entries: list[tuple[str, str, datetime, str]]) -> bytes:
    items_xml = []
    for title, link, dt, body in entries:
        pub = dt.astimezone(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
        items_xml.append(
            f"""
            <item>
              <title>{title}</title>
              <link>{link}</link>
              <guid>{link}</guid>
              <pubDate>{pub}</pubDate>
              <description>{body}</description>
            </item>
            """
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel><title>Demo Feed</title>'
        '<link>https://example.com/</link><description>Test</description>'
        + "".join(items_xml)
        + "</channel></rss>"
    ).encode("utf-8")


def test_sync_settings_validation_and_persistence(isolated_client: TestClient) -> None:
    s0 = isolated_client.get("/api/settings").json()
    assert s0["sync_max_items"] == "10"
    assert s0["sync_max_age_days"] == "30"
    assert s0["sync_blog_fulltext_mode"] == "smart"
    assert s0["auto_sync_interval_min"] == "0"
    assert s0["auto_sync_on_startup"] == "false"

    p = isolated_client.patch(
        "/api/settings",
        json={
            "sync_max_items": 15,
            "sync_max_age_days": "7",
            "sync_blog_fulltext_mode": "RSS_ONLY",
            "auto_sync_interval_min": 60,
            "auto_sync_on_startup": True,
        },
    )
    assert p.status_code == 200
    body = p.json()
    assert body["sync_max_items"] == "15"
    assert body["sync_max_age_days"] == "7"
    assert body["sync_blog_fulltext_mode"] == "rss_only"
    assert body["auto_sync_interval_min"] == "60"
    assert body["auto_sync_on_startup"] == "true"

    # Invalid inputs must return HTTP 400
    assert isolated_client.patch("/api/settings", json={"sync_max_items": 0}).status_code == 400
    assert isolated_client.patch("/api/settings", json={"sync_max_items": 500}).status_code == 400
    assert isolated_client.patch("/api/settings", json={"sync_max_items": True}).status_code == 400
    assert isolated_client.patch("/api/settings", json={"sync_max_age_days": -1}).status_code == 400
    assert isolated_client.patch("/api/settings", json={"sync_blog_fulltext_mode": "turbo"}).status_code == 400
    assert isolated_client.patch("/api/settings", json={"auto_sync_interval_min": 2}).status_code == 400


def test_is_article_within_age_boundaries() -> None:
    ref = datetime(2026, 12, 29, 12, 0, 0)
    assert is_article_within_age("2026-12-20 12:00:00", 10, now=ref) is True
    assert is_article_within_age("2026-12-19 12:00:00", 10, now=ref) is True
    assert is_article_within_age("2026-12-19 11:59:59", 10, now=ref) is False
    # Unlimited window, empty date, and unparseable date all fail-open
    assert is_article_within_age("2020-01-01 00:00:00", 0, now=ref) is True
    assert is_article_within_age("", 7, now=ref) is True
    assert is_article_within_age("not-a-date", 7, now=ref) is True
    assert is_article_within_age("2026-12-25T10:00:00Z", 7, now=ref) is True


def test_rss_conditional_304_and_fulltext_modes(monkeypatch) -> None:
    now = datetime.now(timezone.utc)
    recent_xml = _make_rss_xml(
        [
            ("New Post", "https://example.com/new", now - timedelta(days=1), "short summary"),
            ("Old Post", "https://example.com/old", now - timedelta(days=60), "old summary"),
        ]
    )
    calls: list[tuple[str, dict[str, str] | None]] = []

    def fake_get(url: str, *, timeout: float = 18.0, extra_headers=None, preferred_proxy=None):
        calls.append((url, extra_headers))
        if url.endswith("/feed.xml"):
            if extra_headers and extra_headers.get("If-None-Match") == '"v1"':
                return {
                    "status_code": 304,
                    "content": b"",
                    "text": "",
                    "url": url,
                    "headers": {"ETag": '"v1"', "Last-Modified": "Mon, 28 Dec 2026 00:00:00 GMT"},
                    "used_proxy": False,
                }
            return {
                "status_code": 200,
                "content": recent_xml,
                "text": recent_xml.decode("utf-8"),
                "url": url,
                "headers": {"ETag": '"v2"', "Last-Modified": "Tue, 29 Dec 2026 00:00:00 GMT"},
                "used_proxy": False,
            }
        # Article full-text page
        html = "<html><body><article><p>" + ("Full content word " * 40) + "</p></article></body></html>"
        return {
            "status_code": 200,
            "content": html.encode("utf-8"),
            "text": html,
            "url": url,
            "headers": {},
            "used_proxy": False,
        }

    monkeypatch.setattr(rss_mod, "_http_get_detailed", fake_get)

    src = {
        "id": "blog_1",
        "name": "Demo Blog",
        "url": "https://example.com/",
        "config": {
            "rss_url": "https://example.com/feed.xml",
            "etag": '"v1"',
            "last_modified": "Mon, 28 Dec 2026 00:00:00 GMT",
        },
    }

    # 1. With existing_urls + smart mode -> sends conditional headers -> 304 skip
    items_304, meta_304 = rss_mod.fetch_rss_source_with_meta(
        src,
        existing_urls={"https://example.com/new"},
        max_items=10,
        max_age_days=30,
        fulltext_mode="smart",
    )
    assert items_304 == []
    assert meta_304["not_modified"] is True
    assert calls[-1][1] is not None and calls[-1][1]["If-None-Match"] == '"v1"'

    # 2. Empty existing_urls -> MUST NOT send If-None-Match (avoids stuck 304)
    calls.clear()
    items_fresh, meta_fresh = rss_mod.fetch_rss_source_with_meta(
        src,
        existing_urls=set(),
        max_items=10,
        max_age_days=30,
        fulltext_mode="rss_only",
    )
    assert meta_fresh["not_modified"] is False
    assert meta_fresh["etag"] == '"v2"'
    assert meta_fresh["filtered_old"] == 1
    assert len(items_fresh) == 1
    assert items_fresh[0].url == "https://example.com/new"
    # rss_only mode skips HTML full-text fetch entirely
    assert len(calls) == 1
    assert calls[0][1] is None

    # 3. Smart mode backfills short inline summary for unseen recent articles only (old post skipped before fetch)
    calls.clear()
    items_smart, meta_smart = rss_mod.fetch_rss_source_with_meta(
        src,
        existing_urls=set(),
        max_items=10,
        max_age_days=30,
        fulltext_mode="smart",
    )
    assert len(items_smart) == 1
    assert meta_smart["fulltext_fetched"] == 1
    assert any(url == "https://example.com/new" for url, _ in calls)
    assert not any(url == "https://example.com/old" for url, _ in calls)

    # 4. Always mode skips conditional headers even when existing_urls is non-empty
    calls.clear()
    _, meta_always = rss_mod.fetch_rss_source_with_meta(
        src,
        existing_urls={"https://example.com/existing"},
        max_items=10,
        max_age_days=30,
        fulltext_mode="always",
    )
    assert meta_always["not_modified"] is False
    assert calls[0][1] is None


def test_x_guest_cache_and_age_window(monkeypatch) -> None:
    x_mod.clear_x_guest_cache()
    counters = {"ids": 0, "activate": 0, "user": 0, "timeline": 0}

    old_date = (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%a %b %d %H:%M:%S +0000 %Y")

    class FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]):
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get(self, url: str, **kwargs):
            if "API.json" in url:
                counters["ids"] += 1
                return FakeResp(
                    200,
                    {"graphql": {"UserByScreenName": {"queryId": "qid_user_1"}}},
                )
            if "UserByScreenName" in url:
                counters["user"] += 1
                return FakeResp(200, {"data": {"user": {"result": {"rest_id": "42"}}}})
            counters["timeline"] += 1
            return FakeResp(
                200,
                {
                    "data": {
                        "user": {
                            "result": {
                                "timeline": {
                                    "timeline": {
                                        "instructions": [
                                            {
                                                "type": "TimelineAddEntries",
                                                "entries": [
                                                    {
                                                        "content": {
                                                            "itemContent": {
                                                                "tweet_results": {
                                                                    "result": {
                                                                        "rest_id": "1001",
                                                                        "core": {
                                                                            "user_results": {
                                                                                "result": {
                                                                                    "legacy": {"screen_name": "demo"}
                                                                                }
                                                                            }
                                                                        },
                                                                        "legacy": {
                                                                            "full_text": "Old post outside window",
                                                                            "created_at": old_date,
                                                                        },
                                                                    }
                                                                }
                                                            }
                                                        }
                                                    }
                                                ],
                                            }
                                        ]
                                    }
                                }
                            }
                        }
                    }
                },
            )

        def post(self, url: str, **kwargs):
            counters["activate"] += 1
            return FakeResp(200, {"guest_token": "tok_123"})

    monkeypatch.setattr(x_mod, "make_http_client", lambda **kwargs: FakeClient())

    with x_mod.XGuestClient() as xc:
        # All tweets older than 7 days -> returns [] cleanly (no extraction error)
        res1 = xc.fetch_user("demo", count=5, max_age_days=7)
        assert res1 == []
        # Unlimited window -> returns the tweet
        res2 = xc.fetch_user("demo", count=5, max_age_days=0)
        assert len(res2) == 1

    # Query IDs and guest token fetched only once across both calls
    assert counters["ids"] == 1
    assert counters["activate"] == 1
    x_mod.clear_x_guest_cache()


def test_async_sync_lifecycle_concurrency_retry_and_cancel(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_file = tmp_path / "orch.db"
    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "DB_PATH", db_file)
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", tmp_path / "missing.json")
    init_db(db_file)
    seed_default_data(db_file)

    _insert_source("b1", "blog", "Blog One", url="https://example.com/1", config={"rss_url": "https://example.com/1/rss.xml"})
    _insert_source("b2", "blog", "Blog Two", url="https://example.com/2", config={"rss_url": "https://example.com/2/rss.xml"})
    _insert_source("b3", "blog", "Blog Fail", url="https://example.com/3", config={"rss_url": "https://example.com/3/rss.xml"})
    _insert_source("w1", "wechat", "WeChat OA", handle="MP_WXS_TEST")

    # Disable unrelated demo blog from example seed so exact counts are deterministic
    conn = get_conn(db_file)
    try:
        conn.execute("UPDATE sources SET enabled = 0 WHERE id NOT IN ('b1', 'b2', 'b3', 'w1')")
        conn.commit()
    finally:
        conn.close()

    import backend.sync_service as ss_mod

    state = {"fail_b3": True, "barrier": threading.Barrier(2, timeout=2.0)}

    def fake_rss(source, existing_urls, max_items=15, **kwargs):
        sid = source["id"]
        if sid in ("b1", "b2"):
            # Proves b1 and b2 run concurrently in the thread pool!
            try:
                state["barrier"].wait()
            except threading.BrokenBarrierError:
                pass
        if sid == "b2":
            return [], {
                "not_modified": True,
                "etag": '"etag_b2"',
                "last_modified": "Tue, 29 Dec 2026 00:00:00 GMT",
                "preferred_proxy": False,
                "filtered_old": 0,
            }
        if sid == "b3" and state["fail_b3"]:
            raise RuntimeError("模拟超时")
        art = build_article(
            url=f"https://example.com/{sid}/post-1",
            title=f"Post from {sid}",
            author=source["name"],
            content_text="Concurrent sync test article content.",
            published_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        return [art], {
            "not_modified": False,
            "etag": f'"etag_{sid}"',
            "last_modified": "Tue, 29 Dec 2026 00:00:00 GMT",
            "preferred_proxy": True,
            "filtered_old": 0,
        }

    monkeypatch.setattr(ss_mod, "fetch_rss_source_with_meta", fake_rss)

    svc = SyncService()
    start = svc.start_sync_async(scope="non_wechat")
    assert start["running"] is True
    assert start["total"] == 3

    # Wait for completion
    deadline = time.monotonic() + 5.0
    st = start
    while st["running"] and time.monotonic() < deadline:
        time.sleep(0.05)
        st = svc.get_status()

    assert st["running"] is False
    assert st["status"] == "partial"
    assert st["ok_count"] == 1
    assert st["skipped_count"] == 1
    assert st["failed_count"] == 1
    assert st["added_total"] == 1

    # Verify ETag persisted into sources.config_json
    conn = get_conn(db_file)
    try:
        cfg_b1 = json.loads(
            conn.execute("SELECT config_json FROM sources WHERE id = 'b1'").fetchone()["config_json"]
        )
        assert cfg_b1["etag"] == '"etag_b1"'
        assert cfg_b1["preferred_proxy"] is True
    finally:
        conn.close()

    # Retry only failed source (and confirm WeChat is excluded when scope='non_wechat')
    state["fail_b3"] = False
    retry = svc.run_sync(scope="non_wechat", source_ids=["b3", "w1"])
    assert retry["ok"] is True
    assert retry["status"] == "ok"
    assert [r["source_id"] for r in retry["results"]] == ["b3"]
    assert retry["added_total"] == 1


def test_api_sync_start_status_and_cancel(isolated_client: TestClient, monkeypatch) -> None:
    _insert_source("b_slow", "blog", "Slow Blog", url="https://example.com/slow", config={"rss_url": "https://example.com/slow.xml"})
    import backend.sync_service as ss_mod

    started_evt = threading.Event()

    def slow_rss(source, existing_urls, max_items=15, cancel_event=None, **kwargs):
        started_evt.set()
        for _ in range(40):
            if cancel_event and cancel_event.is_set():
                return [], {"not_modified": False, "filtered_old": 0}
            time.sleep(0.05)
        return [], {"not_modified": False, "filtered_old": 0}

    monkeypatch.setattr(ss_mod, "fetch_rss_source_with_meta", slow_rss)

    r_start = isolated_client.post("/api/sync/start", json={"scope": "source:b_slow"})
    assert r_start.status_code == 200
    assert r_start.json()["running"] is True
    assert started_evt.wait(timeout=2.0)

    r_cancel = isolated_client.post("/api/sync/cancel")
    assert r_cancel.status_code == 200
    assert r_cancel.json()["cancelling"] is True

    deadline = time.monotonic() + 3.0
    st = r_cancel.json()
    while st["running"] and time.monotonic() < deadline:
        time.sleep(0.05)
        st = isolated_client.get("/api/sync/status").json()

    assert st["running"] is False
    assert st["status"] == "cancelled"
    assert st["cancelled_count"] == 1

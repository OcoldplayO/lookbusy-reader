from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import config as cfg
from backend import main as main_mod
from backend.source_importer import (
    detect_platform_and_target,
    parse_batch_lines,
    parse_json_sources_text,
    parse_opml_text,
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "DB_PATH", tmp_path / "import_test.db")
    monkeypatch.setattr(cfg, "SECRETS_DIR", tmp_path / ".secrets")
    monkeypatch.setattr(cfg, "WEREAD_SESSION_PATH", tmp_path / ".secrets" / "weread_session.json")
    monkeypatch.setattr(cfg, "MP_SESSION_PATH", tmp_path / ".secrets" / "wx_mp_session.json")
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", tmp_path / "missing_local.json")
    monkeypatch.delenv("LOOKBUSY_SOURCES_FILE", raising=False)
    monkeypatch.delenv("WORKFEED_SOURCES_FILE", raising=False)

    with TestClient(main_mod.app) as c:
        yield c


def test_auto_detection_all_platforms() -> None:
    assert detect_platform_and_target("https://example.org/blog") == ("blog", "https://example.org/blog")
    assert detect_platform_and_target("example.org") == ("blog", "example.org")
    assert detect_platform_and_target("https://x.com/sample_user") == ("x", "https://x.com/sample_user")
    assert detect_platform_and_target("@sample_user") == ("x", "@sample_user")
    assert detect_platform_and_target("https://www.threads.com/@sample.threads") == (
        "threads",
        "https://www.threads.com/@sample.threads",
    )
    assert detect_platform_and_target("threads:@sample.threads") == ("threads", "@sample.threads")
    assert detect_platform_and_target("https://www.reddit.com/r/python") == (
        "reddit",
        "https://www.reddit.com/r/python",
    )
    assert detect_platform_and_target("r/rust") == ("reddit", "r/rust")
    assert detect_platform_and_target("https://mp.weixin.qq.com/s/demo123") == (
        "wechat",
        "https://mp.weixin.qq.com/s/demo123",
    )
    assert detect_platform_and_target("MP_WXS_1234567890") == ("wechat", "MP_WXS_1234567890")

    with pytest.raises(ValueError):
        detect_platform_and_target("not a url or handle")


def test_parse_batch_lines_mixed_formats() -> None:
    raw = """
    # comment line
    // another comment

    https://example.org/
    @alpha_dev | 工程观察
    MP_WXS_1234567890 ｜ 示例公众号 ｜ 每周简报
    """
    parsed = parse_batch_lines(raw)
    assert len(parsed) == 3
    assert parsed[0]["input"] == "https://example.org/"
    assert parsed[0]["name"] == ""
    assert parsed[0]["alias"] == ""
    assert parsed[1]["input"] == "@alpha_dev"
    assert parsed[1]["name"] == ""
    assert parsed[1]["alias"] == "工程观察"
    assert parsed[2]["input"] == "MP_WXS_1234567890"
    assert parsed[2]["name"] == "示例公众号"
    assert parsed[2]["alias"] == "每周简报"


def test_single_source_auto_add_validation_and_dedup(client: TestClient, monkeypatch) -> None:
    def fake_discover_meta(url: str) -> tuple[str, str, str]:
        if "unreachable.invalid" in url:
            raise RuntimeError("连接超时")
        if "norss.example" in url:
            return "", "No RSS Page", url
        return "https://good.example/feed.xml", "Good Example Feed", "https://good.example/"

    def fake_fetch_wx(url: str) -> dict:
        return {"book_id": "MP_WXS_9988776655", "author": "Demo公众号", "error": ""}

    monkeypatch.setattr(main_mod, "discover_rss_with_meta", fake_discover_meta)
    monkeypatch.setattr(main_mod, "fetch_single_wechat_article", fake_fetch_wx)
    monkeypatch.setattr(main_mod, "probe_x_account", lambda _u: "")
    monkeypatch.setattr(main_mod, "probe_reddit_rss", lambda _u: "r/python")
    monkeypatch.setattr(main_mod, "probe_threads_account", lambda _u: "")

    # Invalid unrecognized string -> 400
    bad = client.post("/api/sources", json={"url": "plain words without url"})
    assert bad.status_code == 400

    # Unreachable blog -> 400
    unreach = client.post("/api/sources", json={"url": "https://unreachable.invalid/"})
    assert unreach.status_code == 400
    assert "无法访问" in unreach.json()["detail"]

    # Reachable blog without RSS -> 400
    norss = client.post("/api/sources", json={"url": "https://norss.example/"})
    assert norss.status_code == 400
    assert "RSS" in norss.json()["detail"]

    # Valid blog auto-detects platform and uses discovered feed title
    ok_blog = client.post("/api/sources", json={"url": "https://good.example/"})
    assert ok_blog.status_code == 200
    bdata = ok_blog.json()
    assert bdata["platform"] == "blog"
    assert bdata["name"] == "Good Example Feed"
    assert bdata["config"]["rss_url"] == "https://good.example/feed.xml"

    # Duplicate blog -> 409
    dup_blog = client.post("/api/sources", json={"url": "https://www.good.example"})
    assert dup_blog.status_code == 409
    assert "Good Example Feed" in dup_blog.json()["detail"]

    # WeChat article link auto-extracts book_id & author
    ok_wx = client.post("/api/sources", json={"url": "https://mp.weixin.qq.com/s/sample123"})
    assert ok_wx.status_code == 200
    assert ok_wx.json()["platform"] == "wechat"
    assert ok_wx.json()["name"] == "Demo公众号"
    assert ok_wx.json()["config"]["book_id"] == "MP_WXS_9988776655"

    # Duplicate by MP_WXS_* -> 409
    dup_wx = client.post("/api/sources", json={"url": "MP_WXS_9988776655"})
    assert dup_wx.status_code == 409

    # X, Reddit, Threads auto-detect
    ok_x = client.post("/api/sources", json={"url": "@demo_user_1"})
    assert ok_x.status_code == 200 and ok_x.json()["platform"] == "x"
    assert client.post("/api/sources", json={"url": "https://x.com/DEMO_USER_1"}).status_code == 409

    ok_rd = client.post("/api/sources", json={"url": "r/demo_sub"})
    assert ok_rd.status_code == 200 and ok_rd.json()["platform"] == "reddit"

    ok_th = client.post("/api/sources", json={"url": "threads:@demo_threads"})
    assert ok_th.status_code == 200 and ok_th.json()["platform"] == "threads"


def test_batch_create_partial_success_dedup_and_soft_warning(
    client: TestClient, monkeypatch
) -> None:
    def fake_discover_meta(url: str) -> tuple[str, str, str]:
        if "broken.example" in url:
            return "", "Broken", url
        if "blog-a.example" in url:
            return "https://blog-a.example/rss.xml", "Blog A", "https://blog-a.example/"
        return "https://blog-b.example/rss.xml", "Blog B", "https://blog-b.example/"

    def fake_probe_x(username: str) -> str:
        if username == "missing_x":
            raise ValueError("未找到 X 账号 @missing_x")
        if username == "flaky_x":
            return "暂未能在线核验（将待首次刷新验证）"
        return ""

    monkeypatch.setattr(main_mod, "discover_rss_with_meta", fake_discover_meta)
    monkeypatch.setattr(main_mod, "probe_x_account", fake_probe_x)
    monkeypatch.setattr(main_mod, "probe_threads_account", lambda _u: "")
    monkeypatch.setattr(main_mod, "probe_reddit_rss", lambda _u: "r/test")

    # Seed one source to test DB duplicate skip
    seed_resp = client.post("/api/sources", json={"url": "https://blog-a.example/"})
    assert seed_resp.status_code == 200

    batch_text = "\n".join(
        [
            "# mixed batch",
            "https://blog-a.example/",  # DB duplicate -> skipped
            "https://blog-b.example/ | 博客B周报",  # added
            "https://blog-b.example/",  # in-batch duplicate -> skipped
            "https://broken.example/",  # no RSS -> failed
            "@flaky_x | 观察号",  # added with soft warning
            "@missing_x",  # explicit not-found -> failed
            "MP_WXS_1234567890 | 测试号 | 测试周报",  # added
            "not_valid_at_all",  # unrecognized -> failed
        ]
    )
    resp = client.post("/api/sources/batch", json={"text": batch_text, "verify": True})
    assert resp.status_code == 200
    report = resp.json()
    assert report["total"] == 8
    assert report["added"] == 3
    assert report["skipped"] == 2
    assert report["failed"] == 3

    by_raw = {item["raw"]: item for item in report["items"]}
    assert by_raw["https://blog-a.example/"]["status"] == "skipped"
    assert by_raw["https://blog-b.example/ | 博客B周报"]["status"] == "added"
    assert by_raw["https://blog-b.example/"]["status"] == "skipped"
    assert by_raw["https://broken.example/"]["status"] == "failed"
    assert by_raw["@flaky_x | 观察号"]["status"] == "added"
    assert "待首次刷新" in by_raw["@flaky_x | 观察号"]["warning"]
    assert by_raw["@missing_x"]["status"] == "failed"
    assert by_raw["MP_WXS_1234567890 | 测试号 | 测试周报"]["status"] == "added"
    assert by_raw["not_valid_at_all"]["status"] == "failed"


def test_opml_import_and_malformed_handling(client: TestClient) -> None:
    opml = """<?xml version="1.0" encoding="UTF-8"?>
    <opml version="2.0">
      <head><title>Export</title></head>
      <body>
        <outline text="Blogs" title="Blogs">
          <outline text="Demo Feed One" title="Demo Feed One" type="rss"
                   xmlUrl="https://one.example/feed.xml" htmlUrl="https://one.example/" />
          <outline text="Demo Feed One Dup" title="Demo Feed One Dup" type="rss"
                   xmlUrl="https://one.example/feed.xml" htmlUrl="https://one.example/" />
          <outline text="Demo Feed Two" title="Demo Feed Two" type="rss"
                   xmlUrl="https://two.example/atom.xml" htmlUrl="https://two.example/" />
        </outline>
      </body>
    </opml>
    """
    assert len(parse_opml_text(opml)) == 3

    r1 = client.post(
        "/api/sources/import",
        json={"filename": "subs.opml", "content": opml, "verify": False},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["total"] == 3
    assert body1["added"] == 2
    assert body1["skipped"] == 1
    assert body1["failed"] == 0

    # Re-importing the exact same OPML skips everything
    r2 = client.post(
        "/api/sources/import",
        json={"filename": "subs.opml", "content": opml, "verify": False},
    )
    assert r2.status_code == 200
    assert r2.json()["added"] == 0
    assert r2.json()["skipped"] == 3

    bad = client.post(
        "/api/sources/import",
        json={"filename": "broken.opml", "content": "<opml><unclosed"},
    )
    assert bad.status_code == 400


def test_json_export_and_import_round_trip(client: TestClient) -> None:
    payload = {
        "version": 1,
        "sources": [
            {
                "id": "wx_demo_1",
                "platform": "wechat",
                "name": "示例公众号A",
                "alias": "行业内参A",
                "handle": "demo_wx_a",
                "email": "wx-a@digest.local",
                "url": "",
                "config": {"book_id": "MP_WXS_5566778899", "fakeid": "NTU2Njc3ODg5OQ=="},
                "enabled": True,
            },
            {
                "id": "x_demo_1",
                "platform": "x",
                "name": "@demo_alpha",
                "alias": "海外技术动态",
                "handle": "demo_alpha",
                "email": "alpha@updates.local",
                "url": "https://x.com/demo_alpha",
                "config": {"username": "demo_alpha"},
                "enabled": False,
            },
            {
                "id": "blog_demo_1",
                "platform": "blog",
                "name": "demo-notes.example",
                "alias": "系统设计笔记",
                "handle": "RSS 全文",
                "email": "notes@tech.local",
                "url": "https://demo-notes.example/",
                "config": {"rss_url": "https://demo-notes.example/index.xml", "fetch_fulltext": False},
                "enabled": True,
            },
        ],
    }
    raw_json = json.dumps(payload, ensure_ascii=False)
    assert len(parse_json_sources_text(raw_json)) == 3

    # Auto format detection + default verify=False for JSON
    imp = client.post(
        "/api/sources/import",
        json={"filename": "backup.json", "content": raw_json},
    )
    assert imp.status_code == 200
    rep = imp.json()
    assert rep["added"] == 3
    assert rep["skipped"] == 0
    assert rep["failed"] == 0

    exp = client.get("/api/sources/export")
    assert exp.status_code == 200
    exported = exp.json()
    assert exported["version"] == 1
    by_id = {s["id"]: s for s in exported["sources"]}
    assert by_id["wx_demo_1"]["alias"] == "行业内参A"
    assert by_id["wx_demo_1"]["config"]["fakeid"] == "NTU2Njc3ODg5OQ=="
    assert by_id["x_demo_1"]["enabled"] is False
    assert by_id["blog_demo_1"]["config"]["fetch_fulltext"] is False

    # Re-importing exported JSON skips all duplicates cleanly
    imp2 = client.post(
        "/api/sources/import",
        json={"filename": "backup.json", "content": exp.text},
    )
    assert imp2.status_code == 200
    assert imp2.json()["added"] == 0
    assert imp2.json()["skipped"] == len(exported["sources"])

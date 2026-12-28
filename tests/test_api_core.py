from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import config as cfg
from backend.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr(cfg, "SECRETS_DIR", tmp_path / ".secrets")
    monkeypatch.setattr(cfg, "WEREAD_SESSION_PATH", tmp_path / ".secrets" / "weread_session.json")
    monkeypatch.setattr(cfg, "MP_SESSION_PATH", tmp_path / ".secrets" / "wx_mp_session.json")
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", tmp_path / "missing_local.json")
    monkeypatch.delenv("LOOKBUSY_SOURCES_FILE", raising=False)
    monkeypatch.delenv("WORKFEED_SOURCES_FILE", raising=False)

    with TestClient(app) as c:
        yield c


def test_health_and_settings(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "service": "lookbusy-reader", "version": "1.0.0"}

    s = client.get("/api/settings")
    assert s.status_code == 200
    assert s.json()["active_skin"] in ("mail", "docs", "writer")

    for skin in ("mail", "docs", "writer"):
        p = client.patch("/api/settings", json={"active_skin": skin, "alias_mode": True})
        assert p.status_code == 200
        body = p.json()
        assert body["active_skin"] == skin
        assert str(body["alias_mode"]).lower() == "true"

    # Legacy skin IDs must normalize cleanly to canonical IDs.
    legacy_pairs = (("outlook", "mail"), ("feishu", "docs"), ("wps", "writer"))
    for legacy_id, canonical_id in legacy_pairs:
        p = client.patch("/api/settings", json={"active_skin": legacy_id})
        assert p.status_code == 200
        assert p.json()["active_skin"] == canonical_id


def test_desktop_shortcut_name_and_close_behavior_settings(client: TestClient) -> None:
    s0 = client.get("/api/settings").json()
    assert s0["desktop_shortcut_name"] == "办公助手"
    assert s0["close_behavior"] == "ask"

    # Illegal Windows filename characters are stripped; trailing dots trimmed.
    p1 = client.patch("/api/settings", json={"desktop_shortcut_name": ' 我的:邮件*工作台?. '})
    assert p1.status_code == 200
    assert p1.json()["desktop_shortcut_name"] == "我的邮件工作台"

    # Empty / all-illegal input falls back to default name.
    p2 = client.patch("/api/settings", json={"desktop_shortcut_name": r'\/:*?"<>|...'})
    assert p2.status_code == 200
    assert p2.json()["desktop_shortcut_name"] == "办公助手"

    # Valid close behaviors persist.
    for val in ("ask", "tray", "exit", "TRAY"):
        pr = client.patch("/api/settings", json={"close_behavior": val})
        assert pr.status_code == 200
        assert pr.json()["close_behavior"] == val.lower()

    # Invalid close behavior returns HTTP 400.
    bad = client.patch("/api/settings", json={"close_behavior": "hibernate"})
    assert bad.status_code == 400


def test_skin_overrides_and_appearance_icon_endpoint(client: TestClient, tmp_path: Path) -> None:
    import json

    # Reject malformed JSON string
    bad = client.patch("/api/settings", json={"skin_overrides": "{not-json"})
    assert bad.status_code == 400

    # Default returns built-in PNG
    r_builtin = client.get("/api/appearance/icon/mail")
    assert r_builtin.status_code == 200
    assert r_builtin.headers.get("x-icon-source") == "builtin"
    assert r_builtin.headers.get("content-type", "").startswith("image/png")

    # Unknown skin ID returns 404
    assert client.get("/api/appearance/icon/unknown-skin").status_code == 404

    # Save valid custom local PNG icon (using legacy key 'wps' -> 'writer')
    custom_png = tmp_path / "custom.png"
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    custom_png.write_bytes(png_bytes)
    patch_resp = client.patch(
        "/api/settings",
        json={
            "skin_overrides": {
                "wps": {
                    "app_title": "本地文档",
                    "boss_title": "项目周报.docx",
                    "icon_path": str(custom_png),
                }
            }
        },
    )
    assert patch_resp.status_code == 200
    stored = json.loads(patch_resp.json()["skin_overrides"])
    assert stored["writer"]["app_title"] == "本地文档"
    assert stored["writer"]["boss_title"] == "项目周报.docx"
    assert stored["writer"]["icon_path"] == str(custom_png)

    r_custom = client.get("/api/appearance/icon/writer")
    assert r_custom.status_code == 200
    assert r_custom.headers.get("x-icon-source") == "custom"
    assert r_custom.content == png_bytes

    # Non-icon extension must fall back to built-in icon
    bad_ext_file = tmp_path / "notes.txt"
    bad_ext_file.write_text("not an icon", encoding="utf-8")
    client.patch(
        "/api/settings",
        json={"skin_overrides": {"docs": {"icon_path": str(bad_ext_file)}}},
    )
    r_fallback = client.get("/api/appearance/icon/docs")
    assert r_fallback.status_code == 200
    assert r_fallback.headers.get("x-icon-source") == "builtin"


def test_sources_crud_and_opml_export(client: TestClient, monkeypatch) -> None:
    import backend.main as main_mod

    monkeypatch.setattr(main_mod, "discover_rss_url", lambda _url: "https://example.com/feed.xml")

    lst = client.get("/api/sources")
    assert lst.status_code == 200
    items = lst.json()["items"]
    assert len(items) >= 1

    created = client.post(
        "/api/sources",
        json={
            "platform": "blog",
            "name": "Example Engineering",
            "alias": "工程笔记",
            "url": "https://example.com/feed.xml",
        },
    )
    assert created.status_code == 200
    src_id = created.json()["id"]

    patched = client.patch(
        f"/api/sources/{src_id}",
        json={"alias": "工程周刊", "enabled": False},
    )
    assert patched.status_code == 200
    assert patched.json()["alias"] == "工程周刊"
    assert patched.json()["enabled"] is False

    opml = client.get("/api/opml")
    assert opml.status_code == 200
    assert "xml" in opml.headers["content-type"]
    root = ET.fromstring(opml.text)
    assert root.tag == "opml"

    deleted = client.delete(f"/api/sources/{src_id}")
    assert deleted.status_code == 200


def test_clip_articles_search_and_state(client: TestClient) -> None:
    c1 = client.post(
        "/api/clip",
        json={
            "platform": "clip",
            "url": "https://example.org/posts/sqlite-wal",
            "title": "Understanding SQLite WAL Mode",
            "author": "Example Author",
            "content_text": "WAL mode allows concurrent readers with a single writer.",
        },
    )
    assert c1.status_code == 200
    art1 = c1.json()
    assert art1["source_id"] == "clip_web"

    c2 = client.post(
        "/api/clip",
        json={
            "platform": "clip",
            "url": "https://linux.do/t/demo/1",
            "title": "Demo Forum Thread",
            "author": "linux.do",
            "content_text": "Manual archive content from a community thread.",
        },
    )
    assert c2.status_code == 200
    art2 = c2.json()
    assert art2["source_id"] == "clip_linuxdo"

    search = client.get("/api/articles", params={"q": "WAL Mode"})
    assert search.status_code == 200
    found = search.json()["items"]
    assert [a["id"] for a in found] == [art1["id"]]

    p = client.patch(
        f"/api/articles/{art1['id']}",
        json={"is_read": True, "is_starred": True},
    )
    assert p.status_code == 200
    assert p.json()["is_read"] is True
    assert p.json()["is_starred"] is True

    m = client.post("/api/articles/mark-all-read", json={"ids": [art2["id"]]})
    assert m.status_code == 200
    remaining = client.get("/api/articles", params={"unread_only": True}).json()["items"]
    assert remaining == []

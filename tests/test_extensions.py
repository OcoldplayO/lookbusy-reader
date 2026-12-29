from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import config as cfg
from backend.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "DB_PATH", tmp_path / "ext.db")
    monkeypatch.setattr(cfg, "SECRETS_DIR", tmp_path / ".secrets")
    monkeypatch.setattr(cfg, "WEREAD_SESSION_PATH", tmp_path / ".secrets" / "weread_session.json")
    monkeypatch.setattr(cfg, "MP_SESSION_PATH", tmp_path / ".secrets" / "wx_mp_session.json")
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", tmp_path / "missing_local.json")
    monkeypatch.delenv("LOOKBUSY_SOURCES_FILE", raising=False)
    monkeypatch.delenv("WORKFEED_SOURCES_FILE", raising=False)

    with TestClient(app) as c:
        yield c


def _make_zip_b64(entries: dict[str, bytes]) -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_default_plugins_seeded_and_idempotent_lifecycle(client: TestClient, tmp_path: Path) -> None:
    r = client.get("/api/plugins")
    assert r.status_code == 200
    data = r.json()

    installed_ids = [p["id"] for p in data["installed"]]
    catalog_ids = {p["id"] for p in data["catalog"]}
    assert installed_ids == ["adhd-focus-reading"]
    assert catalog_ids == {"reading-ruler", "word-meter"}
    assert (tmp_path / "plugins" / "adhd-focus-reading" / "main.js").is_file()

    # Install both remaining official plugins
    for pid in ("reading-ruler", "word-meter"):
        inst = client.post(f"/api/plugins/install/{pid}")
        assert inst.status_code == 200
        assert inst.json()["enabled"] is True
        assert (tmp_path / "plugins" / pid / "main.js").is_file()

    # Serve plugin JS & CSS with exact MIME types
    js_resp = client.get("/api/plugins/adhd-focus-reading/assets/main.js")
    assert js_resp.status_code == 200
    assert "javascript" in js_resp.headers["content-type"]

    css_resp = client.get("/api/plugins/reading-ruler/assets/styles.css")
    assert css_resp.status_code == 200
    assert "text/css" in css_resp.headers["content-type"]

    # Reject disallowed asset names
    assert client.get("/api/plugins/adhd-focus-reading/assets/secret.txt").status_code == 404

    # Toggle enabled & update config
    patched = client.patch(
        "/api/plugins/adhd-focus-reading",
        json={"enabled": False, "config": {"density": "sparse"}},
    )
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    assert patched.json()["config"]["density"] == "sparse"

    # Uninstall removes both directory and DB row cleanly
    uninst = client.delete("/api/plugins/adhd-focus-reading")
    assert uninst.status_code == 200
    assert not (tmp_path / "plugins" / "adhd-focus-reading").exists()

    # Ensure uninstalled default plugin returns to catalog (not re-installed)
    r2 = client.get("/api/plugins").json()
    assert "adhd-focus-reading" not in [p["id"] for p in r2["installed"]]
    assert "adhd-focus-reading" in [p["id"] for p in r2["catalog"]]


def test_local_plugin_import_and_security(client: TestClient, tmp_path: Path) -> None:
    # 1. Valid JSON bundle import
    resp_json = client.post(
        "/api/plugins/import",
        json={
            "manifest": {"id": "demo-note", "name": "Demo Note", "version": "1.2.0"},
            "main_js": "export function onEnable(ctx) {}",
            "styles_css": ".demo { opacity: 1; }",
        },
    )
    assert resp_json.status_code == 200
    assert resp_json.json()["source"] == "local"
    assert (tmp_path / "plugins" / "demo-note" / "styles.css").is_file()

    # 2. Valid ZIP import (with top-level wrapper dir)
    zip_b64 = _make_zip_b64(
        {
            "zip-plug/manifest.json": json.dumps(
                {"id": "zip-plug", "name": "Zip Plugin", "version": "0.1.0"}
            ).encode("utf-8"),
            "zip-plug/main.js": b"export function onEnable() {}",
        }
    )
    resp_zip = client.post("/api/plugins/import", json={"zip_base64": zip_b64})
    assert resp_zip.status_code == 200
    assert (tmp_path / "plugins" / "zip-plug" / "main.js").is_file()

    # 3. Reject path traversal ZIP
    evil_b64 = _make_zip_b64(
        {
            "../escape.js": b"bad",
            "manifest.json": json.dumps({"id": "evil", "name": "Evil"}).encode("utf-8"),
            "main.js": b"export function onEnable() {}",
        }
    )
    assert client.post("/api/plugins/import", json={"zip_base64": evil_b64}).status_code == 400

    # 4. Reject invalid slug and missing main.js
    assert (
        client.post(
            "/api/plugins/import",
            json={"manifest": {"id": "../bad", "name": "Bad"}, "main_js": "export const x = 1;"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/plugins/import",
            json={"manifest": {"id": "empty-js", "name": "Empty"}, "main_js": "   "},
        ).status_code
        == 400
    )


def test_custom_skins_lifecycle_and_icons(client: TestClient, tmp_path: Path) -> None:
    s0 = client.get("/api/skins/custom")
    assert s0.status_code == 200
    cat_ids = {s["id"] for s in s0.json()["catalog"]}
    assert {"slate-night", "warm-paper"}.issubset(cat_ids)

    # Install catalog skin
    inst = client.post("/api/skins/custom/install/slate-night")
    assert inst.status_code == 200
    assert (tmp_path / "skins" / "slate-night" / "theme.css").is_file()

    # Serve theme.css
    css_resp = client.get("/api/skins/custom/slate-night/assets/theme.css")
    assert css_resp.status_code == 200
    assert "text/css" in css_resp.headers["content-type"]

    # Built-in mono icons & custom skin icon fallback work; unknown-skin still 404
    for sid in ("mono-dark", "mono-light", "slate-night"):
        ic = client.get(f"/api/appearance/icon/{sid}")
        assert ic.status_code == 200
        assert ic.headers["content-type"].startswith("image/png")
    assert client.get("/api/appearance/icon/unknown-skin").status_code == 404

    # Activate custom skin, then uninstall -> resets active_skin to mono-dark
    client.patch("/api/settings", json={"active_skin": "slate-night"})
    assert client.get("/api/settings").json()["active_skin"] == "slate-night"
    rm = client.delete("/api/skins/custom/slate-night")
    assert rm.status_code == 200
    assert rm.json().get("reset_active_skin") == "mono-dark"
    assert client.get("/api/settings").json()["active_skin"] == "mono-dark"

    # Import custom skin JSON (reject colliding with builtin ID)
    bad_col = client.post(
        "/api/skins/custom/import",
        json={"manifest": {"id": "mono-dark", "name": "Collide", "cssVars": {"--bg-canvas": "#000"}}},
    )
    assert bad_col.status_code == 400

    ok_imp = client.post(
        "/api/skins/custom/import",
        json={
            "manifest": {
                "id": "midnight-ink",
                "name": "午夜墨青",
                "colorScheme": "dark",
                "cssVars": {"--bg-canvas": "#0d1413"},
            }
        },
    )
    assert ok_imp.status_code == 200
    assert (tmp_path / "skins" / "midnight-ink" / "manifest.json").is_file()


def test_typography_and_mono_skin_settings(client: TestClient) -> None:
    p = client.patch(
        "/api/settings",
        json={
            "active_skin": "mono",
            "reader_font_size": "19",
            "reader_font_family": "serif",
        },
    )
    assert p.status_code == 200
    body = p.json()
    assert body["active_skin"] == "mono-dark"
    assert body["reader_font_size"] == "19"
    assert body["reader_font_family"] == "serif"

    p_light = client.patch("/api/settings", json={"active_skin": "mono-light"})
    assert p_light.status_code == 200
    assert p_light.json()["active_skin"] == "mono-light"

    assert client.patch("/api/settings", json={"reader_font_size": "99"}).status_code == 400
    assert client.patch("/api/settings", json={"reader_font_family": "comic"}).status_code == 400

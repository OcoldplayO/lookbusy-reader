from __future__ import annotations

import json
from pathlib import Path

from backend import config as cfg
from backend.db import (
    FALLBACK_CLIP_SOURCE,
    export_sources_to_file,
    get_conn,
    init_db,
    load_seed_sources,
    seed_default_data,
)


def test_init_db_uses_wal_and_creates_tables(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    init_db(db_file)
    conn = get_conn(db_file)
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(mode).lower() == "wal"
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"sources", "articles", "settings", "sync_logs"}.issubset(tables)
    finally:
        conn.close()


def test_load_seed_sources_priority(tmp_path: Path, monkeypatch) -> None:
    example_file = tmp_path / "sources.example.json"
    local_file = tmp_path / "sources.local.json"
    env_file = tmp_path / "sources.env.json"
    explicit_file = tmp_path / "sources.explicit.json"

    example_file.write_text(
        json.dumps(
            {"version": 1, "sources": [{"id": "s_example", "platform": "blog", "name": "Example"}]}
        ),
        encoding="utf-8",
    )
    local_file.write_text(
        json.dumps(
            {"version": 1, "sources": [{"id": "s_local", "platform": "blog", "name": "Local"}]}
        ),
        encoding="utf-8",
    )
    env_file.write_text(
        json.dumps([{"id": "s_env", "platform": "blog", "name": "Env"}]),
        encoding="utf-8",
    )
    explicit_file.write_text(
        json.dumps(
            {"version": 1, "sources": [{"id": "s_explicit", "platform": "blog", "name": "Explicit"}]}
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(cfg, "EXAMPLE_SOURCES_PATH", tmp_path / "missing_example.json")
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", tmp_path / "missing_local.json")
    monkeypatch.delenv("LOOKBUSY_SOURCES_FILE", raising=False)
    monkeypatch.delenv("WORKFEED_SOURCES_FILE", raising=False)
    assert [s["id"] for s in load_seed_sources()] == [FALLBACK_CLIP_SOURCE["id"]]

    monkeypatch.setattr(cfg, "EXAMPLE_SOURCES_PATH", example_file)
    assert [s["id"] for s in load_seed_sources()] == ["s_example"]

    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", local_file)
    assert [s["id"] for s in load_seed_sources()] == ["s_local"]

    monkeypatch.setenv("LOOKBUSY_SOURCES_FILE", str(env_file))
    assert [s["id"] for s in load_seed_sources()] == ["s_env"]

    assert [s["id"] for s in load_seed_sources(explicit_file)] == ["s_explicit"]


def test_load_seed_sources_resilient_to_malformed_json(tmp_path: Path, monkeypatch) -> None:
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(cfg, "LOCAL_SOURCES_PATH", bad_file)
    monkeypatch.setattr(cfg, "EXAMPLE_SOURCES_PATH", tmp_path / "missing.json")
    monkeypatch.delenv("LOOKBUSY_SOURCES_FILE", raising=False)
    monkeypatch.delenv("WORKFEED_SOURCES_FILE", raising=False)
    assert [s["id"] for s in load_seed_sources()] == [FALLBACK_CLIP_SOURCE["id"]]


def test_seed_default_data_is_idempotent(tmp_path: Path) -> None:
    db_file = tmp_path / "idempotent.db"
    src_file = tmp_path / "sources.json"
    src_file.write_text(
        json.dumps(
            {
                "version": 1,
                "sources": [
                    {
                        "id": "src_a",
                        "platform": "blog",
                        "name": "Blog A",
                        "alias": "Alias A",
                        "config": {"rss_url": "https://example.com/feed.xml"},
                        "enabled": True,
                    },
                    {
                        "id": "src_b",
                        "platform": "clip",
                        "name": "Clip B",
                        "enabled": False,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    init_db(db_file)
    seed_default_data(db_file, sources_path=src_file)
    conn = get_conn(db_file)
    try:
        rows = {
            r["id"]: r["enabled"]
            for r in conn.execute("SELECT id, enabled FROM sources").fetchall()
        }
        assert rows == {"src_a": 1, "src_b": 0}
        conn.execute("DELETE FROM sources WHERE id = 'src_a'")
        conn.commit()
    finally:
        conn.close()

    # Re-running seed must NOT re-insert deleted sources once seeded_v1 is set.
    seed_default_data(db_file, sources_path=src_file)
    conn = get_conn(db_file)
    try:
        ids = [r[0] for r in conn.execute("SELECT id FROM sources").fetchall()]
        assert ids == ["src_b"]
    finally:
        conn.close()


def test_export_sources_round_trip(tmp_path: Path) -> None:
    db_file = tmp_path / "export.db"
    src_file = tmp_path / "in.json"
    out_file = tmp_path / "out.json"
    src_file.write_text(
        json.dumps(
            {
                "version": 1,
                "sources": [
                    {
                        "id": "demo_1",
                        "platform": "blog",
                        "name": "Demo Blog",
                        "alias": "Demo Alias",
                        "handle": "RSS",
                        "email": "demo@digest.local",
                        "url": "https://example.com/",
                        "config": {"rss_url": "https://example.com/rss.xml", "fetch_fulltext": True},
                        "enabled": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    init_db(db_file)
    seed_default_data(db_file, sources_path=src_file)
    written = export_sources_to_file(output_path=out_file, db_path=db_file)
    assert written == out_file
    reloaded = load_seed_sources(out_file)
    assert reloaded == [
        {
            "id": "demo_1",
            "platform": "blog",
            "name": "Demo Blog",
            "alias": "Demo Alias",
            "handle": "RSS",
            "email": "demo@digest.local",
            "url": "https://example.com/",
            "config": {"rss_url": "https://example.com/rss.xml", "fetch_fulltext": True},
            "enabled": True,
        }
    ]


def test_example_sources_file_is_clean_and_valid() -> None:
    example = cfg.ROOT_DIR / "config" / "sources.example.json"
    assert example.is_file()
    raw = example.read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert payload.get("version") == 1
    sources = payload.get("sources")
    assert isinstance(sources, list) and len(sources) >= 1
    allowed_platforms = {"blog", "clip", "wechat", "x", "threads", "reddit"}
    for item in sources:
        assert item["id"] and item["name"]
        assert item["platform"] in allowed_platforms
    # Example file should contain only public demo/archive entries (no personal social handles).
    assert all(item["platform"] in {"blog", "clip"} for item in sources)


def test_resolve_runtime_paths_dev_frozen_and_env(tmp_path: Path) -> None:
    dev = cfg.resolve_runtime_paths(frozen=False)
    assert dev["bundle_dir"] == cfg.ROOT_DIR
    assert dev["runtime_dir"] == cfg.ROOT_DIR
    assert dev["data_dir"] == cfg.ROOT_DIR / "data"
    assert dev["icons_dir"] == cfg.ROOT_DIR / "assets" / "icons"
    assert dev["plugins_catalog_dir"] == cfg.ROOT_DIR / "plugins"
    assert dev["skins_catalog_dir"] == cfg.ROOT_DIR / "skins_catalog"
    assert dev["user_plugins_dir"] == cfg.ROOT_DIR / "data" / "plugins"
    assert dev["user_skins_dir"] == cfg.ROOT_DIR / "data" / "skins"

    meipass = tmp_path / "_internal"
    exe_file = tmp_path / "app" / "LookBusyReader.exe"
    frozen = cfg.resolve_runtime_paths(frozen=True, meipass=meipass, exe_path=exe_file)
    assert frozen["bundle_dir"] == meipass.resolve()
    assert frozen["runtime_dir"] == exe_file.resolve().parent
    assert frozen["frontend_dist_dir"] == meipass.resolve() / "frontend" / "dist"
    assert frozen["icons_dir"] == meipass.resolve() / "assets" / "icons"
    assert frozen["plugins_catalog_dir"] == meipass.resolve() / "plugins"
    assert frozen["skins_catalog_dir"] == meipass.resolve() / "skins_catalog"
    assert frozen["user_plugins_dir"] == exe_file.resolve().parent / "data" / "plugins"
    assert frozen["user_skins_dir"] == exe_file.resolve().parent / "data" / "skins"
    assert frozen["example_sources_path"] == meipass.resolve() / "config" / "sources.example.json"
    assert frozen["data_dir"] == exe_file.resolve().parent / "data"

    custom_data = tmp_path / "custom-data"
    override = cfg.resolve_runtime_paths(
        frozen=True,
        meipass=meipass,
        exe_path=exe_file,
        data_dir_env=str(custom_data),
    )
    assert override["data_dir"] == custom_data
    assert override["db_path"] == custom_data / "workfeed.db"


def test_pick_available_port_ephemeral_and_fallback() -> None:
    import socket

    from backend.server_entry import pick_available_port

    ephemeral = pick_available_port("127.0.0.1", 0)
    assert 1 <= ephemeral <= 65535

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        busy_port = occupied.getsockname()[1]
        chosen = pick_available_port("127.0.0.1", busy_port, allow_fallback=True)
        assert chosen != busy_port
        assert 1 <= chosen <= 65535

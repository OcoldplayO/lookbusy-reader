from __future__ import annotations

from backend import config as cfg


def test_builtin_skins_and_spec_exist() -> None:
    skins_dir = cfg.ROOT_DIR / "frontend" / "src" / "skins"
    assert (skins_dir / "SKIN_SPEC.md").is_file()
    for name in ("mail", "docs", "writer", "_template"):
        assert (skins_dir / name / "index.tsx").is_file(), f"Missing skin entry: {name}"


def test_builtin_icon_assets_exist() -> None:
    icons_dir = cfg.ROOT_DIR / "assets" / "icons"
    for filename in (
        "app.ico",
        "app.png",
        "skin_mail.ico",
        "skin_mail.png",
        "skin_docs.ico",
        "skin_docs.png",
        "skin_writer.ico",
        "skin_writer.png",
    ):
        asset = icons_dir / filename
        assert asset.is_file(), f"Missing icon asset: {filename}"
        assert asset.stat().st_size > 0, f"Empty icon asset: {filename}"


def test_start_sh_has_shebang_and_lf_only() -> None:
    start_sh = cfg.ROOT_DIR / "start.sh"
    raw = start_sh.read_bytes()
    assert raw.startswith(b"#!/usr/bin/env bash\n")
    assert b"\r" not in raw, "start.sh must use LF line endings only"

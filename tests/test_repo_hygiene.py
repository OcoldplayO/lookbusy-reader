from __future__ import annotations

from backend import config as cfg


def test_builtin_skins_and_spec_exist() -> None:
    skins_dir = cfg.ROOT_DIR / "frontend" / "src" / "skins"
    assert (skins_dir / "SKIN_SPEC.md").is_file()
    for name in ("mail", "docs", "writer", "mono-dark", "mono-light", "_template"):
        assert (skins_dir / name / "index.tsx").is_file(), f"Missing skin entry: {name}"
    assert (skins_dir / "_mono_base" / "MonoEditorialSkin.tsx").is_file()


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
        "skin_mono_dark.ico",
        "skin_mono_dark.png",
        "skin_mono_light.ico",
        "skin_mono_light.png",
    ):
        asset = icons_dir / filename
        assert asset.is_file(), f"Missing icon asset: {filename}"
        assert asset.stat().st_size > 0, f"Empty icon asset: {filename}"


def test_official_plugins_and_skin_catalog_are_clean() -> None:
    banned_cdns = (
        "cdn.jsdelivr.net",
        "unpkg.com",
        "cdnjs.cloudflare.com",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
    )
    plugins_dir = cfg.ROOT_DIR / "plugins"
    for pid in ("adhd-focus-reading", "reading-ruler", "word-meter"):
        pdir = plugins_dir / pid
        assert (pdir / "manifest.json").is_file(), f"Missing plugin manifest: {pid}"
        assert (pdir / "main.js").is_file(), f"Missing plugin main.js: {pid}"
        assert (pdir / "styles.css").is_file(), f"Missing plugin styles.css: {pid}"
        for f in pdir.iterdir():
            text = f.read_text(encoding="utf-8")
            for cdn in banned_cdns:
                assert cdn not in text, f"External CDN {cdn} found in {f}"

    skins_cat = cfg.ROOT_DIR / "skins_catalog"
    for sid in ("slate-night", "warm-paper"):
        sdir = skins_cat / sid
        assert (sdir / "manifest.json").is_file(), f"Missing skin catalog manifest: {sid}"
        for f in sdir.iterdir():
            text = f.read_text(encoding="utf-8")
            for cdn in banned_cdns:
                assert cdn not in text, f"External CDN {cdn} found in {f}"


def test_start_sh_has_shebang_and_lf_only() -> None:
    start_sh = cfg.ROOT_DIR / "start.sh"
    raw = start_sh.read_bytes()
    assert raw.startswith(b"#!/usr/bin/env bash\n")
    assert b"\r" not in raw, "start.sh must use LF line endings only"

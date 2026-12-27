from __future__ import annotations

from backend import config as cfg


def test_builtin_skins_and_spec_exist() -> None:
    skins_dir = cfg.ROOT_DIR / "frontend" / "src" / "skins"
    assert (skins_dir / "SKIN_SPEC.md").is_file()
    for name in ("outlook", "feishu", "wps", "_template"):
        assert (skins_dir / name / "index.tsx").is_file(), f"Missing skin entry: {name}"


def test_start_sh_has_shebang_and_lf_only() -> None:
    start_sh = cfg.ROOT_DIR / "start.sh"
    raw = start_sh.read_bytes()
    assert raw.startswith(b"#!/usr/bin/env bash\n")
    assert b"\r" not in raw, "start.sh must use LF line endings only"

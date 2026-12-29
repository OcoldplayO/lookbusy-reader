"""Configuration, paths, and proxy-aware HTTP client helpers."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sys

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent


def resolve_runtime_paths(
    *,
    frozen: bool,
    meipass: Path | None = None,
    exe_path: Path | None = None,
    data_dir_env: str | None = None,
) -> dict[str, Path]:
    """Resolve read-only bundle paths vs writable runtime paths (dev & PyInstaller)."""
    bundle_dir = Path(meipass).resolve() if (frozen and meipass is not None) else ROOT_DIR
    runtime_dir = (
        Path(exe_path).resolve().parent if (frozen and exe_path is not None) else ROOT_DIR
    )
    config_dir = runtime_dir / "config"
    example_sources_path = (
        (bundle_dir / "config" / "sources.example.json")
        if frozen
        else (config_dir / "sources.example.json")
    )
    env_data = (data_dir_env or "").strip()
    data_dir = Path(env_data).expanduser() if env_data else (runtime_dir / "data")
    secrets_dir = data_dir / ".secrets"
    return {
        "bundle_dir": bundle_dir,
        "runtime_dir": runtime_dir,
        "config_dir": config_dir,
        "local_sources_path": config_dir / "sources.local.json",
        "example_sources_path": example_sources_path,
        "data_dir": data_dir,
        "db_path": data_dir / "workfeed.db",
        "secrets_dir": secrets_dir,
        "weread_session_path": secrets_dir / "weread_session.json",
        "mp_session_path": secrets_dir / "wx_mp_session.json",
        "frontend_dist_dir": bundle_dir / "frontend" / "dist",
        "icons_dir": bundle_dir / "assets" / "icons",
        "plugins_catalog_dir": bundle_dir / "plugins",
        "skins_catalog_dir": bundle_dir / "skins_catalog",
        "user_plugins_dir": data_dir / "plugins",
        "user_skins_dir": data_dir / "skins",
    }


_IS_FROZEN = bool(getattr(sys, "frozen", False))
_MEIPASS_RAW = getattr(sys, "_MEIPASS", None)
_PATHS = resolve_runtime_paths(
    frozen=_IS_FROZEN,
    meipass=Path(_MEIPASS_RAW) if _MEIPASS_RAW else None,
    exe_path=Path(sys.executable) if _IS_FROZEN else None,
    data_dir_env=os.environ.get("LOOKBUSY_DATA_DIR"),
)

BUNDLE_DIR = _PATHS["bundle_dir"]
RUNTIME_DIR = _PATHS["runtime_dir"]
CONFIG_DIR = _PATHS["config_dir"]
LOCAL_SOURCES_PATH = _PATHS["local_sources_path"]
EXAMPLE_SOURCES_PATH = _PATHS["example_sources_path"]

DATA_DIR = _PATHS["data_dir"]
DB_PATH = _PATHS["db_path"]
SECRETS_DIR = _PATHS["secrets_dir"]

WEREAD_SESSION_PATH = _PATHS["weread_session_path"]
MP_SESSION_PATH = _PATHS["mp_session_path"]
FRONTEND_DIST_DIR = _PATHS["frontend_dist_dir"]
ICONS_DIR = _PATHS["icons_dir"]
PLUGINS_CATALOG_DIR = _PATHS["plugins_catalog_dir"]
SKINS_CATALOG_DIR = _PATHS["skins_catalog_dir"]


def get_user_plugins_dir() -> Path:
    """Return writable user plugins dir derived dynamically from DATA_DIR."""
    return DATA_DIR / "plugins"


def get_user_skins_dir() -> Path:
    """Return writable user skins dir derived dynamically from DATA_DIR."""
    return DATA_DIR / "skins"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def ensure_dirs_and_migrate_secrets() -> None:
    """Create runtime data directories."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    get_user_plugins_dir().mkdir(parents=True, exist_ok=True)
    get_user_skins_dir().mkdir(parents=True, exist_ok=True)


def make_http_client(
    *,
    use_proxy: bool,
    timeout: float = 20.0,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    follow_redirects: bool = True,
) -> httpx.Client:
    """Create an httpx.Client.

    use_proxy=True  -> trust_env=True (inherits system proxy, e.g. 127.0.0.1:7897)
    use_proxy=False -> trust_env=False (forces direct connection, for domestic WeChat/WeRead)
    """
    base_headers = {"User-Agent": DEFAULT_UA}
    if headers:
        base_headers.update(headers)
    return httpx.Client(
        trust_env=use_proxy,
        timeout=httpx.Timeout(timeout, connect=10.0),
        headers=base_headers,
        cookies=cookies,
        follow_redirects=follow_redirects,
    )


def now_local_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def format_timestamp(ts: int | float | str | None) -> str:
    """Convert Unix timestamp (seconds or ms) or date string to local YYYY-MM-DD HH:MM:SS."""
    if ts is None or ts == "":
        return ""
    if isinstance(ts, (int, float)):
        val = float(ts)
        if val <= 0:
            return ""
        if val > 1e12:
            val /= 1000.0
        dt = datetime.fromtimestamp(val, tz=timezone.utc).astimezone()
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    s = str(ts).strip()
    if s.isdigit():
        return format_timestamp(int(s))
    return s

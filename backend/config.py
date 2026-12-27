"""Configuration, paths, and proxy-aware HTTP client helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
LOCAL_SOURCES_PATH = CONFIG_DIR / "sources.local.json"
EXAMPLE_SOURCES_PATH = CONFIG_DIR / "sources.example.json"

DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "workfeed.db"
SECRETS_DIR = DATA_DIR / ".secrets"

WEREAD_SESSION_PATH = SECRETS_DIR / "weread_session.json"
MP_SESSION_PATH = SECRETS_DIR / "wx_mp_session.json"
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def ensure_dirs_and_migrate_secrets() -> None:
    """Create runtime data directories."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)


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

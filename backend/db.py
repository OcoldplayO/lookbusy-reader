"""SQLite WAL database layer, schema initialization, config-driven seeding, and serializers."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from backend import config as cfg

LEGACY_SKIN_MAP: dict[str, str] = {
    "outlook": "mail",
    "feishu": "docs",
    "wps": "writer",
    "mono": "mono-dark",
}
VALID_BUILTIN_SKINS: tuple[str, ...] = (
    "mail",
    "docs",
    "writer",
    "mono-dark",
    "mono-light",
)
ALLOWED_OVERRIDE_FIELDS: tuple[str, ...] = ("app_title", "boss_title", "icon_path")
VALID_CLOSE_BEHAVIORS: tuple[str, ...] = ("ask", "tray", "exit")
VALID_BLOG_FULLTEXT_MODES: tuple[str, ...] = ("rss_only", "smart", "always")
VALID_READER_FONT_FAMILIES: tuple[str, ...] = ("sans", "serif")
DEFAULT_SHORTCUT_NAME = "办公助手"
_ILLEGAL_WIN_FILENAME_RE = re.compile(r'[\\/:*?"<>|]')
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

DEFAULT_SETTINGS: dict[str, str] = {
    "active_skin": "mail",
    "alias_mode": "false",
    "auto_sync_on_startup": "false",
    "sync_max_items": "10",
    "sync_max_age_days": "30",
    "sync_blog_fulltext_mode": "smart",
    "auto_sync_interval_min": "0",
    "reader_font_size": "17",
    "reader_font_family": "sans",
    "skin_overrides": "{}",
    "sync_desktop_shortcut": "true",
    "desktop_shortcut_name": DEFAULT_SHORTCUT_NAME,
    "close_behavior": "ask",
    "last_non_wechat_sync": "",
    "last_wechat_sync": "",
}


def validate_slug(raw: str | None) -> str:
    """Validate a safe lowercase identifier slug for skins/plugins."""
    cleaned = str(raw or "").strip().lower()
    if not _SLUG_RE.match(cleaned):
        raise ValueError(f"无效的标识符: {raw!r}")
    return cleaned


def normalize_reader_font_size(raw: Any) -> str:
    """Validate global reader font size (13..24 px)."""
    if isinstance(raw, bool) or raw is None:
        raise ValueError("reader_font_size 必须是 13 到 24 之间的数字")
    try:
        val = float(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise ValueError("reader_font_size 必须是 13 到 24 之间的数字") from exc
    if not (13.0 <= val <= 24.0):
        raise ValueError("reader_font_size 必须是 13 到 24 之间的数字")
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f"{val:.1f}".rstrip("0").rstrip(".")


def normalize_reader_font_family(raw: Any) -> str:
    """Validate global reader font family ('sans' or 'serif')."""
    cleaned = str(raw or "").strip().lower()
    if cleaned not in VALID_READER_FONT_FAMILIES:
        raise ValueError(
            f"reader_font_family 必须是 {', '.join(VALID_READER_FONT_FAMILIES)} 之一"
        )
    return cleaned


def normalize_sync_max_items(raw: Any) -> str:
    """Validate per-source fetch limit (1..100)."""
    if isinstance(raw, bool) or raw is None:
        raise ValueError("sync_max_items 必须是 1 到 100 之间的整数")
    try:
        val = int(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise ValueError("sync_max_items 必须是 1 到 100 之间的整数") from exc
    if val < 1 or val > 100:
        raise ValueError("sync_max_items 必须是 1 到 100 之间的整数")
    return str(val)


def normalize_sync_max_age_days(raw: Any) -> str:
    """Validate article time window in days (0..3650, 0 means unlimited)."""
    if isinstance(raw, bool) or raw is None:
        raise ValueError("sync_max_age_days 必须是 0 到 3650 之间的整数（0 表示不限）")
    try:
        val = int(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise ValueError("sync_max_age_days 必须是 0 到 3650 之间的整数（0 表示不限）") from exc
    if val < 0 or val > 3650:
        raise ValueError("sync_max_age_days 必须是 0 到 3650 之间的整数（0 表示不限）")
    return str(val)


def normalize_blog_fulltext_mode(raw: Any) -> str:
    """Validate blog full-text extraction strategy."""
    cleaned = str(raw or "").strip().lower()
    if cleaned not in VALID_BLOG_FULLTEXT_MODES:
        raise ValueError(
            f"sync_blog_fulltext_mode 必须是 {', '.join(VALID_BLOG_FULLTEXT_MODES)} 之一"
        )
    return cleaned


def normalize_auto_sync_interval(raw: Any) -> str:
    """Validate non-WeChat auto-sync interval in minutes (0 or 5..1440)."""
    if isinstance(raw, bool) or raw is None:
        raise ValueError("auto_sync_interval_min 必须是 0（仅手动）或 5 到 1440 之间的分钟数")
    try:
        val = int(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "auto_sync_interval_min 必须是 0（仅手动）或 5 到 1440 之间的分钟数"
        ) from exc
    if val != 0 and (val < 5 or val > 1440):
        raise ValueError("auto_sync_interval_min 必须是 0（仅手动）或 5 到 1440 之间的分钟数")
    return str(val)


def normalize_shortcut_name(raw: str | None) -> str:
    """Sanitize a desktop shortcut label for Windows filenames."""
    cleaned = _ILLEGAL_WIN_FILENAME_RE.sub("", str(raw or "")).strip().rstrip(".")
    cleaned = cleaned[:64].strip().rstrip(".")
    return cleaned or DEFAULT_SHORTCUT_NAME


def normalize_close_behavior(raw: str | None) -> str:
    """Validate desktop window close button behavior."""
    cleaned = str(raw or "").strip().lower()
    if cleaned not in VALID_CLOSE_BEHAVIORS:
        raise ValueError(f"close_behavior 必须是 {', '.join(VALID_CLOSE_BEHAVIORS)} 之一")
    return cleaned


def normalize_skin_id(skin_id: str | None) -> str:
    """Normalize skin IDs, mapping legacy trademarked names to canonical IDs."""
    cleaned = (skin_id or "").strip().lower()
    if not cleaned:
        return "mail"
    return LEGACY_SKIN_MAP.get(cleaned, cleaned)


def normalize_skin_overrides(raw: Any) -> dict[str, dict[str, str]]:
    """Validate and normalize per-skin local appearance overrides.

    Accepts a JSON string or dict. Raises ValueError for malformed JSON or non-dict payloads.
    """
    if raw is None or raw == "":
        return {}
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise ValueError("skin_overrides 必须是合法的 JSON 对象") from exc
    elif isinstance(raw, dict):
        parsed = raw
    else:
        raise ValueError("skin_overrides 必须是对象或 JSON 字符串")

    if not isinstance(parsed, dict):
        raise ValueError("skin_overrides 必须是对象")

    normalized: dict[str, dict[str, str]] = {}
    for k, v in parsed.items():
        if not isinstance(v, dict):
            continue
        skin_key = normalize_skin_id(str(k))
        entry: dict[str, str] = {}
        for field in ALLOWED_OVERRIDE_FIELDS:
            val = v.get(field)
            if isinstance(val, str):
                trimmed = val.strip()
                if trimmed:
                    entry[field] = trimmed
        if entry:
            normalized[skin_key] = entry
    return normalized

FALLBACK_CLIP_SOURCE: dict[str, Any] = {
    "id": "clip_web",
    "platform": "clip",
    "name": "单篇精选剪藏",
    "alias": "专题参考资料",
    "handle": "单篇链接/摘录",
    "email": "clip@archive.local",
    "url": "",
    "config": {"manual_only": True},
    "enabled": True,
}


def _resolve_db_path(db_path: Path | None) -> Path:
    return db_path if db_path is not None else cfg.DB_PATH


def _normalize_source_entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    src_id = str(raw.get("id") or "").strip()
    platform = str(raw.get("platform") or "").strip()
    name = str(raw.get("name") or "").strip()
    if not src_id or not platform or not name:
        return None
    config_val = raw.get("config")
    if not isinstance(config_val, dict):
        config_val = {}
    return {
        "id": src_id,
        "platform": platform,
        "name": name,
        "alias": str(raw.get("alias") or name).strip(),
        "handle": str(raw.get("handle") or "").strip(),
        "email": str(raw.get("email") or "feed@digest.local").strip(),
        "url": str(raw.get("url") or "").strip(),
        "config": config_val,
        "enabled": bool(raw.get("enabled", True)),
    }


def _read_sources_json(path: Path) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if isinstance(payload, dict):
        items = payload.get("sources")
    elif isinstance(payload, list):
        items = payload
    else:
        return []
    if not isinstance(items, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in items:
        entry = _normalize_source_entry(item)
        if entry is not None:
            normalized.append(entry)
    return normalized


def load_seed_sources(sources_path: Path | None = None) -> list[dict[str, Any]]:
    """Load initial subscription sources by priority:

    1. Explicit sources_path argument (if provided and exists)
    2. LOOKBUSY_SOURCES_FILE (or legacy WORKFEED_SOURCES_FILE) environment variable (if set and file exists)
    3. config/sources.local.json (git-ignored personal subscriptions)
    4. config/sources.example.json (public generic demo sources)
    5. Built-in FALLBACK_CLIP_SOURCE
    """
    candidates: list[Path] = []
    if sources_path is not None:
        candidates.append(sources_path)
    env_file = (
        os.environ.get("LOOKBUSY_SOURCES_FILE")
        or os.environ.get("WORKFEED_SOURCES_FILE")
        or ""
    ).strip()
    if env_file:
        candidates.append(Path(env_file))
    candidates.append(cfg.LOCAL_SOURCES_PATH)
    candidates.append(cfg.EXAMPLE_SOURCES_PATH)

    for candidate in candidates:
        if candidate.is_file():
            loaded = _read_sources_json(candidate)
            if loaded:
                return loaded
    return [dict(FALLBACK_CLIP_SOURCE)]


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    target = _resolve_db_path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path | None = None) -> None:
    conn = get_conn(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                name TEXT NOT NULL,
                alias TEXT NOT NULL,
                handle TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT 'feed@digest.local',
                url TEXT NOT NULL DEFAULT '',
                config_json TEXT NOT NULL DEFAULT '{}',
                enabled INTEGER NOT NULL DEFAULT 1,
                last_synced_at TEXT DEFAULT '',
                last_error TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS articles (
                id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                platform TEXT NOT NULL,
                external_id TEXT DEFAULT '',
                url TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                content_text TEXT NOT NULL DEFAULT '',
                content_blocks_json TEXT NOT NULL DEFAULT '[]',
                images_json TEXT NOT NULL DEFAULT '[]',
                image_count INTEGER NOT NULL DEFAULT 0,
                word_count INTEGER NOT NULL DEFAULT 0,
                published_at TEXT NOT NULL DEFAULT '',
                fetched_at TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                is_starred INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_articles_pub
                ON articles(published_at DESC, fetched_at DESC);
            CREATE INDEX IF NOT EXISTS idx_articles_src_pub
                ON articles(source_id, published_at DESC);
            CREATE INDEX IF NOT EXISTS idx_articles_platform_pub
                ON articles(platform, published_at DESC);
            CREATE INDEX IF NOT EXISTS idx_articles_read_pub
                ON articles(is_read, published_at DESC);

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sync_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT DEFAULT '',
                status TEXT NOT NULL,
                added_count INTEGER NOT NULL DEFAULT 0,
                detail_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS installed_plugins (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL DEFAULT 'official',
                enabled INTEGER NOT NULL DEFAULT 1,
                config_json TEXT NOT NULL DEFAULT '{}',
                installed_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def seed_default_data(
    db_path: Path | None = None,
    sources_path: Path | None = None,
) -> None:
    conn = get_conn(db_path)
    try:
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'seeded_v1'"
        ).fetchone()
        if not row:
            ts = cfg.now_local_str()
            for s in load_seed_sources(sources_path):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO sources
                        (id, platform, name, alias, handle, email, url, config_json, enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["id"],
                        s["platform"],
                        s["name"],
                        s["alias"],
                        s["handle"],
                        s["email"],
                        s["url"],
                        json.dumps(s["config"], ensure_ascii=False),
                        1 if s.get("enabled", True) else 0,
                        ts,
                    ),
                )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('seeded_v1', '1')"
            )
        conn.commit()
    finally:
        conn.close()


def export_sources_to_file(
    output_path: Path | None = None,
    db_path: Path | None = None,
) -> Path:
    """Export current SQLite sources into a portable JSON config file."""
    target = output_path if output_path is not None else cfg.LOCAL_SOURCES_PATH
    conn = get_conn(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, platform, name, alias, handle, email, url, config_json, enabled
            FROM sources
            ORDER BY rowid ASC
            """
        ).fetchall()
    finally:
        conn.close()

    sources = [
        {
            "id": r["id"],
            "platform": r["platform"],
            "name": r["name"],
            "alias": r["alias"],
            "handle": r["handle"] or "",
            "email": r["email"] or "feed@digest.local",
            "url": r["url"] or "",
            "config": _safe_json_loads(r["config_json"], {}),
            "enabled": bool(r["enabled"]),
        }
        for r in rows
    ]
    payload = {"version": 1, "sources": sources}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def get_settings(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    out = dict(DEFAULT_SETTINGS)
    for r in rows:
        if r["key"] not in ("seeded_v1", "plugins_seeded_v1"):
            out[r["key"]] = r["value"]
    out["active_skin"] = normalize_skin_id(out.get("active_skin"))
    for key, validator in (
        ("sync_max_items", normalize_sync_max_items),
        ("sync_max_age_days", normalize_sync_max_age_days),
        ("sync_blog_fulltext_mode", normalize_blog_fulltext_mode),
        ("auto_sync_interval_min", normalize_auto_sync_interval),
        ("reader_font_size", normalize_reader_font_size),
        ("reader_font_family", normalize_reader_font_family),
    ):
        try:
            out[key] = validator(out.get(key))
        except ValueError:
            out[key] = DEFAULT_SETTINGS[key]
    try:
        overrides = normalize_skin_overrides(out.get("skin_overrides"))
        out["skin_overrides"] = json.dumps(overrides, ensure_ascii=False, separators=(",", ":"))
    except ValueError:
        out["skin_overrides"] = "{}"
    return out


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (key, str(value)),
    )


def _safe_json_loads(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return fallback


def serialize_source(
    row: sqlite3.Row,
    counts: dict[str, tuple[int, int]] | None = None,
) -> dict[str, Any]:
    total, unread = (counts or {}).get(row["id"], (0, 0))
    return {
        "id": row["id"],
        "platform": row["platform"],
        "name": row["name"],
        "alias": row["alias"],
        "handle": row["handle"] or "",
        "email": row["email"] or "feed@digest.local",
        "url": row["url"] or "",
        "config": _safe_json_loads(row["config_json"], {}),
        "enabled": bool(row["enabled"]),
        "last_synced_at": row["last_synced_at"] or "",
        "last_error": row["last_error"] or "",
        "created_at": row["created_at"] or "",
        "article_count": total,
        "unread_count": unread,
    }


def serialize_article(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source_id": row["source_id"],
        "platform": row["platform"],
        "external_id": row["external_id"] or "",
        "url": row["url"],
        "title": row["title"],
        "author": row["author"] or "",
        "summary": row["summary"] or "",
        "content_text": row["content_text"] or "",
        "content_blocks": _safe_json_loads(row["content_blocks_json"], []),
        "images": _safe_json_loads(row["images_json"], []),
        "image_count": int(row["image_count"] or 0),
        "word_count": int(row["word_count"] or 0),
        "published_at": row["published_at"] or "",
        "fetched_at": row["fetched_at"] or "",
        "is_read": bool(row["is_read"]),
        "is_starred": bool(row["is_starred"]),
    }


def _main() -> None:
    parser = argparse.ArgumentParser(description="LookBusy Reader database utilities")
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export-local", help="Export SQLite sources to JSON config")
    exp.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Destination path (default: config/sources.local.json)",
    )
    exp.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Source SQLite database path (default: data/workfeed.db)",
    )
    args = parser.parse_args()
    if args.command == "export-local":
        out = export_sources_to_file(output_path=args.output, db_path=args.db)
        print(f"Exported sources to: {out}")


if __name__ == "__main__":
    _main()

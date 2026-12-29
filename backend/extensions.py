"""Offline hot-pluggable plugin (P1) and runtime custom skin pack (S1) manager."""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import sqlite3
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from backend import config as cfg
from backend.db import VALID_BUILTIN_SKINS, set_setting

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
ALLOWED_PLUGIN_ASSETS: dict[str, str] = {
    "main.js": "application/javascript; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "manifest.json": "application/json; charset=utf-8",
    "icon.png": "image/png",
}
ALLOWED_SKIN_ASSETS: dict[str, str] = {
    "theme.css": "text/css; charset=utf-8",
    "manifest.json": "application/json; charset=utf-8",
    "icon.png": "image/png",
}
ALLOWED_SKIN_LAYOUTS: tuple[str, ...] = ("mono", "mono-dark", "mono-light", "mail", "docs", "writer")
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_ZIP_FILES = 40
MAX_ZIP_UNCOMPRESSED = 12 * 1024 * 1024
_PLUGIN_SEED_KEY = "plugins_seeded_v1"


def validate_slug(raw: str | None) -> str:
    cleaned = str(raw or "").strip().lower()
    if not SLUG_RE.match(cleaned):
        raise ValueError(f"无效的标识符：{raw!r}（仅允许小写字母、数字、- 和 _）")
    return cleaned


def _read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _safe_json_loads(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return fallback


def _decode_base64_zip(raw: str) -> bytes:
    cleaned = raw.strip()
    if "," in cleaned and cleaned.lower().startswith("data:"):
        cleaned = cleaned.split(",", 1)[1]
    try:
        blob = base64.b64decode(cleaned, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("无效的 ZIP Base64 数据") from exc
    if not blob:
        raise ValueError("上传的 ZIP 文件为空")
    if len(blob) > MAX_IMPORT_BYTES:
        raise ValueError("导入包超过 5 MB 大小限制")
    return blob


def _extract_zip_entries(zip_bytes: bytes, allowed_names: set[str]) -> dict[str, bytes]:
    """Safely extract whitelisted flat files from a zip archive.

    Rejects path traversal, absolute paths, symlinks, excessive entry counts,
    and zip bombs. Supports an optional single top-level wrapper folder.
    """
    if len(zip_bytes) > MAX_IMPORT_BYTES:
        raise ValueError("导入包超过 5 MB 大小限制")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except zipfile.BadZipFile as exc:
        raise ValueError("无法解析 ZIP 压缩包") from exc

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if not infos:
            raise ValueError("ZIP 压缩包为空")
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"ZIP 文件数量超过限制（最多 {MAX_ZIP_FILES} 个）")

        total_size = 0
        normalized_paths: list[tuple[zipfile.ZipInfo, tuple[str, ...]]] = []
        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or name.startswith("\\") or ":" in name:
                raise ValueError(f"ZIP 包含不安全的绝对路径：{info.filename}")
            p = PurePosixPath(name)
            if any(part in ("", ".", "..") for part in p.parts):
                raise ValueError(f"ZIP 包含不安全路径：{info.filename}")
            # Reject symlinks
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise ValueError(f"ZIP 不允许包含符号链接：{info.filename}")
            total_size += max(0, int(info.file_size))
            if total_size > MAX_ZIP_UNCOMPRESSED:
                raise ValueError("ZIP 解压体积超过安全限制")
            normalized_paths.append((info, p.parts))

        # Detect optional single top-level directory wrapper
        top_dirs = {parts[0] for _, parts in normalized_paths if len(parts) >= 2}
        has_root_file = any(len(parts) == 1 for _, parts in normalized_paths)
        strip_prefix = len(top_dirs) == 1 and not has_root_file

        extracted: dict[str, bytes] = {}
        for info, parts in normalized_paths:
            rel_parts = parts[1:] if strip_prefix else parts
            if len(rel_parts) != 1:
                continue
            fname = rel_parts[0]
            if fname in allowed_names:
                blob = zf.read(info)
                if len(blob) > MAX_IMPORT_BYTES:
                    raise ValueError(f"文件 {fname} 超过大小限制")
                extracted[fname] = blob
        return extracted


def _copy_dir_contents(src: Path, dst: Path, allowed_names: set[str]) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.is_file() and item.name in allowed_names:
            shutil.copy2(item, dst / item.name)


# ---------------------------------------------------------------------------
# P1 Plugin Registry & Lifecycle
# ---------------------------------------------------------------------------


def _normalize_plugin_manifest(raw: dict[str, Any], fallback_id: str | None = None) -> dict[str, Any]:
    raw_id = raw.get("id") or fallback_id
    pid = validate_slug(str(raw_id) if raw_id is not None else "")
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("manifest.json 缺少 name 字段")
    version = str(raw.get("version") or "1.0.0").strip()[:32]
    description = str(raw.get("description") or "").strip()[:300]
    author = str(raw.get("author") or "").strip()[:80]
    shortcut_raw = raw.get("shortcut")
    shortcut: dict[str, str] | None = None
    if isinstance(shortcut_raw, dict) and shortcut_raw.get("key"):
        shortcut = {
            "key": str(shortcut_raw["key"]).strip()[:16],
            "label": str(shortcut_raw.get("label") or name).strip()[:40],
        }
    default_cfg = raw.get("defaultConfig")
    if not isinstance(default_cfg, dict):
        default_cfg = {}
    return {
        "id": pid,
        "name": name,
        "version": version,
        "description": description,
        "author": author,
        "defaultInstalled": bool(raw.get("defaultInstalled", False)),
        "defaultEnabled": bool(raw.get("defaultEnabled", True)),
        "shortcut": shortcut,
        "defaultConfig": default_cfg,
    }


def _scan_catalog_plugins() -> dict[str, tuple[Path, dict[str, Any]]]:
    catalog: dict[str, tuple[Path, dict[str, Any]]] = {}
    cat_dir = cfg.PLUGINS_CATALOG_DIR
    if not cat_dir.is_dir():
        return catalog
    for entry in sorted(cat_dir.iterdir()):
        if not entry.is_dir():
            continue
        mf_path = entry / "manifest.json"
        js_path = entry / "main.js"
        if not mf_path.is_file() or not js_path.is_file():
            continue
        raw = _read_json_file(mf_path)
        if not raw:
            continue
        try:
            mf = _normalize_plugin_manifest(raw, fallback_id=entry.name)
        except ValueError:
            continue
        catalog[mf["id"]] = (entry, mf)
    return catalog


def _serialize_plugin_item(
    mf: dict[str, Any],
    *,
    source: str,
    installed: bool,
    enabled: bool,
    config: dict[str, Any] | None,
    has_styles: bool,
    installed_at: str = "",
) -> dict[str, Any]:
    merged_cfg = dict(mf["defaultConfig"])
    if isinstance(config, dict):
        merged_cfg.update(config)
    return {
        "id": mf["id"],
        "name": mf["name"],
        "version": mf["version"],
        "description": mf["description"],
        "author": mf["author"],
        "source": source,
        "installed": installed,
        "enabled": enabled,
        "has_styles": has_styles,
        "shortcut": mf["shortcut"],
        "default_config": mf["defaultConfig"],
        "config": merged_cfg,
        "installed_at": installed_at,
        "dir_hint": f"data/plugins/{mf['id']}/",
    }


def ensure_default_plugins_seeded(conn: sqlite3.Connection) -> None:
    """Install default official offline plugins exactly once (idempotent)."""
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (_PLUGIN_SEED_KEY,)
    ).fetchone()
    if row and row["value"] == "1":
        return

    user_dir = cfg.get_user_plugins_dir()
    user_dir.mkdir(parents=True, exist_ok=True)
    catalog = _scan_catalog_plugins()
    ts = cfg.now_local_str()

    for pid, (src_dir, mf) in catalog.items():
        if not mf["defaultInstalled"]:
            continue
        dst_dir = user_dir / pid
        if not dst_dir.is_dir():
            _copy_dir_contents(src_dir, dst_dir, set(ALLOWED_PLUGIN_ASSETS))
        conn.execute(
            """
            INSERT OR IGNORE INTO installed_plugins (id, source, enabled, config_json, installed_at)
            VALUES (?, 'official', ?, ?, ?)
            """,
            (
                pid,
                1 if mf["defaultEnabled"] else 0,
                json.dumps(mf["defaultConfig"], ensure_ascii=False),
                ts,
            ),
        )

    set_setting(conn, _PLUGIN_SEED_KEY, "1")
    conn.commit()


def list_plugins(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    user_dir = cfg.get_user_plugins_dir()
    user_dir.mkdir(parents=True, exist_ok=True)
    catalog_map = _scan_catalog_plugins()

    rows = conn.execute(
        "SELECT id, source, enabled, config_json, installed_at FROM installed_plugins ORDER BY installed_at ASC, id ASC"
    ).fetchall()
    db_map: dict[str, sqlite3.Row] = {r["id"]: r for r in rows}

    installed_items: list[dict[str, Any]] = []
    seen_installed: set[str] = set()
    dirty = False

    # 1. Reconcile installed folders on disk
    for entry in sorted(user_dir.iterdir()):
        if not entry.is_dir():
            continue
        mf_path = entry / "manifest.json"
        js_path = entry / "main.js"
        if not mf_path.is_file() or not js_path.is_file():
            continue
        raw = _read_json_file(mf_path)
        if not raw:
            continue
        try:
            mf = _normalize_plugin_manifest(raw, fallback_id=entry.name)
        except ValueError:
            continue
        pid = mf["id"]
        seen_installed.add(pid)
        db_row = db_map.get(pid)
        if db_row is None:
            # Drop-in manual plugin folder: auto-register disabled by default until user enables it
            ts = cfg.now_local_str()
            source = "official" if pid in catalog_map else "local"
            conn.execute(
                """
                INSERT OR IGNORE INTO installed_plugins (id, source, enabled, config_json, installed_at)
                VALUES (?, ?, 0, ?, ?)
                """,
                (pid, source, json.dumps(mf["defaultConfig"], ensure_ascii=False), ts),
            )
            dirty = True
            enabled = False
            cfg_dict = dict(mf["defaultConfig"])
            installed_at = ts
        else:
            source = str(db_row["source"] or ("official" if pid in catalog_map else "local"))
            enabled = bool(db_row["enabled"])
            cfg_dict = _safe_json_loads(db_row["config_json"], {})
            installed_at = str(db_row["installed_at"] or "")

        installed_items.append(
            _serialize_plugin_item(
                mf,
                source=source,
                installed=True,
                enabled=enabled,
                config=cfg_dict,
                has_styles=(entry / "styles.css").is_file(),
                installed_at=installed_at,
            )
        )

    # 2. Remove orphaned DB rows whose folder was removed on disk
    for pid in list(db_map.keys()):
        if pid not in seen_installed:
            conn.execute("DELETE FROM installed_plugins WHERE id = ?", (pid,))
            dirty = True

    if dirty:
        conn.commit()

    # 3. Build catalog list (only uninstalled official plugins)
    catalog_items: list[dict[str, Any]] = []
    for pid, (src_dir, mf) in catalog_map.items():
        if pid in seen_installed:
            continue
        catalog_items.append(
            _serialize_plugin_item(
                mf,
                source="official",
                installed=False,
                enabled=False,
                config=mf["defaultConfig"],
                has_styles=(src_dir / "styles.css").is_file(),
            )
        )

    return {"installed": installed_items, "catalog": catalog_items}


def install_catalog_plugin(conn: sqlite3.Connection, plugin_id: str) -> dict[str, Any]:
    pid = validate_slug(plugin_id)
    catalog_map = _scan_catalog_plugins()
    if pid not in catalog_map:
        raise FileNotFoundError(f"官方插件目录中不存在：{pid}")

    src_dir, mf = catalog_map[pid]
    dst_dir = cfg.get_user_plugins_dir() / pid
    _copy_dir_contents(src_dir, dst_dir, set(ALLOWED_PLUGIN_ASSETS))
    ts = cfg.now_local_str()
    conn.execute(
        """
        INSERT OR REPLACE INTO installed_plugins (id, source, enabled, config_json, installed_at)
        VALUES (?, 'official', 1, ?, ?)
        """,
        (pid, json.dumps(mf["defaultConfig"], ensure_ascii=False), ts),
    )
    conn.commit()
    return _serialize_plugin_item(
        mf,
        source="official",
        installed=True,
        enabled=True,
        config=mf["defaultConfig"],
        has_styles=(dst_dir / "styles.css").is_file(),
        installed_at=ts,
    )


def import_local_plugin(
    conn: sqlite3.Connection,
    *,
    zip_base64: str | None = None,
    manifest: dict[str, Any] | None = None,
    main_js: str | None = None,
    styles_css: str | None = None,
) -> dict[str, Any]:
    files_to_write: dict[str, bytes] = {}
    raw_manifest: dict[str, Any] | None = None

    if zip_base64:
        zip_bytes = _decode_base64_zip(zip_base64)
        extracted = _extract_zip_entries(zip_bytes, set(ALLOWED_PLUGIN_ASSETS))
        if "manifest.json" not in extracted:
            raise ValueError("插件 ZIP 缺少 manifest.json")
        if "main.js" not in extracted or not extracted["main.js"].strip():
            raise ValueError("插件 ZIP 缺少非空的 main.js")
        try:
            parsed_mf = json.loads(extracted["manifest.json"].decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError("manifest.json 不是有效的 UTF-8 JSON") from exc
        if not isinstance(parsed_mf, dict):
            raise ValueError("manifest.json 必须是 JSON 对象")
        raw_manifest = parsed_mf
        files_to_write = extracted
    elif manifest is not None:
        if not isinstance(manifest, dict):
            raise ValueError("manifest 必须是对象")
        raw_manifest = dict(manifest)
        js_text = main_js if main_js is not None else raw_manifest.pop("mainJs", None)
        css_text = styles_css if styles_css is not None else raw_manifest.pop("stylesCss", None)
        if not isinstance(js_text, str) or not js_text.strip():
            raise ValueError("导入插件必须包含非空的 main.js 源码")
        files_to_write["main.js"] = js_text.encode("utf-8")
        if isinstance(css_text, str) and css_text.strip():
            files_to_write["styles.css"] = css_text.encode("utf-8")
    else:
        raise ValueError("请提供插件 .zip 包或 manifest + main.js 内容")

    mf = _normalize_plugin_manifest(raw_manifest)
    pid = mf["id"]
    clean_manifest_bytes = json.dumps(
        {
            "id": mf["id"],
            "name": mf["name"],
            "version": mf["version"],
            "description": mf["description"],
            "author": mf["author"],
            "shortcut": mf["shortcut"],
            "defaultConfig": mf["defaultConfig"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    files_to_write["manifest.json"] = clean_manifest_bytes

    dst_dir = cfg.get_user_plugins_dir() / pid
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    for fname, blob in files_to_write.items():
        if fname in ALLOWED_PLUGIN_ASSETS:
            (dst_dir / fname).write_bytes(blob)

    ts = cfg.now_local_str()
    conn.execute(
        """
        INSERT OR REPLACE INTO installed_plugins (id, source, enabled, config_json, installed_at)
        VALUES (?, 'local', 1, ?, ?)
        """,
        (pid, json.dumps(mf["defaultConfig"], ensure_ascii=False), ts),
    )
    conn.commit()
    return _serialize_plugin_item(
        mf,
        source="local",
        installed=True,
        enabled=True,
        config=mf["defaultConfig"],
        has_styles=(dst_dir / "styles.css").is_file(),
        installed_at=ts,
    )


def update_plugin(
    conn: sqlite3.Connection,
    plugin_id: str,
    *,
    enabled: bool | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pid = validate_slug(plugin_id)
    row = conn.execute(
        "SELECT id, source, enabled, config_json, installed_at FROM installed_plugins WHERE id = ?",
        (pid,),
    ).fetchone()
    if row is None:
        raise FileNotFoundError(f"插件未安装：{pid}")

    pdir = cfg.get_user_plugins_dir() / pid
    raw = _read_json_file(pdir / "manifest.json")
    if not raw:
        raise FileNotFoundError(f"插件清单缺失：{pid}")
    mf = _normalize_plugin_manifest(raw, fallback_id=pid)

    next_enabled = bool(row["enabled"]) if enabled is None else bool(enabled)
    current_cfg = _safe_json_loads(row["config_json"], {})
    if not isinstance(current_cfg, dict):
        current_cfg = {}
    if config is not None:
        if not isinstance(config, dict):
            raise ValueError("config 必须是对象")
        current_cfg.update(config)

    conn.execute(
        "UPDATE installed_plugins SET enabled = ?, config_json = ? WHERE id = ?",
        (
            1 if next_enabled else 0,
            json.dumps(current_cfg, ensure_ascii=False),
            pid,
        ),
    )
    conn.commit()
    return _serialize_plugin_item(
        mf,
        source=str(row["source"] or "local"),
        installed=True,
        enabled=next_enabled,
        config=current_cfg,
        has_styles=(pdir / "styles.css").is_file(),
        installed_at=str(row["installed_at"] or ""),
    )


def uninstall_plugin(conn: sqlite3.Connection, plugin_id: str) -> dict[str, Any]:
    pid = validate_slug(plugin_id)
    pdir = (cfg.get_user_plugins_dir() / pid).resolve()
    base = cfg.get_user_plugins_dir().resolve()
    if base not in pdir.parents:
        raise ValueError("非法插件路径")
    if pdir.is_dir():
        shutil.rmtree(pdir)
    conn.execute("DELETE FROM installed_plugins WHERE id = ?", (pid,))
    conn.commit()
    return {"ok": True, "uninstalled_id": pid}


def resolve_plugin_asset(plugin_id: str, filename: str) -> tuple[Path, str]:
    pid = validate_slug(plugin_id)
    if filename not in ALLOWED_PLUGIN_ASSETS:
        raise FileNotFoundError("不允许访问的插件资源")
    base = (cfg.get_user_plugins_dir() / pid).resolve()
    target = (base / filename).resolve()
    if base not in target.parents or not target.is_file():
        raise FileNotFoundError("插件资源不存在")
    return target, ALLOWED_PLUGIN_ASSETS[filename]


# ---------------------------------------------------------------------------
# S1 Custom Skin Packs
# ---------------------------------------------------------------------------


def _normalize_skin_manifest(raw: dict[str, Any], fallback_id: str | None = None) -> dict[str, Any]:
    raw_id = raw.get("id") or fallback_id
    sid = validate_slug(str(raw_id) if raw_id is not None else "")
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("皮肤 manifest.json 缺少 name 字段")
    short_label = str(raw.get("shortLabel") or name[:2]).strip()[:12]
    description = str(raw.get("description") or "").strip()[:240]
    color_scheme = "light" if str(raw.get("colorScheme") or "").strip().lower() == "light" else "dark"
    raw_layout = str(raw.get("baseLayout") or "mono").strip().lower()
    base_layout = raw_layout if raw_layout in ALLOWED_SKIN_LAYOUTS else "mono"

    badge_raw = raw.get("badge")
    if isinstance(badge_raw, dict):
        badge = {
            "bg": str(badge_raw.get("bg") or ("#2f4863" if color_scheme == "dark" else "#c8bc9f"))[:32],
            "fg": str(badge_raw.get("fg") or ("#f4f4f0" if color_scheme == "dark" else "#1f1d18"))[:32],
            "label": str(badge_raw.get("label") or name[:1])[:2],
        }
        if badge_raw.get("border"):
            badge["border"] = str(badge_raw["border"])[:64]
    else:
        badge = {
            "bg": "#2f4863" if color_scheme == "dark" else "#c8bc9f",
            "fg": "#f4f4f0" if color_scheme == "dark" else "#1f1d18",
            "label": name[:1],
        }

    css_vars_raw = raw.get("cssVars")
    css_vars: dict[str, str] = {}
    if isinstance(css_vars_raw, dict):
        for k, v in css_vars_raw.items():
            ks = str(k).strip()
            if ks.startswith("--") and re.match(r"^--[a-zA-Z0-9_-]{1,64}$", ks):
                css_vars[ks] = str(v).strip()[:160]

    return {
        "id": sid,
        "name": name,
        "shortLabel": short_label,
        "description": description,
        "colorScheme": color_scheme,
        "baseLayout": base_layout,
        "badge": badge,
        "cssVars": css_vars,
    }


def _scan_skins_dir(directory: Path, *, source: str, installed: bool) -> dict[str, tuple[Path, dict[str, Any]]]:
    out: dict[str, tuple[Path, dict[str, Any]]] = {}
    if not directory.is_dir():
        return out
    for entry in sorted(directory.iterdir()):
        if not entry.is_dir():
            continue
        mf_path = entry / "manifest.json"
        if not mf_path.is_file():
            continue
        raw = _read_json_file(mf_path)
        if not raw:
            continue
        try:
            mf = _normalize_skin_manifest(raw, fallback_id=entry.name)
        except ValueError:
            continue
        if mf["id"] in VALID_BUILTIN_SKINS:
            continue
        mf["source"] = source
        mf["installed"] = installed
        out[mf["id"]] = (entry, mf)
    return out


def _serialize_skin_item(entry_dir: Path, mf: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": mf["id"],
        "name": mf["name"],
        "shortLabel": mf["shortLabel"],
        "description": mf["description"],
        "colorScheme": mf["colorScheme"],
        "baseLayout": mf["baseLayout"],
        "badge": mf["badge"],
        "cssVars": mf["cssVars"],
        "hasThemeCss": (entry_dir / "theme.css").is_file(),
        "hasIcon": (entry_dir / "icon.png").is_file(),
        "source": mf.get("source", "custom"),
        "installed": bool(mf.get("installed", False)),
        "dir_hint": f"data/skins/{mf['id']}/",
    }


def list_custom_skins() -> dict[str, list[dict[str, Any]]]:
    user_dir = cfg.get_user_skins_dir()
    user_dir.mkdir(parents=True, exist_ok=True)
    catalog_map = _scan_skins_dir(cfg.SKINS_CATALOG_DIR, source="catalog", installed=False)
    installed_map = _scan_skins_dir(user_dir, source="custom", installed=True)

    installed_items = [
        _serialize_skin_item(d, mf) for d, mf in installed_map.values()
    ]
    catalog_items = [
        _serialize_skin_item(d, mf)
        for sid, (d, mf) in catalog_map.items()
        if sid not in installed_map
    ]
    return {"installed": installed_items, "catalog": catalog_items}


def is_known_skin_id(skin_id: str) -> bool:
    if skin_id == "app" or skin_id in VALID_BUILTIN_SKINS:
        return True
    try:
        sid = validate_slug(skin_id)
    except ValueError:
        return False
    return (
        (cfg.get_user_skins_dir() / sid / "manifest.json").is_file()
        or (cfg.SKINS_CATALOG_DIR / sid / "manifest.json").is_file()
    )


def install_catalog_skin(skin_id: str) -> dict[str, Any]:
    sid = validate_slug(skin_id)
    catalog_map = _scan_skins_dir(cfg.SKINS_CATALOG_DIR, source="catalog", installed=False)
    if sid not in catalog_map:
        raise FileNotFoundError(f"皮肤包目录中不存在：{sid}")
    src_dir, mf = catalog_map[sid]
    dst_dir = cfg.get_user_skins_dir() / sid
    _copy_dir_contents(src_dir, dst_dir, set(ALLOWED_SKIN_ASSETS))
    mf["source"] = "custom"
    mf["installed"] = True
    return _serialize_skin_item(dst_dir, mf)


def import_custom_skin(
    *,
    zip_base64: str | None = None,
    manifest: dict[str, Any] | None = None,
    css: str | None = None,
) -> dict[str, Any]:
    files_to_write: dict[str, bytes] = {}
    raw_manifest: dict[str, Any] | None = None

    if zip_base64:
        zip_bytes = _decode_base64_zip(zip_base64)
        extracted = _extract_zip_entries(zip_bytes, set(ALLOWED_SKIN_ASSETS))
        if "manifest.json" not in extracted:
            raise ValueError("皮肤包 ZIP 缺少 manifest.json")
        try:
            parsed_mf = json.loads(extracted["manifest.json"].decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError("manifest.json 不是有效的 UTF-8 JSON") from exc
        if not isinstance(parsed_mf, dict):
            raise ValueError("manifest.json 必须是 JSON 对象")
        raw_manifest = parsed_mf
        files_to_write = extracted
    elif manifest is not None:
        if not isinstance(manifest, dict):
            raise ValueError("manifest 必须是对象")
        raw_manifest = dict(manifest)
        css_text = css if css is not None else raw_manifest.pop("themeCss", None)
        if isinstance(css_text, str) and css_text.strip():
            files_to_write["theme.css"] = css_text.encode("utf-8")
    else:
        raise ValueError("请提供皮肤包 .zip 或 manifest JSON")

    mf = _normalize_skin_manifest(raw_manifest)
    sid = mf["id"]
    if sid in VALID_BUILTIN_SKINS or sid == "app":
        raise ValueError(f"皮肤 ID '{sid}' 与内置皮肤冲突，请更换 ID")
    if not mf["cssVars"] and "theme.css" not in files_to_write:
        raise ValueError("皮肤包必须提供 cssVars 或 theme.css")

    files_to_write["manifest.json"] = json.dumps(
        {
            "id": mf["id"],
            "name": mf["name"],
            "shortLabel": mf["shortLabel"],
            "description": mf["description"],
            "colorScheme": mf["colorScheme"],
            "baseLayout": mf["baseLayout"],
            "badge": mf["badge"],
            "cssVars": mf["cssVars"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    dst_dir = cfg.get_user_skins_dir() / sid
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    for fname, blob in files_to_write.items():
        if fname in ALLOWED_SKIN_ASSETS:
            (dst_dir / fname).write_bytes(blob)

    mf["source"] = "custom"
    mf["installed"] = True
    return _serialize_skin_item(dst_dir, mf)


def uninstall_custom_skin(skin_id: str) -> dict[str, Any]:
    sid = validate_slug(skin_id)
    if sid in VALID_BUILTIN_SKINS:
        raise ValueError("内置皮肤不可卸载")
    sdir = (cfg.get_user_skins_dir() / sid).resolve()
    base = cfg.get_user_skins_dir().resolve()
    if base not in sdir.parents:
        raise ValueError("非法皮肤路径")
    if sdir.is_dir():
        shutil.rmtree(sdir)
    return {"ok": True, "uninstalled_id": sid}


def resolve_skin_asset(skin_id: str, filename: str) -> tuple[Path, str]:
    sid = validate_slug(skin_id)
    if filename not in ALLOWED_SKIN_ASSETS:
        raise FileNotFoundError("不允许访问的皮肤资源")
    base = (cfg.get_user_skins_dir() / sid).resolve()
    target = (base / filename).resolve()
    if base not in target.parents or not target.is_file():
        raise FileNotFoundError("皮肤资源不存在")
    return target, ALLOWED_SKIN_ASSETS[filename]

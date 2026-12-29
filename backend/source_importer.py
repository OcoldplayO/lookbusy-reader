"""Unified source auto-detection, deduplication, verification, and batch/OPML/JSON importers."""

from __future__ import annotations

import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from typing import Any, Callable
from urllib.parse import urlparse, urlunparse

import feedparser

from backend.config import make_http_client
from backend.fetchers.reddit import normalize_reddit_rss
from backend.fetchers.rss import discover_rss_url, discover_rss_with_meta
from backend.fetchers.wechat_weread import fetch_single_wechat_article, resolve_weread_book_id
from backend.fetchers.x_guest import API_BASE, FALLBACK_IDS, GQL_FEATURE_USER, WEB_BEARER

SUPPORTED_PLATFORMS: tuple[str, ...] = ("blog", "x", "wechat", "threads", "reddit", "clip")

_X_RESERVED_PATHS = frozenset(
    {
        "home",
        "explore",
        "search",
        "settings",
        "i",
        "intent",
        "messages",
        "notifications",
        "compose",
        "login",
        "signup",
    }
)
_X_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,30}$")
_THREADS_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.]{1,30}$")
_DOMAIN_LIKE_RE = re.compile(
    r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?:[/:?#]\S*)?$"
)
_WECHAT_BOOK_ID_RE = re.compile(r"^MP_WXS_\d{6,}$")
_BARE_AT_HANDLE_RE = re.compile(r"^@[A-Za-z0-9_]{1,30}$")
_REDDIT_PATH_RE = re.compile(r"^/?(r|u|user)/([A-Za-z0-9_-]+)/?$", re.IGNORECASE)
_REDDIT_URL_RE = re.compile(
    r"reddit\.com/(r/[A-Za-z0-9_]+|user/[A-Za-z0-9_-]+|u/[A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
_X_URL_RE = re.compile(r"(?:x\.com|twitter\.com)/([A-Za-z0-9_]+)", re.IGNORECASE)
_THREADS_URL_RE = re.compile(r"threads\.(?:com|net)/@?([A-Za-z0-9_.]+)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Normalization & duplicate fingerprinting
# ---------------------------------------------------------------------------


def _normalize_url(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if not val.startswith(("http://", "https://")):
        val = "https://" + val
    parsed = urlparse(val)
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if not host:
        return val.lower().rstrip("/")
    netloc = host
    if parsed.port and not ((scheme == "https" and parsed.port == 443) or (scheme == "http" and parsed.port == 80)):
        netloc = f"{host}:{parsed.port}"
    path = (parsed.path or "").rstrip("/")
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def _extract_x_username(raw: str) -> str:
    val = (raw or "").strip()
    m = _X_URL_RE.search(val)
    uname = m.group(1) if m else val
    return uname.lstrip("@").strip()


def _extract_threads_username(raw: str) -> str:
    val = (raw or "").strip()
    m = _THREADS_URL_RE.search(val)
    uname = m.group(1) if m else val
    return uname.lstrip("@").strip()


def _extract_reddit_label(rss_or_url: str) -> str:
    m = _REDDIT_URL_RE.search(rss_or_url or "")
    if not m:
        return ""
    label = m.group(1)
    if label.lower().startswith("u/"):
        label = "user/" + label[2:]
    return label


def compute_source_fingerprints(
    platform: str,
    *,
    url: str = "",
    handle: str = "",
    config: dict[str, Any] | None = None,
    name: str = "",
) -> set[str]:
    p = (platform or "").strip().lower()
    cfg = config if isinstance(config, dict) else {}
    keys: set[str] = set()

    if p == "x":
        uname = str(cfg.get("username") or "").strip() or _extract_x_username(url or handle or name)
        uname = uname.lstrip("@").strip().lower()
        if uname:
            keys.add(f"x:{uname}")
    elif p == "threads":
        uname = str(cfg.get("username") or "").strip() or _extract_threads_username(url or handle or name)
        uname = uname.lstrip("@").strip().lower()
        if uname:
            keys.add(f"threads:{uname}")
    elif p == "reddit":
        candidate = str(cfg.get("rss_url") or url or handle or name).strip()
        if candidate:
            rss = normalize_reddit_rss(candidate)
            label = _extract_reddit_label(rss)
            if label:
                keys.add(f"reddit:{label.lower()}")
    elif p == "wechat":
        raw_bid = str(cfg.get("book_id") or "").strip()
        if not raw_bid:
            cand = resolve_weread_book_id(url or handle or "")
            if _WECHAT_BOOK_ID_RE.match(cand):
                raw_bid = cand
        if raw_bid:
            keys.add(f"wechat:{raw_bid.lower()}")
        elif handle.strip():
            keys.add(f"wechat:h:{handle.strip().lower()}")
    elif p == "blog":
        rss_url = str(cfg.get("rss_url") or "").strip()
        if rss_url:
            norm_rss = _normalize_url(rss_url)
            if norm_rss:
                keys.add(f"blog:{norm_rss}")
        if url.strip():
            norm_url = _normalize_url(url)
            if norm_url:
                keys.add(f"blog:{norm_url}")
    elif p == "clip":
        if url.strip():
            norm_url = _normalize_url(url)
            if norm_url:
                keys.add(f"clip:{norm_url}")
        elif name.strip():
            keys.add(f"clip:n:{name.strip().lower()}")
    return keys


def load_existing_fingerprints(conn: sqlite3.Connection) -> dict[str, str]:
    mapping: dict[str, str] = {}
    rows = conn.execute("SELECT platform, name, handle, url, config_json FROM sources").fetchall()
    for r in rows:
        try:
            cfg = json.loads(r["config_json"] or "{}")
            if not isinstance(cfg, dict):
                cfg = {}
        except ValueError:
            cfg = {}
        fps = compute_source_fingerprints(
            r["platform"],
            url=r["url"] or "",
            handle=r["handle"] or "",
            config=cfg,
            name=r["name"] or "",
        )
        for fp in fps:
            mapping.setdefault(fp, r["name"] or "")
    return mapping


def find_duplicate_name(fingerprints: set[str], existing: dict[str, str]) -> str | None:
    for fp in fingerprints:
        if fp in existing:
            return existing[fp]
    return None


# ---------------------------------------------------------------------------
# Auto-detection
# ---------------------------------------------------------------------------


def detect_platform_and_target(raw: str, explicit_platform: str = "auto") -> tuple[str, str]:
    val = (raw or "").strip()
    if not val:
        raise ValueError("请输入订阅源链接或账号标识")

    plat = (explicit_platform or "auto").strip().lower()
    if plat in SUPPORTED_PLATFORMS:
        return plat, val
    if plat != "auto":
        raise ValueError(f"不支持的平台类型：{explicit_platform}")

    low = val.lower()

    # 1. WeChat Official Account
    if val.startswith("MP_WXS_") or "mp.weixin.qq.com/" in low or "__biz=" in low:
        return "wechat", val

    # 2. Threads
    if low.startswith("threads:"):
        target = val.split(":", 1)[1].strip()
        if not target:
            raise ValueError("Threads 用户名不能为空")
        return "threads", target
    if _THREADS_URL_RE.search(val):
        return "threads", val

    # 3. X (Twitter)
    if low.startswith("x:") or low.startswith("twitter:"):
        target = val.split(":", 1)[1].strip()
        if not target:
            raise ValueError("X 用户名不能为空")
        return "x", target
    if _X_URL_RE.search(val) or _BARE_AT_HANDLE_RE.match(val):
        return "x", val

    # 4. Reddit
    if _REDDIT_URL_RE.search(val) or _REDDIT_PATH_RE.match(val):
        return "reddit", val

    # 5. Blog / RSS URL or domain-like string
    if (
        low.startswith(("http://", "https://"))
        or (not any(ch.isspace() for ch in val) and _DOMAIN_LIKE_RE.match(val))
    ):
        return "blog", val

    raise ValueError("无法识别输入格式，请粘贴完整链接或手动指定平台")


# ---------------------------------------------------------------------------
# Lightweight online reachability probes (never touch SQLite)
# ---------------------------------------------------------------------------


def probe_reddit_rss(rss_url: str) -> str:
    headers = {"User-Agent": "LookBusyReader/1.0 (local personal reader)"}
    try:
        with make_http_client(use_proxy=True, timeout=12.0, headers=headers) as client:
            resp = client.get(rss_url)
    except Exception as exc:
        raise ValueError(f"无法访问 Reddit RSS（{exc}）") from exc

    if resp.status_code in (403, 404, 410):
        raise ValueError(f"Reddit 子版块/用户不存在或不可访问（HTTP {resp.status_code}）")
    if resp.status_code >= 400:
        raise ValueError(f"Reddit 探测失败（HTTP {resp.status_code}）")

    feed = feedparser.parse(resp.content)
    title = str((feed.feed or {}).get("title") or "").strip()
    if feed.bozo and not feed.entries and not title:
        raise ValueError("Reddit RSS 内容无法解析")
    return title[:120]


def probe_x_account(username: str) -> str:
    """Best-effort X account existence probe.

    Raises ValueError only when the API explicitly reports the account does not exist.
    Returns a soft warning string on proxy/network/rate-limit errors so valid handles
    are never discarded due to transient Guest API limits.
    """
    user = username.lstrip("@").strip()
    soft_warn = "暂未能在线核验（将待首次刷新验证）"
    try:
        with make_http_client(use_proxy=True, timeout=8.0) as client:
            act = client.post(
                f"{API_BASE}/1.1/guest/activate.json",
                headers={"authorization": WEB_BEARER},
            )
            if act.status_code != 200:
                return soft_warn
            guest_token = (act.json() or {}).get("guest_token")
            if not guest_token:
                return soft_warn

            u_resp = client.get(
                f"{API_BASE}/graphql/{FALLBACK_IDS['UserByScreenName']}/UserByScreenName",
                headers={
                    "authorization": WEB_BEARER,
                    "content-type": "application/json",
                    "x-guest-token": guest_token,
                    "x-twitter-active-user": "yes",
                    "x-twitter-client-language": "en",
                },
                params={
                    "variables": json.dumps(
                        {"screen_name": user, "withSafetyModeUserFields": True},
                        separators=(",", ":"),
                    ),
                    "features": json.dumps(GQL_FEATURE_USER, separators=(",", ":")),
                },
            )
            if u_resp.status_code in (403, 429) or u_resp.status_code >= 500:
                return soft_warn
            if u_resp.status_code == 404:
                raise ValueError(f"未找到 X 账号 @{user}")
            if u_resp.status_code != 200:
                return soft_warn
            payload = u_resp.json() or {}
            user_node = (payload.get("data") or {}).get("user") or {}
            result = user_node.get("result") or {}
            if not result or result.get("__typename") == "UserUnavailable":
                raise ValueError(f"未找到或无法访问 X 账号 @{user}")
            if not result.get("rest_id"):
                raise ValueError(f"未找到 X 账号 @{user}")
            return ""
    except ValueError:
        raise
    except Exception:
        return soft_warn


def probe_threads_account(username: str) -> str:
    """Best-effort Threads account existence probe."""
    user = username.lstrip("@").strip()
    soft_warn = "暂未能在线核验（将待首次刷新验证）"
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        with make_http_client(use_proxy=True, timeout=8.0, headers=headers) as client:
            resp = client.get(f"https://www.threads.com/@{user}")
    except Exception:
        return soft_warn

    if resp.status_code == 404:
        raise ValueError(f"未找到 Threads 账号 @{user}")
    if resp.status_code in (403, 429) or resp.status_code >= 500:
        return soft_warn
    return ""


# ---------------------------------------------------------------------------
# Unified single-source resolver
# ---------------------------------------------------------------------------


def resolve_source_spec(
    raw_input: str,
    *,
    platform: str = "auto",
    name: str = "",
    alias: str = "",
    handle: str = "",
    email: str = "",
    explicit_rss_url: str = "",
    explicit_config: dict[str, Any] | None = None,
    enabled: bool = True,
    verify: bool = True,
    discover_rss_fn: Callable[[str], str] | None = None,
    discover_rss_meta_fn: Callable[[str], tuple[str, str, str]] = discover_rss_with_meta,
    fetch_wechat_fn: Callable[[str], dict[str, Any]] = fetch_single_wechat_article,
    probe_reddit_fn: Callable[[str], str] = probe_reddit_rss,
    probe_x_fn: Callable[[str], str] = probe_x_account,
    probe_threads_fn: Callable[[str], str] = probe_threads_account,
) -> dict[str, Any]:
    raw_name = (name or "").strip()
    raw_alias = (alias or "").strip()
    raw_handle = (handle or "").strip()
    raw_email = (email or "").strip()
    raw_input_clean = (raw_input or "").strip()

    fallback_target = raw_input_clean or raw_handle or raw_name
    if not fallback_target:
        raise ValueError("请至少填写名称、账号或链接")

    resolved_platform, target = detect_platform_and_target(fallback_target, platform)
    warning = ""
    reason = "已添加"
    config: dict[str, Any] = dict(explicit_config) if isinstance(explicit_config, dict) else {}
    out_name = raw_name
    out_handle = raw_handle
    out_email = raw_email or f"{resolved_platform}@digest.local"
    out_url = target

    if resolved_platform == "x":
        uname = _extract_x_username(target or raw_handle or raw_name)
        if not _X_USERNAME_RE.match(uname) or uname.lower() in _X_RESERVED_PATHS:
            raise ValueError(f"无法识别有效的 X 用户名：{target}")
        if verify:
            warning = probe_x_fn(uname)
            reason = "已添加（待首次刷新核验）" if warning else "已校验账号并添加"
        out_name = raw_name or f"@{uname}"
        if not out_name.startswith("@") and out_name.lower() == uname.lower():
            out_name = f"@{uname}"
        out_handle = raw_handle or uname
        out_url = f"https://x.com/{uname}"
        out_email = raw_email or f"{uname.lower()}@updates.local"
        config = {**config, "username": uname}

    elif resolved_platform == "threads":
        uname = _extract_threads_username(target or raw_handle or raw_name)
        if not _THREADS_USERNAME_RE.match(uname):
            raise ValueError(f"无法识别有效的 Threads 用户名：{target}")
        if verify:
            warning = probe_threads_fn(uname)
            reason = "已添加（待首次刷新核验）" if warning else "已校验账号并添加"
        out_name = raw_name or f"@{uname}"
        out_handle = raw_handle or uname
        out_url = f"https://www.threads.com/@{uname}"
        out_email = raw_email or f"{uname.lower()}@threads.local"
        config = {**config, "username": uname}

    elif resolved_platform == "reddit":
        candidate = (explicit_rss_url or target or raw_handle or raw_name).strip()
        rss_url = normalize_reddit_rss(candidate)
        label = _extract_reddit_label(rss_url)
        if not label:
            raise ValueError(f"无法识别有效的 Reddit 子版块或用户：{target}")
        feed_title = ""
        if verify:
            feed_title = probe_reddit_fn(rss_url)
            reason = "已校验 Reddit RSS 并添加"
        out_name = raw_name or feed_title or label
        out_handle = raw_handle or label
        out_url = rss_url.removesuffix("/.rss")
        out_email = raw_email or "reddit@updates.local"
        config = {**config, "rss_url": rss_url}

    elif resolved_platform == "wechat":
        candidate = str(config.get("book_id") or target or raw_handle or raw_name).strip()
        book_id = resolve_weread_book_id(candidate)
        if not _WECHAT_BOOK_ID_RE.match(book_id) and "mp.weixin.qq.com/s/" in target.lower():
            parsed = fetch_wechat_fn(target)
            if parsed.get("error") and not parsed.get("book_id"):
                raise ValueError(f"公众号文章识别失败：{parsed['error']}")
            if parsed.get("book_id"):
                book_id = str(parsed["book_id"]).strip()
            if not out_name and parsed.get("author"):
                out_name = str(parsed["author"]).strip()
            reason = "已从文章识别公众号并添加"
        if not _WECHAT_BOOK_ID_RE.match(book_id):
            raise ValueError("请提供有效的 MP_WXS_* 编号、含 __biz 的链接，或任意一篇公众号文章链接")
        out_name = out_name or book_id
        out_handle = raw_handle or book_id
        out_url = "" if target == book_id else (target if target.startswith(("http://", "https://")) else "")
        out_email = raw_email or "wechat@digest.local"
        config = {**config, "book_id": book_id}
        if reason == "已添加":
            reason = "已识别公众号并添加"

    elif resolved_platform == "blog":
        site_url = target or explicit_rss_url
        if not site_url:
            raise ValueError("请填写博客网址或 RSS 链接")
        if not site_url.startswith(("http://", "https://")):
            site_url = "https://" + site_url
        parsed_u = urlparse(site_url)
        host = (parsed_u.hostname or "").removeprefix("www.")
        if not host or "." not in host:
            raise ValueError(f"无法识别有效的博客网址：{target}")

        feed_title = ""
        rss_url = (explicit_rss_url or str(config.get("rss_url") or "")).strip()
        if rss_url and not rss_url.startswith(("http://", "https://")):
            rss_url = "https://" + rss_url
        final_url = site_url

        if verify:
            probe_target = rss_url or site_url
            try:
                if discover_rss_fn is not None:
                    discovered = discover_rss_fn(probe_target)
                    rss_url = (discovered or "").strip()
                else:
                    discovered, feed_title, resolved_final = discover_rss_meta_fn(probe_target)
                    rss_url = (discovered or "").strip()
                    if not explicit_rss_url and resolved_final:
                        final_url = resolved_final
            except Exception as exc:
                raise ValueError(f"无法访问该网址（{exc}）") from exc
            if not rss_url:
                raise ValueError("未在该网址检测到可用的 RSS/Atom 订阅源")
            reason = "已发现 RSS 并添加"

        out_url = site_url if explicit_rss_url else final_url
        if not out_url:
            out_url = rss_url
        rss_final = rss_url or out_url
        out_name = raw_name or feed_title or host
        out_handle = raw_handle or ("RSS + 正文提取" if config.get("fetch_fulltext", True) else "RSS 全文")
        out_email = raw_email or f"feed@{host}"
        config = {
            **config,
            "rss_url": rss_final,
            "fetch_fulltext": bool(config.get("fetch_fulltext", True)),
        }

    else:  # clip
        out_name = raw_name or "手动剪藏"
        out_handle = raw_handle or "手动剪藏"
        out_email = raw_email or "archive@clip.local"
        out_url = target if target.startswith(("http://", "https://")) else ""
        config = {**config, "manual_only": True}

    out_alias = raw_alias or f"{out_name}（周报）"
    fingerprints = compute_source_fingerprints(
        resolved_platform,
        url=out_url,
        handle=out_handle,
        config=config,
        name=out_name,
    )
    return {
        "platform": resolved_platform,
        "name": out_name,
        "alias": out_alias,
        "handle": out_handle,
        "email": out_email,
        "url": out_url,
        "config": config,
        "enabled": bool(enabled),
        "fingerprints": fingerprints,
        "warning": warning,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# Batch text, OPML, and JSON parsers
# ---------------------------------------------------------------------------


def parse_batch_lines(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for idx, line in enumerate((text or "").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        parts = [p.strip() for p in re.split(r"[|｜]", stripped)]
        target = parts[0] if parts else ""
        if not target:
            continue
        if len(parts) == 1:
            name, alias = "", ""
        elif len(parts) == 2:
            name, alias = "", parts[1]
        else:
            name = parts[1]
            alias = " | ".join(p for p in parts[2:] if p)
        entries.append(
            {
                "line": idx,
                "raw": stripped,
                "input": target,
                "name": name,
                "alias": alias,
            }
        )
    return entries


def _attr_ci(elem: ET.Element, key: str) -> str:
    target = key.lower()
    for k, v in elem.attrib.items():
        if k.lower() == target:
            return str(v or "").strip()
    return ""


def parse_opml_text(xml_text: str) -> list[dict[str, Any]]:
    cleaned = (xml_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("OPML 内容为空")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise ValueError(f"OPML XML 格式无效：{exc}") from exc

    items: list[dict[str, Any]] = []
    line_no = 0
    for elem in root.iter():
        tag = elem.tag.split("}", 1)[-1].lower()
        if tag != "outline":
            continue
        rss_url = _attr_ci(elem, "xmlUrl")
        if not rss_url:
            continue
        line_no += 1
        html_url = _attr_ci(elem, "htmlUrl") or rss_url
        name = _attr_ci(elem, "title") or _attr_ci(elem, "text")
        alias = _attr_ci(elem, "alias")
        items.append(
            {
                "line": line_no,
                "raw": rss_url,
                "platform": "blog",
                "input": html_url,
                "rss_url": rss_url,
                "name": name,
                "alias": alias,
            }
        )
    if not items:
        raise ValueError("OPML 中未找到任何包含 xmlUrl 的订阅项")
    return items


def parse_json_sources_text(json_text: str) -> list[dict[str, Any]]:
    cleaned = (json_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("JSON 内容为空")
    try:
        payload = json.loads(cleaned)
    except ValueError as exc:
        raise ValueError(f"JSON 格式无效：{exc}") from exc

    if isinstance(payload, dict):
        raw_list = payload.get("sources")
    elif isinstance(payload, list):
        raw_list = payload
    else:
        raise ValueError("JSON 需为订阅源数组或包含 sources 字段的对象")

    if not isinstance(raw_list, list) or not raw_list:
        raise ValueError("JSON 中未找到任何订阅源")

    items: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_list, start=1):
        if not isinstance(entry, dict):
            items.append(
                {
                    "line": idx,
                    "raw": str(entry)[:80],
                    "invalid": "条目必须是 JSON 对象",
                }
            )
            continue
        cfg_val = entry.get("config")
        if not isinstance(cfg_val, dict):
            cfg_val = {}
        url = str(entry.get("url") or "").strip()
        handle = str(entry.get("handle") or "").strip()
        name = str(entry.get("name") or "").strip()
        alias = str(entry.get("alias") or "").strip()
        email = str(entry.get("email") or "").strip()
        platform = str(entry.get("platform") or "auto").strip().lower()
        rss_url = str(cfg_val.get("rss_url") or "").strip()
        raw_input = url or rss_url or str(cfg_val.get("book_id") or "").strip() or handle or name
        items.append(
            {
                "line": idx,
                "raw": name or raw_input or f"#{idx}",
                "id": str(entry.get("id") or "").strip(),
                "platform": platform or "auto",
                "input": raw_input,
                "rss_url": rss_url,
                "name": name,
                "alias": alias,
                "handle": handle,
                "email": email,
                "config": cfg_val,
                "enabled": bool(entry.get("enabled", True)),
            }
        )
    return items

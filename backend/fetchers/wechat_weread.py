"""WeChat Official Account fetcher via WeRead Web (strictly direct, use_proxy=False).

Also includes:
- In-app local QR code login session manager (zero external QR services)
- Dedicated #js_content pure-text + image-URL metadata parser (zero image downloads during sync)
- Single WeChat article URL importer for catch-up & __biz auto-detection
"""

from __future__ import annotations

import base64
import html as html_lib
import io
import json
import re
import threading
import time
import uuid
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from bs4 import BeautifulSoup

from backend.config import (
    DEFAULT_UA,
    WEREAD_SESSION_PATH,
    format_timestamp,
    make_http_client,
)
from backend.fetchers.base import (
    FetchedArticle,
    blocks_to_plain_text,
    build_article,
    derive_short_title,
    extract_images_from_soup,
    plain_text_to_blocks,
    soup_to_blocks,
)

MP_BASE = "https://mp.weixin.qq.com"
WEREAD_BASE = "https://weread.qq.com"

_ERROR_MARKERS = (
    "该内容已被发布者删除",
    "参数错误",
    "环境异常",
    "此内容因违规无法查看",
)


# ---------------------------------------------------------------------------
# Session file helpers
# ---------------------------------------------------------------------------


def _load_session() -> dict[str, Any] | None:
    if not WEREAD_SESSION_PATH.exists():
        return None
    try:
        return json.loads(WEREAD_SESSION_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_session(vid: str, cookies: dict[str, str]) -> None:
    WEREAD_SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "vid": str(vid),
        "cookies": cookies,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    WEREAD_SESSION_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _weread_headers(cookies: dict[str, str] | None = None) -> dict[str, str]:
    h = {
        "User-Agent": DEFAULT_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Origin": WEREAD_BASE,
        "Referer": f"{WEREAD_BASE}/",
    }
    if cookies:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    return h


def _weread_verify_cookies(cookies: dict[str, str]) -> tuple[bool, str]:
    last_diag = ""
    try:
        with make_http_client(
            use_proxy=False,
            timeout=20.0,
            headers=_weread_headers(cookies),
        ) as client:
            r = client.get(f"{WEREAD_BASE}/web/shelf/sync", params={"userVid": "", "synckey": 0})
            if r.status_code == 200:
                data = r.json()
                code = int(data.get("errCode", data.get("errcode", 0)) or 0)
                if code == 0 and (
                    any(k in data for k in ("books", "bookProgress", "synckey", "archive", "removed"))
                    or "errCode" in data
                    or "errcode" in data
                ):
                    return True, "shelf/sync ok"
                last_diag = f"shelf/sync errCode={code}"
            else:
                last_diag = f"shelf/sync HTTP {r.status_code}"

            r2 = client.get(
                f"{WEREAD_BASE}/web/mp/articles",
                params={"bookId": "MP_WXS_2390036447", "offset": 0},
            )
            if r2.status_code == 200:
                d2 = r2.json()
                c2 = int(d2.get("errCode", d2.get("errcode", 0)) or 0)
                if c2 == 0:
                    return True, "mp/articles ok"
                last_diag += f" | mp/articles errCode={c2}"
            else:
                last_diag += f" | mp/articles HTTP {r2.status_code}"
    except Exception as exc:
        last_diag = f"{type(exc).__name__}: {exc}"
    return False, last_diag


def _weread_renew(cookies: dict[str, str]) -> dict[str, str] | None:
    if not cookies.get("wr_rt"):
        return None
    try:
        with make_http_client(
            use_proxy=False,
            timeout=20.0,
            headers={**_weread_headers(cookies), "Content-Type": "application/json"},
        ) as client:
            r = client.post(
                f"{WEREAD_BASE}/web/login/renewal",
                content=json.dumps({"rq": "%2Fweb%2Fbook%2Fread", "ql": True}, separators=(",", ":")),
            )
            updated = dict(cookies)
            new_skey = ""
            for c in client.cookies.jar:
                if c.name in ("wr_skey", "wr_vid", "wr_rt") and c.value:
                    updated[c.name] = c.value
                    if c.name == "wr_skey":
                        new_skey = c.value
            if not new_skey and r.status_code == 200:
                try:
                    rj = r.json()
                    for field in ("wr_skey", "skey", "token"):
                        val = rj.get(field) or (rj.get("data") or {}).get(field)
                        if isinstance(val, str) and val:
                            updated["wr_skey"] = val
                            new_skey = val
                            break
                except ValueError:
                    pass
            return updated if new_skey else None
    except Exception:
        return None


def _build_weread_candidates(
    raw_cookies: dict[str, str],
    vid: str,
    refresh_token: str,
    access_token: str = "",
) -> list[dict[str, str]]:
    base = dict(raw_cookies)
    if vid and not base.get("wr_vid"):
        base["wr_vid"] = str(vid)
    cands: list[dict[str, str]] = [dict(base)]
    skey_sources = [s for s in (base.get("wr_skey", ""), access_token, refresh_token) if s]
    if refresh_token:
        rt_enc = quote(refresh_token, safe="")
        rt_raw = unquote(refresh_token)
        for skey_val in skey_sources:
            for rt_val in (rt_enc, rt_raw):
                c = dict(base)
                c["wr_skey"] = skey_val
                c["wr_rt"] = rt_val
                cands.append(c)
    elif access_token:
        c = dict(base)
        c["wr_skey"] = access_token
        cands.append(c)
    uniq: list[dict[str, str]] = []
    seen: set[tuple[tuple[str, str], ...]] = set()
    for c in cands:
        key = tuple(sorted(c.items()))
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq


def get_wechat_status() -> dict[str, Any]:
    sess = _load_session()
    if not sess or not sess.get("cookies"):
        return {"valid": False, "vid": "", "saved_at": "", "detail": "未登录微信读书网页版"}
    cookies = dict(sess["cookies"])
    ok, diag = _weread_verify_cookies(cookies)
    if not ok:
        renewed = _weread_renew(cookies)
        if renewed:
            ok_r, diag_r = _weread_verify_cookies(renewed)
            if ok_r:
                _save_session(sess.get("vid", ""), renewed)
                return {
                    "valid": True,
                    "vid": str(sess.get("vid", "")),
                    "saved_at": sess.get("saved_at", ""),
                    "detail": f"已自动续期 ({diag_r})",
                }
            diag = f"续期失败: {diag_r}"
    return {
        "valid": ok,
        "vid": str(sess.get("vid", "")),
        "saved_at": sess.get("saved_at", ""),
        "detail": diag if ok else f"会话已失效: {diag}",
    }


# ---------------------------------------------------------------------------
# In-app QR login manager
# ---------------------------------------------------------------------------


def _make_qr_data_url(content: str) -> str:
    import qrcode

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=7,
        border=2,
    )
    qr.add_data(content)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


class WeReadQRManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._cancel_events: dict[str, threading.Event] = {}

    def start_session(self) -> dict[str, Any]:
        with self._lock:
            for ev in self._cancel_events.values():
                ev.set()
            self._cancel_events.clear()

        with make_http_client(use_proxy=False, timeout=20.0, headers=_weread_headers()) as client:
            r = client.get(f"{WEREAD_BASE}/api/auth/getLoginUid", timeout=20.0)
            if r.status_code != 200:
                raise RuntimeError(f"微信读书 getLoginUid HTTP {r.status_code}")
            data = r.json()
            uid = str(data.get("uid") or (data.get("data") or {}).get("uid") or "")
            if not uid:
                raise RuntimeError(f"微信读书未返回 uid: {data}")
            init_cookies = {c.name: c.value for c in client.cookies.jar}

        session_id = uuid.uuid4().hex[:12]
        qr_url = f"{WEREAD_BASE}/web/confirm?uid={uid}"
        qr_data_url = _make_qr_data_url(qr_url)
        cancel_ev = threading.Event()

        with self._lock:
            self._sessions[session_id] = {
                "session_id": session_id,
                "status": "pending",
                "message": "请使用微信扫一扫确认登录",
                "vid": "",
                "created_at": time.time(),
            }
            self._cancel_events[session_id] = cancel_ev

        t = threading.Thread(
            target=self._poll_worker,
            args=(session_id, uid, init_cookies, cancel_ev),
            daemon=True,
        )
        t.start()
        return {
            "session_id": session_id,
            "status": "pending",
            "qr_image": qr_data_url,
            "message": "请使用微信扫一扫确认登录",
        }

    def _set_state(self, session_id: str, status: str, message: str, vid: str = "") -> None:
        with self._lock:
            s = self._sessions.get(session_id)
            if s is not None:
                s["status"] = status
                s["message"] = message
                if vid:
                    s["vid"] = vid

    def _poll_worker(
        self,
        session_id: str,
        uid: str,
        init_cookies: dict[str, str],
        cancel_ev: threading.Event,
    ) -> None:
        deadline = time.time() + 180.0
        try:
            with make_http_client(
                use_proxy=False,
                timeout=75.0,
                headers=_weread_headers(),
                cookies=init_cookies,
            ) as client:
                login_data: dict[str, Any] | None = None
                while time.time() < deadline and not cancel_ev.is_set():
                    try:
                        lr = client.get(
                            f"{WEREAD_BASE}/api/auth/getLoginInfo",
                            params={"uid": uid, "otp": ""},
                            timeout=70.0,
                        )
                    except Exception:
                        time.sleep(1.5)
                        continue
                    if cancel_ev.is_set():
                        return
                    if lr.status_code != 200:
                        time.sleep(1.5)
                        continue
                    payload = lr.json()
                    inner = payload.get("data") or {}
                    if payload.get("succeed") or inner.get("succeed"):
                        login_data = {**payload, **inner}
                        break
                    lc = payload.get("logicCode")
                    if lc == 1:
                        self._set_state(session_id, "scanned", "已扫码，请在手机微信上点击确认…")
                    elif lc == "NEED_OTP":
                        self._set_state(session_id, "error", "账号要求验证码 (NEED_OTP)，暂不支持")
                        return
                    time.sleep(1.2)

                if cancel_ev.is_set():
                    return
                if not login_data:
                    self._set_state(session_id, "expired", "二维码已超时，请重新生成")
                    return

                vid = str(login_data.get("vid") or "")
                refresh_token = str(login_data.get("refreshToken") or "")
                access_token = str(login_data.get("accessToken") or "")
                raw_cookies = {c.name: c.value for c in client.cookies.jar}
                if not vid and raw_cookies.get("wr_vid"):
                    vid = raw_cookies["wr_vid"]

                verified_cookies: dict[str, str] | None = None
                last_diag = ""
                for cand in _build_weread_candidates(raw_cookies, vid, refresh_token, access_token):
                    ok, diag = _weread_verify_cookies(cand)
                    last_diag = diag
                    if ok:
                        verified_cookies = cand
                        break
                    renewed = _weread_renew(cand)
                    if renewed:
                        ok_r, diag_r = _weread_verify_cookies(renewed)
                        last_diag = f"after_renew: {diag_r}"
                        if ok_r:
                            verified_cookies = renewed
                            break

                if not verified_cookies:
                    self._set_state(session_id, "error", f"Cookie 校验未通过: {last_diag}")
                    return

                _save_session(vid, verified_cookies)
                self._set_state(session_id, "success", "登录成功并已保存本地会话", vid=vid)
        except Exception as exc:
            self._set_state(session_id, "error", f"扫码登录异常: {exc}")

    def poll_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            s = self._sessions.get(session_id)
            if s is None:
                return {
                    "session_id": session_id,
                    "status": "not_found",
                    "message": "登录会话不存在或已过期",
                    "vid": "",
                }
            return dict(s)


qr_manager = WeReadQRManager()


# ---------------------------------------------------------------------------
# URL & WeChat article HTML parsing
# ---------------------------------------------------------------------------


def build_mp_url_from_weread(original_id: str, review_id: str = "", book_id: str = "") -> str:
    """Fix WeRead '~' -> '_' token mismatch."""
    if original_id:
        tok = original_id.strip().replace("~", "_")
        return f"{MP_BASE}/s/{quote(tok, safe='')}"
    if review_id:
        tok = review_id.strip()
        prefix = f"{book_id}_" if book_id else ""
        if prefix and tok.startswith(prefix):
            tok = tok[len(prefix):]
        elif "_" in tok:
            tok = tok.split("_")[-1]
        tok = tok.replace("~", "_")
        return f"{MP_BASE}/s/{quote(tok, safe='')}"
    return ""


def resolve_weread_book_id(raw: str) -> str:
    val = (raw or "").strip()
    if val.startswith("MP_WXS_"):
        return val
    biz = ""
    if "__biz=" in val:
        qs = parse_qs(urlparse(val).query)
        biz = (qs.get("__biz") or [""])[0].strip()
    candidate = biz or val
    try:
        padded = candidate + "=" * (-len(candidate) % 4)
        decoded = base64.b64decode(padded).decode("ascii")
        if decoded.isdigit() and len(decoded) >= 6:
            return f"MP_WXS_{decoded}"
    except Exception:
        pass
    return val


def _extract_js_single_quoted(html_text: str, marker: str) -> str:
    idx = html_text.find(marker)
    if idx < 0:
        return ""
    pos = idx + len(marker)
    out: list[str] = []
    escaped = False
    while pos < len(html_text):
        ch = html_text[pos]
        if escaped:
            out.append("\\" + ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "'":
            return "".join(out)
        else:
            out.append(ch)
        pos += 1
    return ""


def _unescape_js_string(raw: str) -> str:
    def _repl_hex(m: re.Match[str]) -> str:
        try:
            return chr(int(m.group(1), 16))
        except ValueError:
            return m.group(0)

    def _repl_uni(m: re.Match[str]) -> str:
        try:
            return chr(int(m.group(1), 16))
        except ValueError:
            return m.group(0)

    text = re.sub(r"\\x([0-9a-fA-F]{2})", _repl_hex, raw)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", _repl_uni, text)
    text = (
        text.replace("\\n", "\n")
        .replace("\\r", "")
        .replace("\\t", "\t")
        .replace("\\'", "'")
        .replace('\\"', '"')
        .replace("\\\\", "\\")
    )
    return html_lib.unescape(text).strip()


def _extract_picture_page_urls(raw_html: str) -> list[str]:
    if "picture_page_info_list" not in raw_html:
        return []
    pic_block = raw_html.split("picture_page_info_list", 1)[1][:30000]
    urls: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"""cdn_url\s*:\s*(?:JsDecode\()?['"]([^'"]+)['"]""", pic_block):
        u = _unescape_js_string(m.group(1))
        if u.startswith("//"):
            u = "https:" + u
        if "mmbiz.qpic.cn" in u or "mmbiz.qlogo.cn" in u:
            u = u.replace("http://", "https://", 1)
        if u.startswith("https://") and u not in seen:
            seen.add(u)
            urls.append(u)
    return urls


def parse_wechat_article_html(raw_html: str, url: str) -> dict[str, Any]:
    soup = BeautifulSoup(raw_html, "lxml")

    # 1. Real publish time (supports both `var ct = "..."` and JS object `ct: '...'` / `create_time: '...'`)
    published_at = ""
    ct_match = re.search(
        r"""\b(?:var\s+)?(?:ct|ori_create_time|create_time|send_time)\s*[:=]\s*["']?(\d{9,11})["']?""",
        raw_html,
    )
    if ct_match:
        published_at = format_timestamp(int(ct_match.group(1)))

    # 2. Metadata: title, author, biz -> book_id
    title = ""
    title_el = soup.select_one("#activity-name")
    if title_el:
        title = title_el.get_text(" ", strip=True)
    if not title:
        og_t = soup.select_one('meta[property="og:title"]')
        if og_t and og_t.get("content"):
            title = html_lib.unescape(og_t["content"].strip())
    if not title:
        m_t = re.search(r"""\bvar\s+msg_title\s*=\s*["']([^"']+)["']""", raw_html)
        if m_t:
            title = _unescape_js_string(m_t.group(1))
    if title:
        # Unescape literal \n / \r sequences that WeChat embeds in og:title / 贴图 titles
        title = title.replace("\\n", "\n").replace("\\r", "").strip()

    author = ""
    author_el = soup.select_one("#js_name")
    if author_el:
        author = author_el.get_text(" ", strip=True)
    if not author:
        m_n = re.search(r"""\bvar\s+nickname\s*=\s*(?:htmlDecode\()?["']([^"']+)["']""", raw_html)
        if m_n:
            author = _unescape_js_string(m_n.group(1))

    book_id = ""
    if "__biz=" in url:
        book_id = resolve_weread_book_id(url)
    if not book_id.startswith("MP_WXS_"):
        m_biz = re.search(r"""\bvar\s+biz\s*=\s*["']([^"']+)["']""", raw_html)
        if m_biz:
            cand = resolve_weread_book_id(m_biz.group(1))
            if cand.startswith("MP_WXS_"):
                book_id = cand

    # 3. Dedicated #js_content extraction (NEVER blindly run trafilatura on 0-text image posts)
    js_content = soup.select_one("#js_content") or soup.select_one(".rich_media_content")
    if js_content is None:
        page_text = soup.get_text(" ", strip=True)
        for marker in _ERROR_MARKERS:
            if marker in page_text:
                return {"error": f"微信页面提示: {marker}", "published_at": published_at, "title": title, "author": author, "book_id": book_id, "blocks": [], "images": []}

    blocks: list[dict[str, str]] = []
    images: list[str] = []
    if js_content is not None:
        blocks = soup_to_blocks(js_content)
        images = extract_images_from_soup(js_content, url)

    # 4. Fallback for WeChat 贴图 / JsDecode HTML posts via content_noencode
    if not blocks:
        for marker in (
            "content_noencode: JsDecode('",
            "content_noencode: '",
            "content_noencode:'",
        ):
            raw_noencode = _extract_js_single_quoted(raw_html, marker)
            if raw_noencode:
                note_raw = _unescape_js_string(raw_noencode)
                if "<" in note_raw and ">" in note_raw:
                    frag = BeautifulSoup(note_raw, "lxml")
                    root = frag.body or frag
                    blocks = soup_to_blocks(root)
                    if not images:
                        images = extract_images_from_soup(root, url)
                else:
                    blocks = plain_text_to_blocks(note_raw)
                if blocks or images:
                    break

    if not images:
        images = _extract_picture_page_urls(raw_html)

    content_text = blocks_to_plain_text(blocks)
    if not blocks and not images:
        page_text = soup.get_text(" ", strip=True)
        for marker in _ERROR_MARKERS:
            if marker in page_text:
                return {"error": f"微信页面提示: {marker}", "published_at": published_at, "title": title, "author": author, "book_id": book_id, "blocks": [], "images": []}

    # Shorten overly long or multi-line 贴图 titles while keeping full text in blocks
    if (not title and content_text) or (
        title and ("\n" in title or (len(title) > 45 and content_text.startswith(title[:20])))
    ):
        title = derive_short_title(title if "\n" in title else content_text, 42)

    return {
        "title": title.strip(),
        "author": author.strip(),
        "book_id": book_id if book_id.startswith("MP_WXS_") else "",
        "published_at": published_at,
        "blocks": blocks,
        "content_text": content_text,
        "images": images,
        "image_count": len(images),
        "error": "",
    }


def fetch_single_wechat_article(url: str) -> dict[str, Any]:
    clean_url = url.strip()
    if not clean_url:
        return {"error": "链接为空", "blocks": [], "images": []}
    try:
        with make_http_client(
            use_proxy=False,
            timeout=22.0,
            headers={"Referer": f"{MP_BASE}/"},
        ) as client:
            r = client.get(clean_url)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}", "blocks": [], "images": []}
        return parse_wechat_article_html(r.text, clean_url)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}", "blocks": [], "images": []}


def _ensure_on_shelf(
    client: Any,
    cookies: dict[str, str],
    shelf_ids: set[str],
    book_id: str,
) -> tuple[bool, str]:
    if book_id in shelf_ids:
        return True, "已在书架"
    try:
        r = client.post(
            f"{WEREAD_BASE}/web/shelf/add",
            headers={**_weread_headers(cookies), "Content-Type": "application/json"},
            json={"bookIds": [book_id]},
        )
        if r.status_code != 200:
            return False, f"shelf/add HTTP {r.status_code}"
        data = r.json()
        code = int(data.get("errCode", data.get("errcode", 0)) or 0)
        if code == 0:
            shelf_ids.add(book_id)
            return True, "已自动加入书架"
        return False, f"shelf/add errCode={code}"
    except Exception as exc:
        return False, f"shelf/add 异常: {exc}"


def sync_wechat_sources(
    sources: list[dict[str, Any]],
    existing_map: dict[str, tuple[int, int, str]],
    max_per_oa: int = 5,
) -> dict[str, Any]:
    """Fetch articles for enabled WeChat OAs via WeRead Web (strictly direct connection).

    existing_map maps article url -> (word_count, image_count, published_at).
    """
    sess = _load_session()
    if not sess or not sess.get("cookies"):
        return {
            "ok": False,
            "need_login": True,
            "error": "未找到微信读书会话，请先在同步弹窗中扫码登录",
            "per_source": {},
        }

    cookies = dict(sess["cookies"])
    ok, _ = _weread_verify_cookies(cookies)
    if not ok:
        renewed = _weread_renew(cookies)
        if renewed:
            ok_r, _ = _weread_verify_cookies(renewed)
            if ok_r:
                cookies = renewed
                _save_session(sess.get("vid", ""), renewed)
                ok = True
    if not ok:
        return {
            "ok": False,
            "need_login": True,
            "error": "微信读书会话已失效，请重新扫码登录",
            "per_source": {},
        }

    per_source: dict[str, dict[str, Any]] = {}
    with make_http_client(
        use_proxy=False,
        timeout=25.0,
        headers=_weread_headers(cookies),
    ) as client:
        sr = client.get(f"{WEREAD_BASE}/web/shelf/sync", params={"userVid": "", "synckey": 0})
        shelf = sr.json() if sr.status_code == 200 else {}
        shelf_ids = {
            str(b.get("bookId", ""))
            for b in (shelf.get("books") or [])
            if str(b.get("bookId", "")).startswith("MP_WXS_")
        }

        for src in sources:
            sid = src["id"]
            cfg = src.get("config") or {}
            book_id = resolve_weread_book_id(cfg.get("book_id") or cfg.get("fakeid") or src.get("url") or "")
            if not book_id.startswith("MP_WXS_"):
                per_source[sid] = {"ok": False, "error": "缺少有效的 MP_WXS_* book_id", "items": [], "mode": ""}
                continue

            _ensure_on_shelf(client, cookies, shelf_ids, book_id)

            oa_articles: list[FetchedArticle] = []
            mode_used = ""
            error_msg = ""

            # Primary: /web/mp/articles
            ar = client.get(f"{WEREAD_BASE}/web/mp/articles", params={"bookId": book_id, "offset": 0})
            if ar.status_code == 200:
                try:
                    ap = ar.json()
                    code = int(ap.get("errCode", ap.get("errcode", 0)) or 0)
                    if code == 0 and ap.get("reviews"):
                        mode_used = "/web/mp/articles"
                        for grp in ap.get("reviews") or []:
                            gtime = grp.get("createTime", 0)
                            for sub in grp.get("subReviews") or []:
                                if len(oa_articles) >= max_per_oa:
                                    break
                                rev = sub.get("review") or {}
                                mp_info = rev.get("mpInfo") or {}
                                rid = rev.get("reviewId") or sub.get("reviewId") or ""
                                link = build_mp_url_from_weread(mp_info.get("originalId", ""), rid, book_id)
                                if not link:
                                    continue
                                raw_title = str(mp_info.get("title") or "").strip()
                                fallback_text = str(mp_info.get("content") or rev.get("content") or "").strip()
                                fallback_pub = format_timestamp(mp_info.get("time") or rev.get("createTime") or gtime)
                                author = str(mp_info.get("mp_name") or rev.get("mpName") or src.get("name") or "")

                                ex = existing_map.get(link)
                                if ex and (ex[0] > 0 or ex[1] > 0) and ex[2]:
                                    # Already stored with full text or images and valid timestamp
                                    continue

                                time.sleep(0.9)
                                parsed = fetch_single_wechat_article(link)
                                oa_articles.append(
                                    build_article(
                                        url=link,
                                        title=parsed.get("title") or raw_title,
                                        author=parsed.get("author") or author,
                                        external_id=str(rid),
                                        blocks=parsed.get("blocks") if parsed.get("blocks") else None,
                                        content_text=parsed.get("content_text") or ("" if parsed.get("images") else fallback_text),
                                        images=parsed.get("images") or [],
                                        image_count=parsed.get("image_count", 0),
                                        published_at=parsed.get("published_at") or fallback_pub,
                                    )
                                )
                            if len(oa_articles) >= max_per_oa:
                                break
                except Exception as exc:
                    error_msg = f"/web/mp/articles 解析异常: {exc}"

            # Fallback: /api/mp/cover (latest single article)
            if not mode_used:
                cr = client.get(f"{WEREAD_BASE}/api/mp/cover", params={"bookId": book_id})
                if cr.status_code == 200:
                    try:
                        cp = cr.json()
                        rid = str(cp.get("reviewId") or "")
                        if rid:
                            mode_used = "/api/mp/cover"
                            link = build_mp_url_from_weread("", rid, book_id)
                            ex = existing_map.get(link)
                            if not (ex and (ex[0] > 0 or ex[1] > 0) and ex[2]):
                                time.sleep(0.9)
                                parsed = fetch_single_wechat_article(link)
                                if parsed.get("error") and not parsed.get("blocks") and not parsed.get("images"):
                                    error_msg = parsed["error"]
                                oa_articles.append(
                                    build_article(
                                        url=link,
                                        title=parsed.get("title") or str(cp.get("title") or "").strip(),
                                        author=parsed.get("author") or str(cp.get("name") or src.get("name") or ""),
                                        external_id=rid,
                                        blocks=parsed.get("blocks") if parsed.get("blocks") else None,
                                        content_text=parsed.get("content_text") or "",
                                        images=parsed.get("images") or [],
                                        image_count=parsed.get("image_count", 0),
                                        published_at=parsed.get("published_at") or "",
                                    )
                                )
                        else:
                            error_msg = "未返回最新文章 (cover 为空)"
                    except Exception as exc:
                        error_msg = f"/api/mp/cover 解析异常: {exc}"
                else:
                    error_msg = f"/api/mp/cover HTTP {cr.status_code}"

            per_source[sid] = {
                "ok": bool(mode_used),
                "mode": mode_used,
                "error": error_msg,
                "items": oa_articles,
            }

    return {"ok": True, "need_login": False, "error": "", "per_source": per_source}

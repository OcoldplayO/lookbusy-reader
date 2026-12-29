"""X (Twitter) Guest Mode GraphQL fetcher (no login required, uses proxy)."""

from __future__ import annotations

import html as html_lib
import json
import threading
import time
from datetime import datetime
from typing import Any

from backend.config import make_http_client
from backend.fetchers.base import (
    FetchedArticle,
    build_article,
    derive_short_title,
    filter_articles_by_age,
)

_CACHE_LOCK = threading.Lock()
_CACHED_QUERY_IDS: dict[str, str] | None = None
_CACHED_QUERY_IDS_AT: float = 0.0
_CACHED_QUERY_IDS_TTL: float = 6 * 3600.0
_QUERY_IDS_TTL = 6 * 3600.0
_QUERY_IDS_FAIL_BACKOFF = 600.0
_CACHED_GUEST_TOKEN: str | None = None
_CACHED_GUEST_TOKEN_AT: float = 0.0
_GUEST_TOKEN_TTL = 1200.0


def clear_x_guest_cache() -> None:
    """Clear in-process X GraphQL query ID and guest token caches."""
    global _CACHED_QUERY_IDS, _CACHED_QUERY_IDS_AT, _CACHED_QUERY_IDS_TTL
    global _CACHED_GUEST_TOKEN, _CACHED_GUEST_TOKEN_AT
    with _CACHE_LOCK:
        _CACHED_QUERY_IDS = None
        _CACHED_QUERY_IDS_AT = 0.0
        _CACHED_QUERY_IDS_TTL = _QUERY_IDS_TTL
        _CACHED_GUEST_TOKEN = None
        _CACHED_GUEST_TOKEN_AT = 0.0

API_BASE = "https://api.x.com"
WEB_BEARER = (
    "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)
GQL_IDS_URL = (
    "https://cdn.jsdelivr.net/gh/fa0311/TwitterInternalAPIDocument@master/docs/json/API.json"
)
FALLBACK_IDS: dict[str, str] = {
    "UserByScreenName": "Gb-d6r0vxPOADdG62OEBpQ",
    "UserOriginalsTimeline": "keNl-IeO-93-eEGwf92lug",
    "UserTweets": "eoJ5zbv51Z_KVl81v9PmLQ",
}

GQL_FEATURE_USER = {
    "hidden_profile_subscriptions_enabled": True,
    "rweb_tipjar_consumption_enabled": True,
    "responsive_web_graphql_exclude_directive_enabled": True,
    "verified_phone_label_enabled": False,
    "subscriptions_verification_info_is_identity_verified_enabled": True,
    "subscriptions_verification_info_verified_since_enabled": True,
    "highlights_tweets_tab_ui_enabled": True,
    "responsive_web_twitter_article_notes_tab_enabled": True,
    "subscriptions_feature_can_gift_premium": True,
    "creator_subscriptions_tweet_preview_api_enabled": True,
    "responsive_web_graphql_skip_user_profile_image_extensions_enabled": False,
    "responsive_web_graphql_timeline_navigation_enabled": True,
}

GQL_FEATURE_FEED = {
    "rweb_tipjar_consumption_enabled": True,
    "responsive_web_graphql_exclude_directive_enabled": True,
    "verified_phone_label_enabled": False,
    "creator_subscriptions_tweet_preview_api_enabled": True,
    "responsive_web_graphql_timeline_navigation_enabled": True,
    "responsive_web_graphql_skip_user_profile_image_extensions_enabled": False,
    "communities_web_enable_tweet_community_results_fetch": True,
    "c9s_tweet_anatomy_moderator_badge_enabled": True,
    "articles_preview_enabled": True,
    "responsive_web_edit_tweet_api_enabled": True,
    "graphql_is_translatable_rweb_tweet_is_translatable_enabled": True,
    "view_counts_everywhere_api_enabled": True,
    "longform_notetweets_consumption_enabled": True,
    "responsive_web_twitter_article_tweet_consumption_enabled": True,
    "tweet_awards_web_tipping_enabled": False,
    "creator_subscriptions_quote_tweet_preview_enabled": False,
    "freedom_of_speech_not_reach_fetch_enabled": True,
    "standardized_nudges_misinfo": True,
    "tweet_with_visibility_results_prefer_gql_limited_actions_policy_enabled": True,
    "rweb_video_timestamps_enabled": True,
    "longform_notetweets_rich_text_read_enabled": True,
    "longform_notetweets_inline_media_enabled": True,
    "responsive_web_enhance_cards_enabled": False,
}

ARTICLE_TOGGLES = {
    "withArticleRichContentState": True,
    "withArticlePlainText": True,
}


def _parse_x_date(created_at: str | None) -> str:
    if not created_at:
        return ""
    try:
        dt = datetime.strptime(created_at, "%a %b %d %H:%M:%S %z %Y").astimezone()
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(created_at)


def _extract_entries(instructions: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not isinstance(instructions, list):
        return []
    out: list[dict[str, Any]] = []
    for ins in instructions:
        itype = ins.get("type")
        if itype == "TimelinePinEntry" and isinstance(ins.get("entry"), dict):
            out.append(ins["entry"])
        elif itype == "TimelineAddEntries" and isinstance(ins.get("entries"), list):
            out.extend(e for e in ins["entries"] if isinstance(e, dict))
    return out


def _extract_tweet_article(raw: dict[str, Any], default_user: str) -> FetchedArticle | None:
    if not isinstance(raw, dict):
        return None
    tweet = raw.get("tweet") if raw.get("__typename") == "TweetWithVisibilityResults" else raw
    if not isinstance(tweet, dict):
        return None

    rest_id = str(tweet.get("rest_id") or "")
    legacy = tweet.get("legacy") or {}
    core_user = (((tweet.get("core") or {}).get("user_results") or {}).get("result")) or {}
    screen_name = (
        (core_user.get("core") or {}).get("screen_name")
        or (core_user.get("legacy") or {}).get("screen_name")
        or default_user
    )

    article_root = tweet.get("article") or {}
    article = (article_root.get("article_results") or {}).get("result") or article_root
    article_title = (
        html_lib.unescape(str(article.get("title") or "").strip())
        if isinstance(article, dict)
        else ""
    )
    article_text = ""
    if isinstance(article, dict) and (article.get("plain_text") or article.get("preview_text")):
        article_text = html_lib.unescape(
            str(article.get("plain_text") or article.get("preview_text") or "").strip()
        )

    note_result = ((tweet.get("note_tweet") or {}).get("note_tweet_results") or {}).get("result") or {}
    note_text = html_lib.unescape(str(note_result.get("text") or "").strip())

    full_text = html_lib.unescape(str(legacy.get("full_text") or "").strip())
    text = article_text or note_text or full_text
    if not rest_id and not text and not article_title:
        return None

    media_list = (legacy.get("extended_entities") or {}).get("media") or []
    images = [m.get("media_url_https") for m in media_list if m.get("media_url_https")]

    created_at = _parse_x_date(legacy.get("created_at"))
    url = f"https://x.com/{screen_name}/status/{rest_id}" if rest_id else f"https://x.com/{default_user}"
    title = article_title or derive_short_title(text, 72)

    return build_article(
        url=url,
        title=title,
        author=f"@{screen_name}",
        external_id=rest_id,
        content_text=text,
        images=images,
        published_at=created_at,
    )


def _parse_timeline(payload: dict[str, Any], default_user: str) -> list[FetchedArticle]:
    user_result = (((payload.get("data") or {}).get("user") or {}).get("result")) or {}
    instructions = (
        (((user_result.get("timeline") or {}).get("timeline") or {}).get("instructions"))
        or (((user_result.get("timeline_v2") or {}).get("timeline") or {}).get("instructions"))
        or ((user_result.get("timeline") or {}).get("instructions"))
    )
    entries = _extract_entries(instructions)
    items: list[FetchedArticle] = []
    seen: set[str] = set()
    for entry in entries:
        content = entry.get("content") or {}
        candidates = []
        ic = content.get("itemContent") or {}
        if (ic.get("tweet_results") or {}).get("result"):
            candidates.append(ic["tweet_results"]["result"])
        for sub in content.get("items") or []:
            sub_ic = (sub.get("item") or {}).get("itemContent") or {}
            res = (sub_ic.get("tweet_results") or {}).get("result")
            if res:
                candidates.append(res)
        for raw_tweet in candidates:
            art = _extract_tweet_article(raw_tweet, default_user)
            if not art:
                continue
            key = art.external_id or art.url
            if key in seen:
                continue
            seen.add(key)
            items.append(art)
    return items


class XGuestClient:
    """Thread-safe X Guest Mode client sharing TTL-cached query IDs and guest token."""

    def __init__(self) -> None:
        self._query_ids: dict[str, str] | None = None
        self._guest_token: str | None = None

    def __enter__(self) -> "XGuestClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def _ensure_ready(self, *, force_token_refresh: bool = False) -> tuple[dict[str, str], dict[str, str]]:
        global _CACHED_QUERY_IDS, _CACHED_QUERY_IDS_AT, _CACHED_QUERY_IDS_TTL
        global _CACHED_GUEST_TOKEN, _CACHED_GUEST_TOKEN_AT

        with _CACHE_LOCK:
            now = time.monotonic()
            if _CACHED_QUERY_IDS is not None and (now - _CACHED_QUERY_IDS_AT) < _CACHED_QUERY_IDS_TTL:
                qids = dict(_CACHED_QUERY_IDS)
            else:
                ids = dict(FALLBACK_IDS)
                ttl = _QUERY_IDS_FAIL_BACKOFF
                try:
                    with make_http_client(use_proxy=True, timeout=4.0) as client:
                        resp = client.get(GQL_IDS_URL, timeout=4.0)
                    if resp.status_code == 200:
                        gql = (resp.json() or {}).get("graphql") or {}
                        updated = False
                        for op in list(ids.keys()):
                            qid = (gql.get(op) or {}).get("queryId")
                            if qid:
                                ids[op] = qid
                                updated = True
                        if updated:
                            ttl = _QUERY_IDS_TTL
                except Exception:
                    pass
                _CACHED_QUERY_IDS = dict(ids)
                _CACHED_QUERY_IDS_AT = time.monotonic()
                _CACHED_QUERY_IDS_TTL = ttl
                qids = ids

            now = time.monotonic()
            if (
                not force_token_refresh
                and _CACHED_GUEST_TOKEN
                and (now - _CACHED_GUEST_TOKEN_AT) < _GUEST_TOKEN_TTL
            ):
                tok = _CACHED_GUEST_TOKEN
            else:
                with make_http_client(use_proxy=True, timeout=15.0) as client:
                    act = client.post(
                        f"{API_BASE}/1.1/guest/activate.json",
                        headers={"authorization": WEB_BEARER},
                    )
                if act.status_code != 200:
                    raise RuntimeError(f"X guest activate HTTP {act.status_code}")
                tok = (act.json() or {}).get("guest_token")
                if not tok:
                    raise RuntimeError("X guest activate 响应缺少 guest_token")
                _CACHED_GUEST_TOKEN = tok
                _CACHED_GUEST_TOKEN_AT = time.monotonic()

            self._query_ids = qids
            self._guest_token = tok

        headers = {
            "authorization": WEB_BEARER,
            "content-type": "application/json",
            "x-guest-token": tok,
            "x-twitter-active-user": "yes",
            "x-twitter-client-language": "en",
        }
        return qids, headers

    def fetch_user(
        self,
        username: str,
        count: int = 20,
        *,
        max_age_days: int = 0,
    ) -> list[FetchedArticle]:
        user = username.lstrip("@").strip()
        if not user:
            raise ValueError("X 用户名不能为空")
        limit = max(1, int(count or 20))
        qids, headers = self._ensure_ready(force_token_refresh=False)

        with make_http_client(use_proxy=True, timeout=20.0) as client:
            u_params = {
                "variables": json.dumps(
                    {"screen_name": user, "withSafetyModeUserFields": True},
                    separators=(",", ":"),
                ),
                "features": json.dumps(GQL_FEATURE_USER, separators=(",", ":")),
            }
            u_resp = client.get(
                f"{API_BASE}/graphql/{qids['UserByScreenName']}/UserByScreenName",
                headers=headers,
                params=u_params,
            )
            if u_resp.status_code in (401, 403):
                qids, headers = self._ensure_ready(force_token_refresh=True)
                u_resp = client.get(
                    f"{API_BASE}/graphql/{qids['UserByScreenName']}/UserByScreenName",
                    headers=headers,
                    params=u_params,
                )
            if u_resp.status_code != 200:
                raise RuntimeError(f"UserByScreenName(@{user}) HTTP {u_resp.status_code}")
            u_data = u_resp.json()
            rest_id = (((u_data.get("data") or {}).get("user") or {}).get("result") or {}).get("rest_id")
            if not rest_id:
                raise RuntimeError(f"未找到 X 用户 @{user} 的 rest_id")

            diags: list[str] = []
            for op in ("UserOriginalsTimeline", "UserTweets"):
                variables = {
                    "userId": rest_id,
                    "count": max(limit, 20),
                    "includePromotedContent": False,
                    "withQuickPromoteEligibilityTweetFields": True,
                    "withVoice": True,
                    "withV2Timeline": True,
                }
                resp = client.get(
                    f"{API_BASE}/graphql/{qids[op]}/{op}",
                    headers=headers,
                    params={
                        "variables": json.dumps(variables, separators=(",", ":")),
                        "features": json.dumps(GQL_FEATURE_FEED, separators=(",", ":")),
                        "fieldToggles": json.dumps(ARTICLE_TOGGLES, separators=(",", ":")),
                    },
                )
                if resp.status_code != 200:
                    diags.append(f"{op}: HTTP {resp.status_code}")
                    continue
                payload = resp.json()
                raw_items = _parse_timeline(payload, user)
                if raw_items:
                    return filter_articles_by_age(raw_items, max_age_days)[:limit]
                diags.append(f"{op}: 空结果")
        raise RuntimeError(f"@{user} 时间线提取失败: {'; '.join(diags)}")

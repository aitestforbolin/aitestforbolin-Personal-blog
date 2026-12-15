#!/usr/bin/env python3
# 用途：适配 SocialData 与 TwitterAPI.io 的列表接口、重试和推文格式。
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import time

import requests


PRICES = {"socialdata": 0.0002, "twitterapi_io": 0.00015}
LABELS = {"socialdata": "SocialData", "twitterapi_io": "TwitterAPI.io"}
TWITTERAPI_URL = "https://api.twitterapi.io/twitter/list/tweets_timeline"


class SourceFetchError(RuntimeError):
    """保存上游 HTTP 状态，以及自动切换经过，供失败回执使用。"""

    def __init__(self, message, *, http_status=None):
        super().__init__(message)
        self.http_status = http_status


def parse_dt(value):
    """兼容 ISO 8601 和 Twitter 的英文日期，并统一为 UTC。"""
    if not value:
        return None
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        try:
            date = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, OverflowError):
            return None
    return date.replace(tzinfo=date.tzinfo or timezone.utc).astimezone(timezone.utc)


def adapt_twitterapi_tweet(tweet, depth=0):
    """转换为现有清洗函数认识的字段，递归保留引用与转推上下文。"""
    if not isinstance(tweet, dict) or not tweet.get("id"):
        return None
    if depth > 5:
        return None
    author = tweet.get("author") or {}
    created = parse_dt(tweet.get("createdAt"))
    quote = adapt_twitterapi_tweet(tweet.get("quoted_tweet"), depth + 1)
    retweet = adapt_twitterapi_tweet(tweet.get("retweeted_tweet"), depth + 1)
    return {
        "id_str": str(tweet["id"]),
        "full_text": tweet.get("text") or "",
        "created_at": created.isoformat() if created else "",
        "user": {"screen_name": author.get("userName") or "", "name": author.get("name") or ""},
        "entities": tweet.get("entities") or {},
        "views_count": tweet.get("viewCount"),
        "favorite_count": tweet.get("likeCount"),
        "reply_count": tweet.get("replyCount"),
        "retweet_count": tweet.get("retweetCount"),
        "quote_count": tweet.get("quoteCount"),
        "in_reply_to_status_id_str": tweet.get("inReplyToId") or ("unknown" if tweet.get("isReply") else None),
        "is_quote_status": bool(tweet.get("isQuote") or quote),
        "quoted_status": quote,
        "retweeted_status": retweet,
        "is_retweet": bool(tweet.get("isRetweet") or retweet),
    }


def validate_page(payload, provider):
    """HTTP 200 仍须检查业务错误、数据结构与日期，不能把错误当有效空包。"""
    if not isinstance(payload, dict):
        raise SourceFetchError(f"{LABELS[provider]} returned a non-object response", http_status=200)
    if payload.get("status") == "error" or payload.get("error"):
        message = str(payload.get("msg") or payload.get("message") or payload.get("error"))[:300]
        raise SourceFetchError(f"{LABELS[provider]} API error: {message}", http_status=200)
    tweets = payload.get("tweets")
    if not isinstance(tweets, list):
        raise SourceFetchError(f"{LABELS[provider]} response is missing tweets array", http_status=200)
    if provider == "twitterapi_io":
        tweets = [adapt_twitterapi_tweet(tweet) for tweet in tweets]
    for tweet in tweets:
        if not isinstance(tweet, dict) or not (tweet.get("id_str") or tweet.get("id")) or not parse_dt(tweet.get("tweet_created_at") or tweet.get("created_at")):
            raise SourceFetchError(f"{LABELS[provider]} returned a tweet without valid ID/date", http_status=200)
    cursor = payload.get("next_cursor")
    if provider == "twitterapi_io":
        has_next = payload.get("has_next_page")
        if not isinstance(has_next, bool) or (has_next and not cursor):
            raise SourceFetchError("TwitterAPI.io returned invalid pagination metadata", http_status=200)
        cursor = cursor if has_next else None
    return {"tweets": tweets, "next_cursor": cursor}


def request_page(provider, api_key, list_id, cursor=None, on_response=None):
    """主源尝试 5 次，备用尝试 3 次；永久 HTTP 错误直接交给切换层处理。"""
    if provider == "socialdata":
        url = f"https://api.socialdata.tools/twitter/list/{list_id}/tweets"
        headers = {"Authorization": "Bearer " + api_key, "Accept": "application/json"}
        params = {"cursor": cursor} if cursor else {}
        delays = (5, 10, 20, 40)
    else:
        url = TWITTERAPI_URL
        headers = {"X-API-Key": api_key, "Accept": "application/json"}
        params = {"listId": list_id, "cursor": cursor or ""}
        delays = (5, 10)
    last_error = None
    for attempt in range(len(delays) + 1):
        retryable = True
        try:
            response = requests.get(url, headers=headers, params=params, timeout=30)
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    raise SourceFetchError(f"{LABELS[provider]} returned invalid JSON", http_status=200) from None
                if on_response and isinstance(payload, dict) and isinstance(payload.get("tweets"), list) and payload.get("status") != "error" and not payload.get("error"):
                    on_response(len(payload["tweets"]))
                return validate_page(payload, provider)
            retryable = response.status_code in (429, 500, 502, 503, 504)
            last_error = SourceFetchError(
                f"{LABELS[provider]} HTTP {response.status_code}: {response.text[:300]}",
                http_status=response.status_code,
            )
        except SourceFetchError as exc:
            last_error = exc
        except requests.RequestException as exc:
            # 不输出请求对象或 headers，避免回执与日志包含密钥。
            last_error = SourceFetchError(f"{LABELS[provider]} network error ({type(exc).__name__})")
        if not retryable or attempt == len(delays):
            break
        print(f"{LABELS[provider]} request failed; retry {attempt + 2} after {delays[attempt]}s", flush=True)
        time.sleep(delays[attempt])
    raise last_error

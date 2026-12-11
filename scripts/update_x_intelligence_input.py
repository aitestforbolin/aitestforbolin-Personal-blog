#!/usr/bin/env python3
# 用途：在预算与时间窗口限制内采集配置的 X 列表，生成去重帖子输入包和执行回执。
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

try:
    from scripts.execution_receipt import (
        lineage_for_payload,
        new_receipt,
        set_collection,
        set_validation,
        trigger_context,
        utc_now,
        validate_receipt,
        write_json_atomic,
    )
except ModuleNotFoundError:  # 兼容直接运行：python scripts/update_x_intelligence_input.py
    from execution_receipt import (
        lineage_for_payload,
        new_receipt,
        set_collection,
        set_validation,
        trigger_context,
        utc_now,
        validate_receipt,
        write_json_atomic,
    )

API_BASE = "https://api.socialdata.tools/twitter/list/{list_id}/tweets"
PRICE_PER_TWEET = 0.0002  # SocialData 单条推文估算成本（美元）
ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "x-intelligence-sources.json"       # 列表配置文件
OUTPUT_PATH = ROOT / "data" / "x-intelligence-input.json"          # 输出的去重帖子包
TRIGGER_PATH = ROOT / "data" / "x-intelligence-trigger.json"       # 兼容历史回执上下文（workflow_dispatch 下不强依赖）
RECEIPT_PATH = ROOT / "data" / "x-intelligence-refresh-status.json"  # 执行状态回执文件


class SourceFetchError(RuntimeError):
    """自定义抓取异常：用于在失败回执中区分“上游接口抓取失败”与“本地代码异常”，并保留 HTTP 状态码。"""

    def __init__(self, message, *, http_status=None):
        super().__init__(message)
        self.http_status = http_status


def parse_dt(value):
    """将推文中的 ISO 时间字符串解析为带 UTC 时区的 datetime 对象，解析失败则返回 None。"""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def get_page(api_key, list_id, cursor=None):
    """
    向 SocialData 请求单个 X List 的一页推文。
    业务逻辑：
    - 200 正常返回 JSON；
    - 402 余额不足直接报错终止；
    - 429/500/502/503/504 或网络异常时，最多尝试 5 次，按 5s/10s/20s/40s 指数退避重试。
    """
    headers = {"Authorization": "Bearer " + api_key, "Accept": "application/json"}
    params = {"cursor": cursor} if cursor else {}
    last_error = None
    max_attempts = 5
    for attempt in range(max_attempts):
        try:
            response = requests.get(
                API_BASE.format(list_id=list_id),
                headers=headers,
                params=params,
                timeout=30,
            )
            if response.status_code == 200:
                return response.json()
            if response.status_code == 402:
                raise SourceFetchError(
                    "SocialData balance is insufficient (HTTP 402)", http_status=402
                )
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = SourceFetchError(
                    "HTTP %s: %s" % (response.status_code, response.text[:300]),
                    http_status=response.status_code,
                )
                if attempt < max_attempts - 1:
                    time.sleep(5 * (2 ** attempt))
                continue
            raise SourceFetchError(
                "HTTP %s: %s" % (response.status_code, response.text[:500]),
                http_status=response.status_code,
            )
        except requests.RequestException as exc:
            last_error = SourceFetchError(str(exc))
            if attempt < max_attempts - 1:
                time.sleep(5 * (2 ** attempt))
    raise last_error or SourceFetchError("Failed to fetch list %s" % list_id)


def tweet_url(tweet):
    """根据推文作者的 screen_name 和推文 ID，拼接标准的 x.com 帖子原文链接。"""
    if not isinstance(tweet, dict):
        return ""
    user = tweet.get("user") or {}
    username = user.get("screen_name") or ""
    tweet_id = str(tweet.get("id_str") or tweet.get("id") or "")
    return "https://x.com/%s/status/%s" % (username, tweet_id) if username and tweet_id else ""


def quote_flag(tweet):
    """判断一条推文是否属于“引用推文（Quote Tweet）”。"""
    if not isinstance(tweet, dict):
        return False
    return bool(tweet.get("is_quote_status") or tweet.get("quoted_status_id_str") or tweet.get("quoted_status_id"))


def external_urls(tweet):
    """提取推文正文中附带的外部链接（自动过滤掉 x.com / twitter.com 站内链接，去重后最多保留 6 条）。"""
    if not isinstance(tweet, dict):
        return []
    result = []
    for item in ((tweet.get("entities") or {}).get("urls") or []):
        if not isinstance(item, dict):
            continue
        value = item.get("expanded_url") or item.get("unwound_url") or item.get("url")
        if not value:
            continue
        host = urlparse(value).netloc.lower()
        if host.endswith("x.com") or host.endswith("twitter.com"):
            continue
        if value not in result:
            result.append(value)
    return result[:6]


def context(tweet):
    """将“被引用”或“被转发”的嵌套原推文，清洗为精简的纯文本上下文结构（不含图片/视频链接）。"""
    if not isinstance(tweet, dict):
        return None
    user = tweet.get("user") or {}
    return {
        "tweet_id": str(tweet.get("id_str") or tweet.get("id") or ""),
        "username": user.get("screen_name") or "",
        "name": user.get("name") or "",
        "text": tweet.get("full_text") or tweet.get("text") or "",
        "created_at": tweet.get("tweet_created_at") or tweet.get("created_at") or "",
        "url": tweet_url(tweet),
        "external_urls": external_urls(tweet),
    }


def normalize(tweet, list_name, list_id):
    """
    将 SocialData 返回的原始推文标准化为项目内部格式：
    - 判定推文类型（original 原创 / reply 回复 / quote 引用 / retweet 转发）；
    - 提取互动数据（浏览、点赞、回复、转发、引用）与外部链接；
    - 展开嵌套的引用/转发上下文，并标记是否存在上下文缺失。
    """
    user = tweet.get("user") or {}
    tweet_id = str(tweet.get("id_str") or tweet.get("id") or "")
    username = user.get("screen_name") or ""
    retweeted = tweet.get("retweeted_status")
    is_retweet = isinstance(retweeted, dict)
    is_reply = bool(tweet.get("in_reply_to_status_id_str"))
    is_quote = bool((not is_retweet) and quote_flag(tweet))
    retweet_is_quote = bool(is_retweet and quote_flag(retweeted))

    if is_retweet:
        kind = "retweet"
    elif is_quote:
        kind = "quote"
    elif is_reply:
        kind = "reply"
    else:
        kind = "original"

    retweet_quote = None
    if retweet_is_quote and isinstance(retweeted, dict):
        retweet_quote = context(retweeted.get("quoted_status"))

    return {
        "list_name": list_name,
        "list_id": list_id,
        "tweet_id": tweet_id,
        "created_at": tweet.get("tweet_created_at") or tweet.get("created_at") or "",
        "kind": kind,
        "author": {"username": username, "name": user.get("name") or ""},
        "text": tweet.get("full_text") or tweet.get("text") or "",
        "url": "https://x.com/%s/status/%s" % (username, tweet_id) if username and tweet_id else "",
        "engagement": {
            "views": tweet.get("views_count"),
            "likes": tweet.get("favorite_count"),
            "replies": tweet.get("reply_count"),
            "reposts": tweet.get("retweet_count"),
            "quotes": tweet.get("quote_count"),
        },
        "external_urls": external_urls(tweet),
        "quote": context(tweet.get("quoted_status")) if is_quote else None,
        "quote_context_missing": bool(is_quote and not isinstance(tweet.get("quoted_status"), dict)),
        "retweet": context(retweeted) if is_retweet else None,
        "retweet_is_quote": retweet_is_quote,
        "retweet_quote": retweet_quote,
        "retweet_quote_context_missing": bool(retweet_is_quote and retweet_quote is None),
    }


def main():
    """
    核心采集主流程：
    1. 初始化执行回执（receipt）并读取环境变量（API Key、预算上限 0.50U、防死循环页数上限 50、时间窗口 24h）；
    2. 读取 x-intelligence-sources.json 中的列表配置（至少 1 个）；
    3. 逐个列表翻页拉取推文，遇到超出时间窗口、无下一页、cursor 重复或触及预算上限时停止；
    4. 按 tweet_id 全局去重、过滤掉窗口外旧帖，并按发布时间倒序排列；
    5. 统计成本与内容构成，原子写入输入包（x-intelligence-input.json）与成功回执。
    """
    # 先保存运行中的初始回执，使后续失败也能追踪本次请求。
    started_at = utc_now()
    context = trigger_context(TRIGGER_PATH, "x-intelligence")
    receipt = new_receipt("x-intelligence", context, started_at)
    write_json_atomic(RECEIPT_PATH, receipt)

    api_key = os.environ.get("SOCIALDATA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing SOCIALDATA_API_KEY")

    # 读取费用、分页和时间窗口上限，控制采集范围。
    max_cost = float(os.environ.get("X_INTELLIGENCE_MAX_COST_USD", "0.50"))
    max_pages = int(os.environ.get("X_INTELLIGENCE_MAX_PAGES", "50"))
    window_hours = int(os.environ.get("X_INTELLIGENCE_WINDOW_HOURS", "24"))

    config = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    lists = config.get("lists") or []
    if not lists:
        raise RuntimeError("Expected at least 1 X List")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=window_hours)
    billed = 0
    all_rows = []
    per_list = []
    stopped = False

    # 按列表分页拉取帖子，遇到旧帖、游标结束或预算限制时停止。
    for source in lists:
        if stopped:
            break
        list_id = str(source["id"])
        list_name = str(source.get("name") or list_id)
        cursor = None
        seen_cursors = set()
        returned = 0
        pages = 0
        list_rows = []
        crossed_cutoff = False

        for _ in range(max_pages):
            payload = get_page(api_key, list_id, cursor)
            tweets = payload.get("tweets") or []
            next_cursor = payload.get("next_cursor")
            billed += len(tweets)
            returned += len(tweets)
            pages += 1

            rows = [normalize(tweet, list_name, list_id) for tweet in tweets]
            list_rows.extend(rows)
            all_rows.extend(rows)

            dates = [parse_dt(row.get("created_at")) for row in rows]
            dates = [value for value in dates if value is not None]
            if dates and min(dates) < cutoff:
                crossed_cutoff = True

            if billed * PRICE_PER_TWEET >= max_cost:
                stopped = True
                break
            if not tweets or not next_cursor or crossed_cutoff:
                break
            next_cursor_str = str(next_cursor)
            if next_cursor_str in seen_cursors:
                break
            seen_cursors.add(next_cursor_str)
            cursor = next_cursor_str

        within = []
        for row in list_rows:
            dt = parse_dt(row.get("created_at"))
            if dt is not None and dt >= cutoff:
                within.append(row)

        per_list.append({
            "name": list_name,
            "id": list_id,
            "pages": pages,
            "returned": returned,
            "within_window": len(within),
            "discarded_old": max(0, returned - len(within)),
            "crossed_cutoff": crossed_cutoff,
        })

    if stopped or len(per_list) != len(lists):
        raise RuntimeError(
            "Collection stopped before all lists completed: completed=%s/%s, estimated_cost_usd=%.4f"
            % (len(per_list), len(lists), billed * PRICE_PER_TWEET)
        )

    # 按帖子编号跨列表去重，再过滤窗口外内容并按时间排序。
    unique = {}
    for row in all_rows:
        tweet_id = row.get("tweet_id")
        if tweet_id and tweet_id not in unique:
            unique[tweet_id] = row

    posts = []
    for row in unique.values():
        dt = parse_dt(row.get("created_at"))
        if dt is not None and dt >= cutoff:
            posts.append(row)
    posts.sort(key=lambda item: item.get("created_at") or "", reverse=True)

    # 计算来源最新时间并填写采集和校验阶段的回执。
    source_checked_at = utc_now()
    source_dates = [parse_dt(row.get("created_at")) for row in posts]
    source_dates = [value for value in source_dates if value is not None]
    source_updated_at = max(source_dates).isoformat() if source_dates else None
    completed_at = utc_now()
    collection_status = "empty_valid" if not posts else "success"
    set_collection(
        receipt,
        collection_status,
        source_checked_at=source_checked_at,
        source_updated_at=source_updated_at,
        completed_at=completed_at,
        details={
            "listsRequested": len(lists),
            "listsCompleted": len(per_list),
            "postCount": len(posts),
            "estimatedCostUsd": round(billed * PRICE_PER_TWEET, 6),
        },
    )
    set_validation(receipt, "success", completed_at=completed_at)
    validate_receipt(receipt)

    # 汇总帖子、成本、内容统计和执行来源，生成输入包。
    output = {
        "schemaVersion": 1,
        "source": "SocialData X List Tweets",
        "generatedAt": now.isoformat(),
        "windowHours": window_hours,
        "cutoffUtc": cutoff.isoformat(),
        "listsRequested": len(lists),
        "listsCompleted": len(per_list),
        "stoppedForBudget": False,
        "estimatedCostUsd": round(billed * PRICE_PER_TWEET, 6),
        "stats": {
            "billedTweets": billed,
            "uniqueTweetsInWindow": len(posts),
            "usefulRatio": round(len(posts) / billed, 4) if billed else 0.0,
            "contentMix": {
                "originals": sum(1 for item in posts if item["kind"] == "original"),
                "replies": sum(1 for item in posts if item["kind"] == "reply"),
                "direct_quotes": sum(1 for item in posts if item["kind"] == "quote"),
                "retweets": sum(1 for item in posts if item["kind"] == "retweet"),
            },
        },
        "perList": per_list,
        "posts": posts,
        "executionLineage": lineage_for_payload(receipt),
    }

    # 原子保存输入包及回执，避免文件只写入一部分。
    write_json_atomic(OUTPUT_PATH, output)
    write_json_atomic(RECEIPT_PATH, receipt)
    print(json.dumps({
        "listsCompleted": len(per_list),
        "posts": len(posts),
        "billedTweets": billed,
        "estimatedCostUsd": output["estimatedCostUsd"],
    }, ensure_ascii=False))


def run_main():
    """
    外层异常兜底入口：
    调用 main()，一旦中途抛出任何异常，自动把错误类型、HTTP 状态码和报错摘要
    持久化写入执行回执（x-intelligence-refresh-status.json），方便前端面板展示失败原因，随后重新抛出异常让 GitHub Actions 标红。
    """
    try:
        main()
    except Exception as exc:
        try:
            context = trigger_context(TRIGGER_PATH, "x-intelligence")
            existing = None
            if RECEIPT_PATH.exists():
                existing = json.loads(RECEIPT_PATH.read_text(encoding="utf-8"))
            receipt = existing if isinstance(existing, dict) else new_receipt(
                "x-intelligence", context, utc_now()
            )
            completed_at = utc_now()
            http_status = getattr(exc, "http_status", None)
            missing_credentials = str(exc) == "Missing SOCIALDATA_API_KEY"
            is_fetch_failure = isinstance(exc, SourceFetchError) or missing_credentials
            failure_status = "fetch_failed" if is_fetch_failure else "failed"
            error_code = "http_404" if http_status == 404 else failure_status
            set_collection(
                receipt,
                failure_status,
                source_checked_at=None if missing_credentials else completed_at,
                source_updated_at=None,
                completed_at=completed_at,
                details={
                    "errorCode": error_code,
                    "httpStatus": http_status,
                    "message": str(exc)[:500],
                },
            )
            validate_receipt(receipt)
            write_json_atomic(RECEIPT_PATH, receipt)
        except Exception as receipt_exc:
            print("::error::Could not persist failure receipt: %s" % receipt_exc, file=sys.stderr)
        print("::error::%s" % exc, file=sys.stderr)
        raise


if __name__ == "__main__":
    run_main()

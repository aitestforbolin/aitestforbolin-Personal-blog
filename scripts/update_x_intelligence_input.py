#!/usr/bin/env python3
# 用途：在预算与时间窗口限制内采集配置的 X 列表，生成去重帖子输入包和执行回执。
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    from scripts.x_intelligence_providers import LABELS, PRICES, SourceFetchError, parse_dt, request_page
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
    from x_intelligence_providers import LABELS, PRICES, SourceFetchError, parse_dt, request_page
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

ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "x-intelligence-sources.json"       # 列表配置文件
OUTPUT_PATH = ROOT / "data" / "x-intelligence-input.json"          # 输出的去重帖子包
TRIGGER_PATH = ROOT / "data" / "x-intelligence-trigger.json"       # 兼容历史回执上下文（workflow_dispatch 下不强依赖）
RECEIPT_PATH = ROOT / "data" / "x-intelligence-refresh-status.json"  # 执行状态回执文件


def get_page(api_key, list_id, cursor=None, on_response=None):
    """主源分页入口，保留现有调用约定。"""
    return request_page("socialdata", api_key, list_id, cursor, on_response=on_response)


class CollectionUsage:
    """累计两家已成功返回的页面费用，包括切换后舍弃的主源页面。"""

    def __init__(self, max_cost):
        self.max_cost = max_cost
        self.providers = {name: {"billedTweets": 0, "pages": 0, "estimatedCostUsd": 0.0} for name in PRICES}

    @property
    def cost(self):
        return sum(item["estimatedCostUsd"] for item in self.providers.values())

    @property
    def billed(self):
        return sum(item["billedTweets"] for item in self.providers.values())

    def check(self):
        if self.cost >= self.max_cost:
            raise RuntimeError(f"Collection budget reached: estimated_cost_usd={self.cost:.6f}")

    def charge(self, provider, count):
        item = self.providers[provider]
        item["billedTweets"] += count
        item["pages"] += 1
        # TwitterAPI.io 对空页面也收取一条结果的最低费用。
        units = max(1, count) if provider == "twitterapi_io" else count
        item["estimatedCostUsd"] = round(item["estimatedCostUsd"] + units * PRICES[provider], 6)
        self.check()


def collect_list(source, api_key, fallback_key, cutoff, max_pages, usage, attempts):
    """主源失败后用备用从第一页重采本列表，绝不跨服务复用 cursor。"""
    list_id = str(source["id"])
    list_name = str(source.get("name") or list_id)
    primary_error = None
    for provider, key in (("socialdata", api_key), ("twitterapi_io", fallback_key)):
        if not key:
            attempts.append({"provider": provider, "listId": list_id, "status": "not_configured"})
            if provider == "socialdata":
                primary_error = SourceFetchError("Missing SOCIALDATA_API_KEY")
                continue
            error = primary_error or SourceFetchError("No X API credentials configured")
            error.provider_attempts = attempts
            error.usage = usage.providers
            raise error
        cursor = None
        seen_cursors = set()
        rows = []
        returned = 0
        crossed_cutoff = False
        try:
            for page_number in range(1, max_pages + 1):
                usage.check()
                charge = lambda count: usage.charge(provider, count)
                page = get_page(key, list_id, cursor, on_response=charge) if provider == "socialdata" else request_page(provider, key, list_id, cursor, on_response=charge)
                tweets = page["tweets"]
                returned += len(tweets)
                page_rows = [normalize(tweet, list_name, list_id) for tweet in tweets]
                rows.extend(page_rows)
                dates = [parse_dt(row["created_at"]) for row in page_rows]
                crossed_cutoff = any(date is not None and date < cutoff for date in dates)
                next_cursor = page.get("next_cursor")
                if not tweets or not next_cursor or crossed_cutoff:
                    break
                if next_cursor in seen_cursors:
                    raise SourceFetchError(f"{LABELS[provider]} repeated pagination cursor")
                seen_cursors.add(next_cursor)
                cursor = next_cursor
            else:
                raise SourceFetchError(f"{LABELS[provider]} reached page limit before completing list")
            within = sum(1 for row in rows if parse_dt(row["created_at"]) is not None and parse_dt(row["created_at"]) >= cutoff)
            attempts.append({"provider": provider, "listId": list_id, "status": "success"})
            return rows, {
                "name": list_name, "id": list_id, "provider": provider,
                "pages": page_number, "returned": returned, "within_window": within,
                "discarded_old": returned - within, "crossed_cutoff": crossed_cutoff,
            }
        except SourceFetchError as exc:
            attempts.append({"provider": provider, "listId": list_id, "status": "failed", "httpStatus": exc.http_status, "message": str(exc)[:500]})
            if provider == "socialdata":
                primary_error = exc
                print(f"SocialData failed for list {list_id}; " + ("trying TwitterAPI.io from first page" if fallback_key else "TWITTERAPI_IO_API_KEY is not configured"), flush=True)
                continue
            error = SourceFetchError(f"Both X API providers failed: SocialData: {primary_error}; TwitterAPI.io: {exc}", http_status=exc.http_status)
            error.provider_attempts = attempts
            error.usage = usage.providers
            raise error from exc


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
    is_retweet = isinstance(retweeted, dict) or bool(tweet.get("is_retweet"))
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
    fallback_key = os.environ.get("TWITTERAPI_IO_API_KEY", "").strip()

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
    usage = CollectionUsage(max_cost)
    all_rows = []
    per_list = []
    attempts = []

    # 每个列表独立切换；成功主源页面的费用即使重采也仍然计入预算。
    for source in lists:
        try:
            rows, summary = collect_list(source, api_key, fallback_key, cutoff, max_pages, usage, attempts)
        except Exception as exc:
            exc.provider_attempts = attempts
            exc.usage = usage.providers
            raise
        all_rows.extend(rows)
        per_list.append(summary)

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
    posts.sort(key=lambda item: parse_dt(item["created_at"]), reverse=True)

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
            "providersUsed": list(dict.fromkeys(item["provider"] for item in per_list)),
            "providerAttempts": attempts,
            "providerUsage": usage.providers,
            "estimatedCostUsd": round(usage.cost, 6),
        },
    )
    set_validation(receipt, "success", completed_at=completed_at)
    validate_receipt(receipt)

    # 汇总帖子、成本、内容统计和执行来源，生成输入包。
    output = {
        "schemaVersion": 1,
        "source": " + ".join(dict.fromkeys(LABELS[item["provider"]] for item in per_list)) + " X List Tweets",
        "providerUsage": usage.providers,
        "providerAttempts": attempts,
        "generatedAt": now.isoformat(),
        "windowHours": window_hours,
        "cutoffUtc": cutoff.isoformat(),
        "listsRequested": len(lists),
        "listsCompleted": len(per_list),
        "stoppedForBudget": False,
        "estimatedCostUsd": round(usage.cost, 6),
        "stats": {
            "billedTweets": usage.billed,
            "uniqueTweetsInWindow": len(posts),
            "usefulRatio": round(len(posts) / usage.billed, 4) if usage.billed else 0.0,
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
        "billedTweets": usage.billed,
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
            missing_credentials = str(exc).startswith(("Missing ", "No X API credentials"))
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
                    "providerAttempts": getattr(exc, "provider_attempts", []),
                    "providerUsage": getattr(exc, "usage", {}),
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

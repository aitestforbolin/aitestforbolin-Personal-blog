#!/usr/bin/env python3
# 用途：校验 X 素材与写作结果，并自动补齐网站所需的发布元数据。
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

try:
    from scripts.execution_receipt import validate_receipt
except ModuleNotFoundError:
    from execution_receipt import validate_receipt

SHANGHAI = ZoneInfo("Asia/Shanghai")
CONTENT_FIELDS = {"overview", "homeHighlights", "actionItems", "categories"}
CATEGORIES = (("crypto", "币圈 / Web3"), ("ai", "AI / 科技"), ("macro", "宏观 / 美股"))
ACTION_TYPES = {"TGE", "空投", "打新", "Launchpool", "测试网", "白名单", "质押理财", "活动", "其他"}
LINEAGE_FIELDS = (
    "runId", "requestId", "triggerSha", "githubRunId", "scheduledAt", "startedAt",
    "sourceCheckedAt", "sourceUpdatedAt", "completedAt",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def timestamp(value):
    require(isinstance(value, str), "missing ISO timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timestamp must include timezone")
    return parsed


def text_field(value, label, limit=None):
    require(isinstance(value, str) and bool(value.strip()), f"{label} must be nonempty text")
    if limit is not None:
        require(len(value) <= limit, f"{label} exceeds {limit} characters")


def source_urls(posts):
    """只收录帖子及嵌套引用、转推的原帖 URL，不将外部链接当作证据。"""
    urls = set()

    def visit(post):
        if not isinstance(post, dict):
            return
        url = post.get("url")
        if isinstance(url, str) and re.fullmatch(r"https://(?:x\.com|twitter\.com)/[^/\s]+/status/\d+", url):
            urls.add(url)
        for field in ("quote", "retweet", "retweet_quote"):
            visit(post.get(field))

    for post in posts:
        visit(post)
    return urls


def validate_content(content, posts):
    require(set(content) == CONTENT_FIELDS, "writing must contain exactly four content fields")
    text_field(content["overview"], "overview")
    highlights = content["homeHighlights"]
    require(isinstance(highlights, list) and len(highlights) <= 5, "invalid homeHighlights")
    for item in highlights:
        text_field(item, "home highlight")
    allowed_urls = source_urls(posts)

    def validate_urls(item, maximum):
        urls = item.get("sourceUrls")
        require(isinstance(urls, list) and 1 <= len(urls) <= maximum, "invalid sourceUrls count")
        require(all(isinstance(url, str) and url in allowed_urls for url in urls), "source URL is not in input packet")

    actions = content["actionItems"]
    require(isinstance(actions, list) and len(actions) <= 15, "invalid actionItems")
    for item in actions:
        require(isinstance(item, dict) and set(item) == {"title", "type", "project", "detail", "deadline", "sourceUrls"}, "invalid action item fields")
        for field in ("title", "project", "detail"):
            text_field(item[field], field)
        require(isinstance(item["type"], str) and item["type"] in ACTION_TYPES, "invalid action type")
        require(item["deadline"] is None or isinstance(item["deadline"], str), "invalid deadline")
        validate_urls(item, 3)
    categories = content["categories"]
    require(isinstance(categories, list) and len(categories) == 3, "expected three categories")
    for category, (category_id, name) in zip(categories, CATEGORIES):
        require(isinstance(category, dict) and set(category) == {"id", "name", "items"}, "invalid category fields")
        require(category["id"] == category_id and category["name"] == name, "invalid category order or name")
        items = category["items"]
        require(isinstance(items, list) and len(items) <= 12, "invalid category items")
        for item in items:
            require(isinstance(item, dict) and set(item) == {"title", "summary", "sourceUrls"}, "invalid summary fields")
            text_field(item["title"], "title", 30)
            text_field(item["summary"], "summary", 120)
            validate_urls(item, 5)
    if not posts:
        require(not actions and not highlights and all(not c["items"] for c in categories), "empty packet cannot produce news or opportunities")


def prepare_x_request(request, receipt, packet, now=None):
    """由可信素材包补齐元数据，GPT 只需提交 requestId 和四个内容字段。"""
    now = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    require(isinstance(request, dict) and set(request) == CONTENT_FIELDS | {"requestId"}, "invalid X writing request fields")
    rid = request["requestId"]
    require(isinstance(rid, str) and re.fullmatch(r"[A-Za-z0-9._-]+", rid), "invalid requestId")
    require(isinstance(packet, dict) and packet.get("schemaVersion") == 1, "invalid input schemaVersion")
    validate_receipt(receipt)
    require(receipt.get("automation") == "x-intelligence", "wrong receipt automation")
    require(receipt["requestId"] == rid, "receipt requestId mismatch")
    generated = timestamp(packet.get("generatedAt"))
    require(generated.astimezone(SHANGHAI).date() == now.date(), "input is not from today in Asia/Shanghai")
    require(-timedelta(minutes=5) <= now - generated <= timedelta(hours=6), "input packet is stale or future-dated")
    posts = packet.get("posts")
    require(isinstance(posts, list) and all(isinstance(p, dict) for p in posts), "posts must be an array of objects")
    require(packet.get("stats", {}).get("uniqueTweetsInWindow") == len(posts), "post count mismatch")
    lists = packet.get("listsRequested")
    require(type(lists) is int and lists >= 1 and packet.get("listsCompleted") == lists, "incomplete list collection")
    require(packet.get("stoppedForBudget") is False, "collection stopped for budget")
    stages = receipt["stages"]
    collection = stages["collection"]["status"]
    require(collection == ("success" if posts else "empty_valid"), "collection status does not match posts")
    require(stages["validation"]["status"] == "success", "input validation failed")
    require(stages["publication"]["status"] in {"not_run", "failed"}, "input was already published")
    lineage = packet.get("executionLineage")
    require(isinstance(lineage, dict), "input lineage missing")
    expected = {
        "runId": receipt["runId"], "requestId": rid,
        "triggerSha": receipt["lineage"].get("triggerSha"),
        "githubRunId": receipt["lineage"].get("githubRunId"),
        **receipt["timestamps"],
    }
    for field in LINEAGE_FIELDS:
        require(field in lineage and lineage[field] == expected[field], f"input lineage mismatch: {field}")
    require(bool(lineage["triggerSha"]), "missing triggerSha")
    require(timestamp(lineage["startedAt"]).astimezone(SHANGHAI).date() == now.date(), "collection did not start today")
    require(timestamp(lineage["startedAt"]) <= timestamp(lineage["completedAt"]) <= now + timedelta(minutes=5), "invalid collection timestamps")
    content = {key: deepcopy(request[key]) for key in CONTENT_FIELDS}
    validate_content(content, posts)
    published = now.isoformat()
    date = now.date().isoformat()
    payload = {
        "schemaVersion": 2, "status": "success", "reportDate": date,
        "generatedAt": published, "sourceGeneratedAt": packet["generatedAt"],
        "sourcePostCount": len(posts), "sourceListCount": lists,
        "executionLineage": {**{key: lineage[key] for key in LINEAGE_FIELDS}, "publishedAt": published},
        "executionStatus": {"collection": collection, "validation": "success", "publication": {"status": "not_run"}},
        **content,
    }
    return {
        "schemaVersion": 1, "requestId": rid, "triggerSha": lineage["triggerSha"],
        "publicationDate": date, "publishedAt": published, "payload": payload,
    }

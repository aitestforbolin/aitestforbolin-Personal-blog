#!/usr/bin/env python3
# 用途：校验 X 写稿的字段和原帖链接，一次生成正文与当日归档。
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SHANGHAI = ZoneInfo("Asia/Shanghai")
CONTENT_FIELDS = ("overview", "homeHighlights", "actionItems", "categories")
CATEGORIES = (
    ("crypto", "币圈 / Web3"),
    ("ai", "AI / 科技"),
    ("macro", "宏观 / 美股"),
    ("other", "其他值得看"),
)
CORE_CATEGORIES = CATEGORIES[:3]


# 条件不满足时立即报错，终止不合规内容的发布。
def require(condition, message):
    if not condition:
        raise ValueError(message)


# 读取 UTF-8 编码的 JSON 输入文件。
def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


# 创建目标目录并以统一格式保存 JSON。
def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_writing(request, packet):
    """检查必填字段和证据链接；引用、转推原文中的链接也可作为来源。"""
    require(isinstance(request, dict) and all(k in request for k in ("requestId", *CONTENT_FIELDS)), "writing request is missing required fields")
    require(isinstance(packet, dict) and isinstance(packet.get("posts"), list), "input packet is missing posts")
    rid = request["requestId"]
    require(isinstance(rid, str) and bool(rid), "requestId is required")
    require(rid == packet.get("executionLineage", {}).get("requestId"), "writing request does not match input packet")
    require(isinstance(request["overview"], str) and bool(request["overview"].strip()), "overview is required")
    require(isinstance(request["homeHighlights"], list) and all(isinstance(s, str) and s.strip() for s in request["homeHighlights"]), "homeHighlights must be a list of text")
    allowed_urls = set()

    # 收集原帖及引用、转发上下文中的链接，供来源校验。
    def collect(post):
        if not isinstance(post, dict):
            return
        url = post.get("url")
        if isinstance(url, str) and url.startswith(("https://x.com/", "https://twitter.com/")):
            allowed_urls.add(url)
        for key in ("quote", "retweet", "retweet_quote"):
            collect(post.get(key))

    for post in packet["posts"]:
        collect(post)

    # 核对单条内容的必填文本与原帖来源链接。
    def validate_item(item, fields):
        require(isinstance(item, dict), "item must be an object")
        for field in fields:
            require(isinstance(item.get(field), str) and bool(item[field].strip()), f"item is missing {field}")
        urls = item.get("sourceUrls")
        require(isinstance(urls, list) and bool(urls), "each item needs sourceUrls")
        require(all(isinstance(url, str) and url in allowed_urls for url in urls), "sourceUrls contains a link absent from the input packet")

    actions = request["actionItems"]
    require(isinstance(actions, list), "actionItems must be an array")
    for item in actions:
        validate_item(item, ("title", "type", "project", "detail"))
        require("deadline" in item and (item["deadline"] is None or isinstance(item["deadline"], str)), "deadline must be text or null")
    categories = request["categories"]
    require(isinstance(categories, list) and len(categories) in (3, 4), "expected crypto, ai, macro (and optional other) categories")
    expected = CATEGORIES if len(categories) == 4 else CORE_CATEGORIES
    for category, (category_id, name) in zip(categories, expected):
        require(isinstance(category, dict) and category.get("id") == category_id and category.get("name") == name, "invalid category order or name")
        require(isinstance(category.get("items"), list), "category items must be an array")
        for item in category["items"]:
            validate_item(item, ("title", "summary"))
    if not packet["posts"]:
        require(not actions and not request["homeHighlights"] and all(not c["items"] for c in categories), "empty input cannot produce news or opportunities")


# 将写稿结果与采集信息组装成网站内容。
def build_publication(request, packet, now=None):
    validate_writing(request, packet)
    now = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    source_time = datetime.fromisoformat(packet["generatedAt"].replace("Z", "+00:00"))
    require(source_time.tzinfo is not None and source_time.astimezone(SHANGHAI).date() == now.date(), "input packet is not from today in Asia/Shanghai")
    require(packet.get("listsCompleted") == packet.get("listsRequested") and not packet.get("stoppedForBudget"), "input packet collection is incomplete")
    published_at = now.isoformat()
    lineage = deepcopy(packet["executionLineage"])
    lineage.pop("schemaVersion", None)
    lineage["publishedAt"] = published_at
    payload = {
        "schemaVersion": 2,
        "status": "success",
        "reportDate": now.date().isoformat(),
        "generatedAt": published_at,
        "sourceGeneratedAt": packet["generatedAt"],
        "sourcePostCount": len(packet["posts"]),
        "sourceListCount": packet["listsRequested"],
        "executionLineage": lineage,
        **{field: deepcopy(request[field]) for field in CONTENT_FIELDS},
    }
    return payload


# 校验输入后生成当前简报与当日归档。
def publish(root=ROOT, now=None):
    data = root / "data"
    payload = build_publication(
        read_json(data / "x-intelligence-publish-request.json"),
        read_json(data / "x-intelligence-input.json"),
        now,
    )
    # 同一天重发直接替换当天归档；两个文件由 Actions 一次提交。
    write_json(data / "x-intelligence.json", payload)
    write_json(data / "x-intelligence" / "archive" / f"{payload['reportDate']}.json", payload)
    print(f"Prepared X report {payload['reportDate']}: {payload['sourcePostCount']} posts, {len(payload['actionItems'])} opportunities")
    return payload


def main():
    try:
        publish()
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        raise SystemExit(f"X publication error: {exc}") from None


if __name__ == "__main__":
    main()

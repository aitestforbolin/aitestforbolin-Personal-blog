#!/usr/bin/env python3
# 用途：校验 X 写稿的字段和原帖链接，一次生成正文、当日归档和成功状态；邮件只发送、不回写。
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime
from email.message import EmailMessage
import json
import os
from pathlib import Path
import smtplib
import ssl
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SHANGHAI = ZoneInfo("Asia/Shanghai")
CONTENT_FIELDS = ("overview", "homeHighlights", "actionItems", "categories")
CATEGORIES = (("crypto", "币圈 / Web3"), ("ai", "AI / 科技"), ("macro", "宏观 / 美股"))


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
    require(isinstance(categories, list) and len(categories) == 3, "expected crypto, ai and macro categories")
    for category, (category_id, name) in zip(categories, CATEGORIES):
        require(isinstance(category, dict) and category.get("id") == category_id and category.get("name") == name, "invalid category order or name")
        require(isinstance(category.get("items"), list), "category items must be an array")
        for item in category["items"]:
            validate_item(item, ("title", "summary"))
    if not packet["posts"]:
        require(not actions and not request["homeHighlights"] and all(not c["items"] for c in categories), "empty input cannot produce news or opportunities")


# 将写稿结果、采集信息和执行回执组装成网站内容及状态。
def build_publication(request, packet, receipt, now=None):
    validate_writing(request, packet)
    now = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    source_time = datetime.fromisoformat(packet["generatedAt"].replace("Z", "+00:00"))
    require(source_time.tzinfo is not None and source_time.astimezone(SHANGHAI).date() == now.date(), "input packet is not from today in Asia/Shanghai")
    require(receipt.get("requestId") == request["requestId"], "input status does not match writing request")
    require(receipt.get("stages", {}).get("collection", {}).get("status") in {"success", "empty_valid"}, "collection did not succeed")
    require(receipt.get("stages", {}).get("validation", {}).get("status") == "success", "input validation did not succeed")
    published_at = now.isoformat()
    lineage = deepcopy(packet["executionLineage"])
    lineage.pop("schemaVersion", None)
    lineage["publishedAt"] = published_at
    payload = {
        "schemaVersion": 2, "status": "success", "reportDate": now.date().isoformat(),
        "generatedAt": published_at, "sourceGeneratedAt": packet["generatedAt"],
        "sourcePostCount": len(packet["posts"]), "sourceListCount": packet["listsRequested"],
        "executionLineage": lineage,
        "executionStatus": {"collection": receipt["stages"]["collection"]["status"], "validation": "success", "publication": {"status": "success"}},
        **{field: deepcopy(request[field]) for field in CONTENT_FIELDS},
    }
    status = deepcopy(receipt)
    status["result"] = "success"
    status.setdefault("timestamps", {}).update(publishedAt=published_at, completedAt=published_at)
    status.setdefault("stages", {})["publication"] = {"status": "success", "publishedAt": published_at}
    # 邮件结果只见于 Actions 日志，不在仓库维护通知状态。
    status["stages"].pop("notification", None)
    return payload, status


# 校验输入后生成当前简报、当日归档和发布状态。
def publish(root=ROOT, now=None):
    data = root / "data"
    payload, status = build_publication(
        read_json(data / "x-intelligence-publish-request.json"),
        read_json(data / "x-intelligence-input.json"),
        read_json(data / "x-intelligence-refresh-status.json"), now,
    )
    # 同一天重发直接替换当天归档；三个文件由 Actions 一次提交。
    write_json(data / "x-intelligence.json", payload)
    write_json(data / "x-intelligence" / "archive" / f"{payload['reportDate']}.json", payload)
    write_json(data / "x-intelligence-refresh-status.json", status)
    print(f"Prepared X report {payload['reportDate']}: {payload['sourcePostCount']} posts, {len(payload['actionItems'])} opportunities")
    return payload


def notify(result, run_url, root=ROOT):
    """成功或失败都发邮件；本函数不写文件，也不执行 Git。"""
    sender = os.getenv("ICLOUD_SMTP_USER", "").strip()
    password = os.getenv("ICLOUD_APP_PASSWORD", "").strip()
    recipient = os.getenv("EMAIL_NOTIFY_TO", "").strip()
    require(all((sender, password, recipient)), "iCloud email secrets are not configured")
    message = EmailMessage()
    message["From"], message["To"] = sender, recipient
    date = datetime.now(SHANGHAI).date().isoformat()
    if result == "success":
        payload = read_json(root / "data" / "x-intelligence.json")
        message["Subject"] = f"X 简报已发布｜{payload['reportDate']}"
        lines = [f"扫描 {payload['sourcePostCount']} 条帖子，整理 {len(payload['actionItems'])} 个可参与机会。"]
        lines.extend(f"{c['name']}：{len(c['items'])} 条" for c in payload["categories"])
        lines.extend(a["title"] for a in payload["actionItems"])
        lines.append("https://aitestforbolin.github.io/aitestforbolin-Personal-blog/x-intelligence/")
    else:
        message["Subject"] = f"X 简报发布失败｜{date}"
        lines = ["本次 X 简报发布工作流失败，请查看 Workflow 日志。"]
    message.set_content("\n".join([*lines, "", f"Workflow：{run_url}"]))
    try:
        with smtplib.SMTP("smtp.mail.me.com", 587, timeout=30) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(sender, password)
            require(not smtp.send_message(message), "email recipient rejected")
    except (OSError, smtplib.SMTPException) as exc:
        raise RuntimeError(f"iCloud SMTP failed ({type(exc).__name__})") from None
    print(f"X {result} email sent; no repository files changed.")


# 根据命令行参数执行发布或发送结果通知。
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--notify", choices=("success", "failure"))
    parser.add_argument("--run-url", default="")
    args = parser.parse_args()
    try:
        if args.notify:
            notify(args.notify, args.run_url)
        else:
            publish()
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        raise SystemExit(f"X publication error: {exc}") from None


if __name__ == "__main__":
    main()

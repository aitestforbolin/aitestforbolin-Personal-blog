#!/usr/bin/env python3
# 用途：核验 X 发布结果、发送邮件，并保存不会覆盖其他采集任务的终结回执。
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import subprocess

try:
    from scripts.execution_receipt import validate_receipt, write_json_atomic
    from scripts.x_intelligence_publication import SHANGHAI, require
except ModuleNotFoundError:
    from execution_receipt import validate_receipt, write_json_atomic
    from x_intelligence_publication import SHANGHAI, require

CURRENT = Path("data/x-intelligence.json")
RECEIPT = Path("data/x-intelligence-refresh-status.json")
ARCHIVES = Path("data/x-intelligence/archive")
RECEIPTS = Path("data/x-intelligence/run-receipts")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_message(payload, date, run_url, sender, recipient, reason=None):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Message-ID"] = make_msgid()
    if payload is None:
        message["Subject"] = f"X Intelligence 未更新｜{date}"
        lines = ["本次 X 阅读摘要未完成发布。", f"原因：{reason}"]
    else:
        message["Subject"] = f"X Intelligence 已更新｜{date}"
        actions = payload["actionItems"]
        lines = [f"扫描 {payload['sourcePostCount']} 条帖子，整理出 {len(actions)} 个可参与机会。"]
        lines.extend(f"{c['name']}：{len(c['items'])} 条" for c in payload["categories"])
        lines.extend(a["title"] for a in actions)
        lines.extend(["", "查看 Bolin Brief：https://aitestforbolin.github.io/aitestforbolin-Personal-blog/x-intelligence/"])
    lines.extend(["", f"本次 Workflow：{run_url}"])
    message.set_content("\n".join(lines))
    return message


def send_notification(payload, date, run_url, reason=None):
    sender = os.getenv("ICLOUD_SMTP_USER", "").strip()
    password = os.getenv("ICLOUD_APP_PASSWORD", "").strip()
    recipient = os.getenv("EMAIL_NOTIFY_TO", "").strip()
    if not all((sender, password, recipient)):
        return {"status": "failed", "reason": "iCloud email secrets are not configured"}
    message = build_message(payload, date, run_url, sender, recipient, reason)
    try:
        with smtplib.SMTP("smtp.mail.me.com", 587, timeout=30) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(sender, password)
            rejected = smtp.send_message(message)
            if rejected:
                raise smtplib.SMTPException("recipient rejected")
    except (OSError, smtplib.SMTPException) as exc:
        return {"status": "failed", "reason": f"iCloud SMTP failed ({type(exc).__name__})"}
    return {"status": "success", "messageId": str(message["Message-ID"])}


def verified_payload(date, rid, receipt):
    """在 workflow 已 fetch/reset 到远端后，核对正文、归档与真实发布提交。"""
    archive = ARCHIVES / f"{date}.json"
    data = archive.read_bytes()
    require(CURRENT.read_bytes() == data, "current and archive differ")
    payload = json.loads(data)
    require(payload.get("reportDate") == date and payload.get("status") == "success", "invalid published report")
    require(payload.get("executionLineage", {}).get("requestId") == rid, "published requestId mismatch")
    require(payload["executionLineage"].get("triggerSha") == receipt["lineage"].get("triggerSha"), "published triggerSha mismatch")
    require(receipt["stages"]["publication"]["status"] == "success", "publication receipt is not success")
    sha = receipt["stages"]["publication"].get("commitSha")
    require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha), "missing publication commit")
    subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], check=True)
    for path in (CURRENT, archive):
        committed = subprocess.check_output(["git", "show", f"{sha}:{path.as_posix()}"])
        require(committed == data, "publication commit contents differ")
    packet = load(Path("data/x-intelligence-input.json"))
    if packet.get("executionLineage", {}).get("requestId") == rid:
        require(payload.get("sourceGeneratedAt") == packet.get("generatedAt"), "published source time mismatch")
        require(payload.get("sourcePostCount") == len(packet["posts"]), "published post count mismatch")
    return payload


def prepare_terminal(request, published, run_url):
    rid = request.get("requestId")
    require(isinstance(rid, str) and re.fullmatch(r"[A-Za-z0-9._-]+", rid), "invalid requestId")
    date = datetime.now(SHANGHAI).date().isoformat()
    archive = ARCHIVES / f"{date}.json"
    receipt_archive = RECEIPTS / f"{date}--{rid}.json"
    if archive.exists() and load(archive).get("executionLineage", {}).get("requestId") != rid:
        print("Today's archive belongs to another request; no notification or receipt changes.")
        return None
    receipt = load(receipt_archive if receipt_archive.exists() else RECEIPT)
    if receipt.get("requestId") != rid:
        print("Current receipt belongs to another request; left unchanged.")
        return None
    receipt = deepcopy(receipt)
    # 已有成功发布可用于安全重跑；成功通知不重复发送。
    if receipt["stages"]["publication"]["status"] == "success":
        if receipt["stages"]["notification"]["status"] == "success":
            print("Publication and notification already completed.")
            return None
        published = True
    payload = None
    reason = "发布校验或推送失败，请查看 Workflow。"
    if published:
        payload = verified_payload(date, rid, receipt)
    else:
        receipt["stages"]["publication"] = {"status": "failed", "reason": reason}
    notification = send_notification(payload, date, run_url, reason)
    notification["completedAt"] = datetime.now(SHANGHAI).isoformat()
    receipt["stages"]["notification"] = notification
    receipt["result"] = ("success" if notification["status"] == "success" else "degraded") if published else "failed"
    validate_receipt(receipt)
    if notification["status"] != "success":
        print(f"::warning::{notification['reason']}")
    return {"date": date, "receipt": receipt}


def apply_terminal(result):
    """只重试持久化，不重发邮件；新采集任务的 current receipt 保持原样。"""
    receipt = result["receipt"]
    validate_receipt(receipt)
    date = result["date"]
    require(isinstance(date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date), "invalid receipt date")
    archive = RECEIPTS / f"{date}--{receipt['requestId']}.json"
    if archive.exists():
        old = load(archive)
        require(old.get("runId") == receipt["runId"], "receipt archive belongs to another run")
        require(old.get("lineage") == receipt["lineage"], "receipt archive lineage changed")
        require(old["stages"]["publication"] == receipt["stages"]["publication"] or old["stages"]["publication"]["status"] == "not_run", "publication changed while notifying")
    write_json_atomic(archive, receipt)
    current = load(RECEIPT)
    if current.get("runId") == receipt["runId"] and current.get("lineage") == receipt["lineage"] and current.get("timestamps") == receipt["timestamps"]:
        write_json_atomic(RECEIPT, receipt)
    else:
        print("A newer collection owns the current receipt; only the run archive was updated.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--request-file", type=Path)
    parser.add_argument("--published", action="store_true")
    parser.add_argument("--run-url", default="")
    parser.add_argument("--result-file", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply:
        apply_terminal(load(args.result_file))
    else:
        require(args.request_file is not None, "request file is required")
        result = prepare_terminal(load(args.request_file), args.published, args.run_url)
        if result is not None:
            write_json_atomic(args.result_file, result)


if __name__ == "__main__":
    main()

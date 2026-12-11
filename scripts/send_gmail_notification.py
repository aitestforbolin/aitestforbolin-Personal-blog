
#!/usr/bin/env python3
"""通过 iCloud 邮箱发送每日早报运行结果通知。"""

from __future__ import annotations

import argparse
import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATUS = ROOT / "data" / "run-status.json"


def parse_args() -> argparse.Namespace:
    """读取命令行参数，包括工作流链接和运行状态文件路径。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-url", required=True)
    parser.add_argument("--status-file", type=Path, default=DEFAULT_STATUS)
    return parser.parse_args()


def load_status(path: Path) -> dict:
    """读取运行状态 JSON，并检查状态是否属于支持的类型。"""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read run status from {path}") from exc
    if not isinstance(payload, dict) or payload.get("status") not in {
        "success", "no_new_session", "failed"
    }:
        raise RuntimeError("run-status.json has an unsupported status")
    return payload


def build_message(payload: dict, run_url: str, sender: str, recipient: str) -> EmailMessage:
    """根据早报运行状态生成对应主题和正文的通知邮件。"""
    status = payload["status"]
    as_of = str(payload.get("asOf") or "unknown")
    run_date = str(payload.get("runDate") or "unknown")
    post_url = str(payload.get("xPostUrl") or "").strip()
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient

    if status == "success" and payload.get("reasonCode") == "x_publication_paused":
        # 网站发布成功但 X 暂停时，邮件只确认网站发布结果。
        message["Subject"] = f"✅ 每日市场早报网站发布成功（X 暂停）｜{as_of}"
        lines = [
            f"{as_of} 的每日市场早报已完成网站发布。",
            "",
            "状态：早报页面与归档提交成功；X 自动发布处于临时暂停状态，本期未发布到 X。",
        ]
    elif status == "success":
        message["Subject"] = f"✅ 每日市场早报全部成功｜{as_of}"
        lines = [
            f"{as_of} 的每日市场早报已完成。",
            "",
            "状态：早报提交成功；X 发布成功。",
        ]
        if post_url:
            lines.extend(["", f"查看 X：{post_url}"])
    elif status == "no_new_session":
        # 没有新交易日时，说明无需更新的日期和原因。
        message["Subject"] = f"ℹ️ 每日市场早报无需更新｜{run_date}"
        lines = [
            f"{run_date} 没有需要发布的新交易日早报。",
            "",
            f"原因：{payload.get('reasonCode') or 'no_new_session'}",
            f"当前最新交易日：{as_of}",
        ]
    else:
        # 失败通知列出停留阶段、原因代码和工作流入口。
        message["Subject"] = f"⚠️ 每日市场早报异常｜{run_date}"
        lines = [
            f"{run_date} 的每日市场早报自动化未完成。",
            "",
            f"失败阶段：{payload.get('stage') or 'unknown'}",
            f"原因代码：{payload.get('reasonCode') or 'unknown'}",
        ]
        if post_url:
            lines.extend(["", f"已确认的 X Post：{post_url}"])

    lines.extend(
        [
            "",
            f"查看本次 Workflow：{run_url}",
            "",
            "本邮件内容仅依据 data/run-status.json 生成。",
        ]
    )
    message.set_content("\n".join(lines))
    return message


def main() -> int:
    """读取运行状态和邮箱配置，连接 iCloud SMTP 并发送通知邮件。"""
    args = parse_args()
    username = os.getenv("ICLOUD_SMTP_USER", "").strip()
    app_password = os.getenv("ICLOUD_APP_PASSWORD", "").strip()
    recipient = os.getenv("EMAIL_NOTIFY_TO", "").strip()

    if not username or not app_password or not recipient:
        print(
            "ERROR: Email notification unavailable; configure ICLOUD_SMTP_USER, "
            "ICLOUD_APP_PASSWORD, and EMAIL_NOTIFY_TO repository secrets."
        )
        return 2

    payload = load_status(args.status_file)
    message = build_message(payload, args.run_url, username, recipient)

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP("smtp.mail.me.com", 587, timeout=30) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(username, app_password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        print("ERROR: iCloud SMTP authentication failed; check the app-specific password.")
        return 3
    except (OSError, smtplib.SMTPException) as exc:
        print(f"ERROR: iCloud SMTP delivery failed ({type(exc).__name__}).")
        return 4

    print(f"iCloud Mail {payload['status']} notification sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

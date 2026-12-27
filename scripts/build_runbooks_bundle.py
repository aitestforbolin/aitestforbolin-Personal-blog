#!/usr/bin/env python3
"""将 工作流说明书/*.md 打包为前端可读的静态 JSON（仅写入构建产物，不提交回 Git）。"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
RUNBOOKS_DIR = ROOT / "工作流说明书"
TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
SYNC_RE = re.compile(r"^>\s*最后同步[:：]\s*(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)


def parse_runbook(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    title_match = TITLE_RE.search(text)
    raw_title = title_match.group(1).strip() if title_match else path.stem
    title = re.sub(r"\s*[·・]\s*工作流说明书\s*$", "", raw_title).strip() or path.stem
    sync_match = SYNC_RE.search(text)
    last_synced = sync_match.group(1) if sync_match else ""
    return {
        "slug": path.stem,
        "filename": path.name,
        "path": f"工作流说明书/{path.name}",
        "title": title,
        "lastSynced": last_synced,
        "markdown": text,
    }


def build_bundle(runbooks_dir: Path = RUNBOOKS_DIR) -> dict:
    if not runbooks_dir.is_dir():
        raise FileNotFoundError(f"Runbooks directory not found: {runbooks_dir}")
    files = sorted(runbooks_dir.glob("*.md"), key=lambda p: p.name)
    runbooks = [parse_runbook(path) for path in files]
    return {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sourceDir": runbooks_dir.name,
        "runbooks": runbooks,
    }


def validate_bundle(bundle: dict) -> list[str]:
    errors: list[str] = []
    runbooks = bundle.get("runbooks", [])
    if not runbooks:
        errors.append("工作流说明书目录下未找到任何 .md 文件")
        return errors
    for item in runbooks:
        if not item.get("title"):
            errors.append(f"{item['path']}: 缺少一级标题")
        if not item.get("lastSynced"):
            errors.append(f"{item['path']}: 缺少 `> 最后同步：YYYY-MM-DD` 标记")
        if not item.get("markdown", "").strip():
            errors.append(f"{item['path']}: 内容为空")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build runbooks JSON bundle from 工作流说明书/*.md")
    parser.add_argument(
        "--output",
        default="_site/data/runbooks.json",
        help="Output JSON file path (default: _site/data/runbooks.json)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate runbooks without writing output",
    )
    args = parser.parse_args(argv)

    bundle = build_bundle()
    errors = validate_bundle(bundle)
    if errors:
        for err in errors:
            print(f"[ERROR] {err}", file=sys.stderr)
        return 1

    if args.check:
        print(f"OK: validated {len(bundle['runbooks'])} runbooks.")
        return 0

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(bundle, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(bundle['runbooks'])} runbooks to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

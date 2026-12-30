#!/usr/bin/env python3
# 用途：校验单期候选《新发现》数据、写入当期主文件并追加归档与索引供 Actions 自动发布。
"""Validate a single-edition New Findings candidate against archive history and publish."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = ROOT / "data" / "new-findings.json"
CHECK_SCRIPT = ROOT / "scripts" / "check_new_findings.py"


# 动态加载 scripts/check_new_findings.py，确保主干与本地共用同一套校验与归档逻辑。
def _load_checker():
    spec = importlib.util.spec_from_file_location("new_findings_check", CHECK_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载校验模块：{CHECK_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# 校验单期候选数据、保护既有归档不被篡改，写入单期主文件并更新归档与索引。
def publish(candidate_path: Path, target_path: Path = DEFAULT_TARGET) -> dict[str, object]:
    """Validate candidate single edition against archive history, update target if new, and sync index."""
    checker = _load_checker()
    candidate = checker.load_candidate_edition(candidate_path)
    archive_root = target_path.parent / "new-findings"
    existing_editions = checker.load_archive_editions(archive_root)

    edition_id = candidate["id"]
    slug = candidate["items"][0]["id"]
    existing_by_id = {entry["id"]: entry for entry in existing_editions}

    # 幂等保护：若期号已归档，仅当为最新一期且内容完全一致时放行无操作；否则拒绝篡改历史。
    if edition_id in existing_by_id:
        if existing_editions[0]["id"] != edition_id or candidate != existing_by_id[edition_id]:
            raise ValueError(f"{edition_id}：已存在归档，不允许篡改或覆写历史期次")
        checker.validate_edition(candidate, existing_editions, allow_existing_latest=True)
        index_path = archive_root / "index.json"
        if not index_path.exists():
            checker.write_archive_and_index(candidate, archive_root, existing_editions)
        return {
            "changed": False,
            "edition_id": edition_id,
            "slug": slug,
            "count": len(existing_editions),
            "archive_root": str(archive_root),
        }

    checker.validate_edition(candidate, existing_editions)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        json.dumps({"editions": [candidate]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    checker.write_archive_and_index(candidate, archive_root, existing_editions)
    return {
        "changed": True,
        "edition_id": edition_id,
        "slug": slug,
        "count": len(existing_editions) + 1,
        "archive_root": str(archive_root),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="来自投稿分支的单期候选 data/new-findings.json")
    parser.add_argument(
        "--target",
        type=Path,
        default=DEFAULT_TARGET,
        help="当前 main 上的目标 data/new-findings.json",
    )
    args = parser.parse_args(argv)
    try:
        result = publish(args.candidate, args.target)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        parser.exit(1, f"发布校验未通过：{error}\n")
    status = "已更新" if result["changed"] else "已是最新，无需重复提交"
    print(
        f"{status}：{result['edition_id']} ({result['slug']})，共 {result['count']} 期，归档已同步至 {result['archive_root']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

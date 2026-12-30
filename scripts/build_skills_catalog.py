#!/usr/bin/env python3
"""将 Skill说明书/*.md 与 .agents/skills/*/SKILL.md 打包为前端可读的静态 JSON（仅写入构建产物，不提交回 Git）。"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "Skill说明书"
REPO_SKILLS_DIR = ROOT / ".agents" / "skills"

TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
SYNC_RE = re.compile(r"^>\s*最后同步[:：]\s*(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)

GROUPS = [
    {
        "id": "local",
        "label": "本地工具 Skill",
        "subtitle": "桌面 Hermes Agent · 本地主动执行与记忆同步",
    },
    {
        "id": "global",
        "label": "跨账号全局 Skill",
        "subtitle": "Antigravity 账号云端 · 思考、复盘与 GitHub 工程",
    },
    {
        "id": "auto",
        "label": "自动内容生产流",
        "subtitle": "GitHub 仓库 .agents/skills/ · 云端定时自动读取（零手工维护）",
    },
]

FILENAME_TO_GROUP = {
    "本地工具Skill.md": "local",
    "跨账号全局Skill.md": "global",
    "自动内容生产流Skill.md": "auto",
}

AUTO_MIRROR_FILENAME = "自动内容生产流Skill.md"


def strip_code_ticks(text: str) -> str:
    value = text.strip()
    if len(value) >= 2 and value.startswith("`") and value.endswith("`"):
        return value[1:-1].strip()
    return value


def split_md_row(line: str) -> list[str]:
    trimmed = line.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|"):
        trimmed = trimmed[:-1]
    return [cell.strip() for cell in trimmed.split("|")]


def is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells)


def parse_markdown_catalog(path: Path) -> tuple[dict, list[dict]]:
    text = path.read_text(encoding="utf-8")
    title_match = TITLE_RE.search(text)
    raw_title = title_match.group(1).strip() if title_match else path.stem
    title = re.sub(r"\s*[·・]\s*说明书\s*$", "", raw_title).strip() or path.stem
    sync_match = SYNC_RE.search(text)
    last_synced = sync_match.group(1) if sync_match else ""
    group = FILENAME_TO_GROUP.get(path.name, "global")

    doc_meta = {
        "slug": path.stem,
        "filename": path.name,
        "path": f"{path.parent.name}/{path.name}",
        "group": group,
        "title": title,
        "lastSynced": last_synced,
    }

    skills: list[dict] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|"):
            header = split_md_row(lines[i])
            if i + 1 < len(lines) and is_separator_row(split_md_row(lines[i + 1])):
                i += 2
                while i < len(lines) and lines[i].strip().startswith("|"):
                    cells = split_md_row(lines[i])
                    if len(cells) >= 4 and cells[0]:
                        name = strip_code_ticks(cells[0])
                        invoke = strip_code_ticks(cells[1]) if len(cells) > 1 else ""
                        when_to_use = cells[2].strip() if len(cells) > 2 else ""
                        description = cells[3].strip() if len(cells) > 3 else ""
                        platform = cells[4].strip() if len(cells) > 4 else ""
                        trigger = cells[5].strip() if len(cells) > 5 else "主动呼出"
                        skills.append(
                            {
                                "id": name,
                                "name": name,
                                "group": group,
                                "invoke": invoke,
                                "whenToUse": when_to_use,
                                "description": description,
                                "platform": platform,
                                "trigger": trigger,
                                "sourcePath": doc_meta["path"],
                                "autoScanned": False,
                            }
                        )
                    i += 1
                continue
        i += 1

    return doc_meta, skills


def parse_frontmatter(text: str) -> dict[str, str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    result: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.startswith((" ", "\t", "-")):
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        result[key] = val
    return result


def scan_repo_skills(repo_skills_dir: Path = REPO_SKILLS_DIR) -> list[dict]:
    if not repo_skills_dir.is_dir():
        return []
    skills: list[dict] = []
    for skill_md in sorted(repo_skills_dir.glob("*/SKILL.md"), key=lambda p: p.parent.name):
        text = skill_md.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        name = fm.get("name") or skill_md.parent.name
        description = fm.get("description") or ""
        rel_path = f".agents/skills/{skill_md.parent.name}/SKILL.md"
        is_verify = "verify" in name or "巡检" in description
        skills.append(
            {
                "id": name,
                "name": name,
                "group": "auto",
                "invoke": "由云端定时任务自动加载",
                "whenToUse": "全站异常巡检与分级自愈（正常静默、异常告警/自愈）" if is_verify else "云端定时栏目内容生产与自动发布",
                "description": description,
                "platform": "GitHub 仓库 · 云端 Agent",
                "trigger": "定时自动",
                "sourcePath": rel_path,
                "autoScanned": True,
            }
        )
    return skills


def build_catalog(
    docs_dir: Path = DOCS_DIR,
    repo_skills_dir: Path = REPO_SKILLS_DIR,
) -> dict:
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"Skill说明书 directory not found: {docs_dir}")

    docs: list[dict] = []
    skills: list[dict] = []
    auto_mirror_names: set[str] | None = None

    for md_path in sorted(docs_dir.glob("*.md"), key=lambda p: p.name):
        doc_meta, parsed_skills = parse_markdown_catalog(md_path)
        docs.append(doc_meta)
        if md_path.name == AUTO_MIRROR_FILENAME:
            auto_mirror_names = {s["name"] for s in parsed_skills}
        else:
            skills.extend(parsed_skills)

    repo_skills = scan_repo_skills(repo_skills_dir)
    skills.extend(repo_skills)

    group_order = {g["id"]: idx for idx, g in enumerate(GROUPS)}
    skills.sort(key=lambda s: (group_order.get(s["group"], 99), s["name"]))

    sync_dates = [d["lastSynced"] for d in docs if d.get("lastSynced")]
    last_synced = max(sync_dates) if sync_dates else ""

    return {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lastSynced": last_synced,
        "groups": GROUPS,
        "sources": docs,
        "skills": skills,
        "_autoMirrorNames": sorted(auto_mirror_names) if auto_mirror_names is not None else None,
    }


def validate_catalog(catalog: dict) -> list[str]:
    errors: list[str] = []
    sources = catalog.get("sources", [])
    skills = catalog.get("skills", [])

    if not sources:
        errors.append("Skill说明书目录下未找到任何 .md 文件")
    for doc in sources:
        if not doc.get("title"):
            errors.append(f"{doc['path']}: 缺少一级标题")
        if not doc.get("lastSynced"):
            errors.append(f"{doc['path']}: 缺少 `> 最后同步：YYYY-MM-DD` 标记")

    if not skills:
        errors.append("未解析到任何 Skill 条目")
        return errors

    seen: set[tuple[str, str]] = set()
    counts: dict[str, int] = {"local": 0, "global": 0, "auto": 0}
    for item in skills:
        key = (item.get("group", ""), item.get("id", ""))
        if key in seen:
            errors.append(f"重复的 Skill 条目: {key[0]}/{key[1]}")
        seen.add(key)
        if item.get("group") in counts:
            counts[item["group"]] += 1
        if not item.get("name"):
            errors.append(f"{item.get('sourcePath')}: 缺少 Skill 名称")
        if not item.get("description"):
            errors.append(f"{item.get('sourcePath')} ({item.get('name')}): 缺少一句话功能说明")

    for gid, count in counts.items():
        if count == 0:
            errors.append(f"分类 {gid} 下没有任何 Skill 条目")

    mirror_names = catalog.get("_autoMirrorNames")
    if mirror_names is not None:
        scanned_auto = {s["name"] for s in skills if s.get("group") == "auto"}
        mirror_set = set(mirror_names)
        missing = sorted(scanned_auto - mirror_set)
        extra = sorted(mirror_set - scanned_auto)
        if missing:
            errors.append(f"{AUTO_MIRROR_FILENAME} 漏记了仓库 Skill: {', '.join(missing)}")
        if extra:
            errors.append(f"{AUTO_MIRROR_FILENAME} 包含已不存在的仓库 Skill: {', '.join(extra)}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build skills catalog JSON from Skill说明书/*.md and .agents/skills/*/SKILL.md"
    )
    parser.add_argument(
        "--output",
        default="_site/data/skills-catalog.json",
        help="Output JSON file path (default: _site/data/skills-catalog.json)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate skills catalog without writing output",
    )
    args = parser.parse_args(argv)

    catalog = build_catalog()
    errors = validate_catalog(catalog)
    if errors:
        for err in errors:
            print(f"[ERROR] {err}", file=sys.stderr)
        return 1

    if args.check:
        print(f"OK: validated {len(catalog['skills'])} skills across {len(catalog['groups'])} groups.")
        return 0

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_payload = {k: v for k, v in catalog.items() if not k.startswith("_")}
    output_path.write_text(
        json.dumps(output_payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(catalog['skills'])} skills to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

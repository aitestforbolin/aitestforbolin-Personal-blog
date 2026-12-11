#!/usr/bin/env python3
# 用途：校验链路登记表中的文件归属，并生成 README 的工作流与脚本地图。
"""Validate data/pipeline-registry.json and generate the README pipeline map."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = REPO_ROOT / "data" / "pipeline-registry.json"
README_PATH = REPO_ROOT / "README.md"

START_MARKER = "<!-- PIPELINE_MAP:START -->"
END_MARKER = "<!-- PIPELINE_MAP:END -->"

TRIGGER_LABELS = {
    "hybrid": "混合 (Agent + Actions)",
    "actions": "GitHub Actions",
    "agent": "云端 Agent",
    "manual": "手动 / 请求触发",
    "worker": "Cloudflare Worker",
}

CATEGORY_LABELS = {
    "content": "内容生产",
    "market": "市场行情",
    "macro": "宏观与事件",
    "infra": "运维与工具",
}


# 读取各业务链路的文件归属登记表。
def load_registry(path: Path = REGISTRY_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


# 扫描仓库中的工作流、脚本和技能文件。
def discover_repo_assets(repo_root: Path = REPO_ROOT) -> dict[str, set[str]]:
    workflows = {
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / ".github" / "workflows").glob("*.y*ml")
        if p.is_file()
    }
    scripts = {
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / "scripts").iterdir()
        if p.is_file() and p.suffix in {".py", ".mjs", ".js", ".sh"}
    }
    skills = {
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / ".agents" / "skills").glob("*/SKILL.md")
        if p.is_file()
    }
    return {"workflows": workflows, "scripts": scripts, "skills": skills}


# 检查登记路径、重复编号和未登记文件，汇总错误。
def validate_registry(
    registry: dict[str, Any], repo_root: Path = REPO_ROOT
) -> list[str]:
    errors: list[str] = []
    pipelines = registry.get("pipelines")
    if not isinstance(pipelines, list) or not pipelines:
        return ["pipeline-registry.json must contain a non-empty 'pipelines' list."]

    seen_ids: set[str] = set()
    reg_workflows: set[str] = set()
    reg_scripts: set[str] = set()
    reg_skills: set[str] = set()

    # 去掉链接锚点后，检查登记的文件是否存在。
    def check_exists(rel_path: str, context: str) -> None:
        clean = rel_path.split("#", 1)[0]
        if not clean:
            return
        target = repo_root / clean
        if not target.exists():
            errors.append(f"Missing path in {context}: {rel_path}")

    for item in pipelines:
        pid = item.get("id", "<missing-id>")
        if pid in seen_ids:
            errors.append(f"Duplicate pipeline id: {pid}")
        seen_ids.add(pid)

        for wf in item.get("workflows", []):
            reg_workflows.add(wf)
            check_exists(wf, f"{pid}.workflows")
        for sc in item.get("scripts", []):
            reg_scripts.add(sc)
            check_exists(sc, f"{pid}.scripts")
        for sk in item.get("skills", []):
            reg_skills.add(sk)
            check_exists(sk, f"{pid}.skills")
        for df in item.get("dataFiles", []):
            check_exists(df, f"{pid}.dataFiles")
        for pg in item.get("pages", []):
            check_exists(pg, f"{pid}.pages")

        status_source = item.get("statusSource")
        if isinstance(status_source, dict) and status_source.get("path"):
            check_exists(status_source["path"], f"{pid}.statusSource")

        for idx, stage in enumerate(item.get("stages", [])):
            for sf in stage.get("files", []):
                check_exists(sf, f"{pid}.stages[{idx}].files")

    # 把仓库实际文件与登记表对照，找出未登记的工作流、脚本和技能。
    actual = discover_repo_assets(repo_root)
    missing_wf = sorted(actual["workflows"] - reg_workflows)
    missing_sc = sorted(actual["scripts"] - reg_scripts)
    missing_sk = sorted(actual["skills"] - reg_skills)

    for wf in missing_wf:
        errors.append(f"Unregistered workflow: {wf}")
    for sc in missing_sc:
        errors.append(f"Unregistered script: {sc}")
    for sk in missing_sk:
        errors.append(f"Unregistered skill: {sk}")

    return errors


# 把文件路径转换成 Markdown 链接。
def _md_link(path: str, label: str | None = None) -> str:
    text = label or Path(path).name
    return f"[`{text}`]({path})"


# 将同一链路的多个文件链接拼成表格单元格。
def _md_links(paths: list[str], use_skill_dir: bool = False) -> str:
    if not paths:
        return "—"
    parts = []
    for p in paths:
        if use_skill_dir:
            label = Path(p).parent.name
        elif p.endswith("/"):
            label = p
        else:
            label = Path(p).name
        parts.append(_md_link(p, label))
    return "<br>".join(parts)


# 根据触发方式、业务链路和产出生成 Mermaid 图。
def render_mermaid(pipelines: list[dict[str, Any]]) -> str:
    lines = [
        "```mermaid",
        "flowchart LR",
        '  subgraph Triggers["触发与调度层"]',
        '    T_HYB["云端 Agent + Actions 协同"]',
        '    T_ACT["GitHub Actions 定时/路径触发"]',
        '    T_AGT["云端 Agent 独立调度"]',
        '    T_MAN["手动 / 请求文件触发"]',
        '    T_WORKER["Cloudflare Worker / 浏览器"]',
        "  end",
        "",
        '  subgraph Pipelines["业务生产链路"]',
    ]

    for p in pipelines:
        node_id = "P_" + p["id"].replace("-", "_")
        wf_count = len(p.get("workflows", []))
        sc_count = len(p.get("scripts", []))
        lines.append(
            f'    {node_id}["{p["name"]} ({wf_count} yml / {sc_count} 脚本)"]'
        )
    lines.append("  end")
    lines.append("")
    lines.append('  subgraph Outputs["产出与触达"]')
    lines.append('    O_SITE["GitHub Pages 前端页面"]')
    lines.append('    O_BRANCH["独立数据分支 (market-briefing-data)"]')
    lines.append('    O_OPS["健康巡检 / Gmail 通知 / 链路地图"]')
    lines.append("  end")
    lines.append("")

    trigger_map = {
        "hybrid": "T_HYB",
        "actions": "T_ACT",
        "agent": "T_AGT",
        "manual": "T_MAN",
        "worker": "T_WORKER",
    }

    for p in pipelines:
        node_id = "P_" + p["id"].replace("-", "_")
        src = trigger_map.get(p.get("triggerMode", "actions"), "T_ACT")
        lines.append(f"  {src} --> {node_id}")
        if p.get("branches"):
            lines.append(f"  {node_id} --> O_BRANCH")
        if p.get("category") == "infra":
            lines.append(f"  {node_id} --> O_OPS")
        elif p.get("pages"):
            lines.append(f"  {node_id} --> O_SITE")

    lines.append("```")
    return "\n".join(lines)


# 汇总链路数量、索引表和脚本归属，生成 README 区块。
def render_readme_section(registry: dict[str, Any]) -> str:
    pipelines = registry["pipelines"]
    site_url = registry.get("siteUrl", "").rstrip("/")
    map_url = f"{site_url}/pipeline-map/" if site_url else "pipeline-map/"

    actual = discover_repo_assets()
    total_pipelines = len(pipelines)
    total_wf = len(actual["workflows"])
    total_sc = len(actual["scripts"])
    total_sk = len(actual["skills"])

    lines: list[str] = [
        START_MARKER,
        f"> 以下链路图与索引表由 [`data/pipeline-registry.json`](data/pipeline-registry.json) 自动生成（当前已登记 **{total_pipelines}** 条业务链路、**{total_wf}** 个 Workflow、**{total_sc}** 个脚本、**{total_sk}** 个 Skill）。",
        f"> 交互式可视化看板（带实时运行回执与文件反查）：[在线打开链路透视仪]({map_url}) · 本地入口：[`pipeline-map/`](pipeline-map/)",
        "",
        render_mermaid(pipelines),
        "",
        "### 按业务链路速查（点击直达文件）",
        "",
        "| 业务链路 | 触发模式 | Workflows | Skills / 规范 | 核心脚本 | 主要数据 & 页面 |",
        "|---|---|---|---|---|---|",
    ]

    for p in pipelines:
        t_label = TRIGGER_LABELS.get(p.get("triggerMode", ""), p.get("triggerMode", ""))
        wf_cell = _md_links(p.get("workflows", []))
        sk_cell = _md_links(p.get("skills", []), use_skill_dir=True)
        sc_cell = _md_links(p.get("scripts", []))
        outputs = []
        for df in p.get("dataFiles", [])[:2]:
            outputs.append(_md_link(df, Path(df).name))
        if len(p.get("dataFiles", [])) > 2:
            outputs.append(f"等 {len(p['dataFiles'])} 个 JSON")
        for br in p.get("branches", []):
            outputs.append(f"分支 `{br}`")
        for pg in p.get("pages", [])[:2]:
            clean_pg = pg.split("#", 1)[0]
            outputs.append(_md_link(clean_pg, pg))
        out_cell = "<br>".join(outputs) if outputs else "—"
        lines.append(
            f"| **{p['name']}** | {t_label} | {wf_cell} | {sk_cell} | {sc_cell} | {out_cell} |"
        )

    # Reverse lookup: script -> owning pipelines
    script_owners: dict[str, list[str]] = {}
    for p in pipelines:
        for sc in p.get("scripts", []):
            script_owners.setdefault(sc, []).append(p["name"])

    lines.extend(
        [
            "",
            "<details>",
            f"<summary>展开反查：全部 {len(script_owners)} 个 <code>scripts/</code> 文件归属表</summary>",
            "",
            "| 脚本文件 | 所属业务链路 |",
            "|---|---|",
        ]
    )
    for sc in sorted(script_owners):
        owners = "、".join(script_owners[sc])
        lines.append(f"| {_md_link(sc, sc)} | {owners} |")
    lines.extend(["", "</details>", END_MARKER])
    return "\n".join(lines)


# 仅替换 README 中两个标记之间的自动生成内容。
def sync_readme(readme_text: str, generated_block: str) -> str:
    if START_MARKER in readme_text and END_MARKER in readme_text:
        before = readme_text.split(START_MARKER, 1)[0]
        after = readme_text.split(END_MARKER, 1)[1]
        return f"{before}{generated_block}{after}"
    raise ValueError(
        f"README.md is missing {START_MARKER} ... {END_MARKER} markers."
    )


# 校验登记表，并按参数检查或更新 README 链路地图。
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate pipeline registry and sync README pipeline map."
    )
    parser.add_argument(
        "--check",
        "--validate-only",
        dest="check",
        action="store_true",
        help="Validate registry coverage and verify README.md is up to date without writing.",
    )
    args = parser.parse_args(argv)

    registry = load_registry()
    errors = validate_registry(registry)
    if errors:
        print("Pipeline registry validation FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    # 生成新链路地图，并与 README 中现有区块比较。
    generated = render_readme_section(registry)
    current_readme = README_PATH.read_text(encoding="utf-8")
    updated_readme = sync_readme(current_readme, generated)

    # 检查模式只报告是否过期，正常模式才写入 README。
    if args.check:
        if current_readme != updated_readme:
            print(
                "README.md pipeline map is out of date. Run: python scripts/build_pipeline_map.py",
                file=sys.stderr,
            )
            return 1
        print(
            f"OK: {len(registry['pipelines'])} pipelines validated and README.md is up to date."
        )
        return 0

    README_PATH.write_text(updated_readme, encoding="utf-8")
    print(
        f"Updated README.md with {len(registry['pipelines'])} validated pipelines."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

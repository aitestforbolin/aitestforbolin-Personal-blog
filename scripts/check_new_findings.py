"""Validate a single-edition New Findings payload against archive history and sync index."""
import argparse
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
EDITION = re.compile(r"\d{4}-\d{2}-\d{2}-\d{2}")
EVIDENCE = {"官方确认", "多人独立实测", "单一报告"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def nonempty(text):
    return isinstance(text, str) and bool(text.strip())


def source_key(url):
    parsed = urlsplit(url)
    require(parsed.scheme in {"http", "https"} and parsed.hostname, "原文链接须为 HTTP(S)")
    query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"}
    ]
    return parsed.hostname.removeprefix("www."), parsed.path.rstrip("/"), urlencode(sorted(query))


def title_key(title):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", title).casefold())


def validate_sections(topic, sections):
    require(isinstance(sections, list) and len(sections) > 0, f"{topic}：sections 须为非空列表")
    for idx, sec in enumerate(sections, 1):
        require(isinstance(sec, dict), f"{topic}：第 {idx} 节格式无效")
        require(nonempty(sec.get("heading")), f"{topic}：第 {idx} 节缺少小标题")
        paragraphs = sec.get("paragraphs")
        require(
            isinstance(paragraphs, list) and len(paragraphs) > 0 and all(map(nonempty, paragraphs)),
            f"{topic}：第 {idx} 节须包含非空段落列表",
        )


def validate_str_list(topic, field, value):
    require(isinstance(value, list) and all(map(nonempty, value)), f"{topic}：{field} 须为非空文本列表")


def validate_edition_structure(edition):
    require(isinstance(edition, dict), "期次数据须为 JSON 对象")
    id_ = edition.get("id")
    require(isinstance(id_, str) and EDITION.fullmatch(id_), f"{id_}：期号格式应为 YYYY-MM-DD-NN")
    require(edition.get("date") == str(date.fromisoformat(id_[:10])), f"{id_}：日期与期号须一致")
    items = edition.get("items")
    require(isinstance(items, list) and len(items) == 1, f"{id_}：单期模式下每期须且仅须有 1 篇")

    item = items[0]
    require(isinstance(item, dict), f"{id_}：条目须为 JSON 对象")
    topic = item.get("id")
    require(isinstance(topic, str) and SLUG.fullmatch(topic), f"{id_}：条目键无效：{topic}")
    require(all(nonempty(item.get(k)) for k in ("title", "summary", "category")), f"{topic}：缺标题、摘要或分类")
    require(item.get("evidence") in EVIDENCE, f"{topic}：缺少有效证据标签")

    validate_sections(topic, item.get("sections"))
    if "caveats" in item and item["caveats"] is not None:
        validate_str_list(topic, "caveats", item["caveats"])
    if "next_step" in item and item["next_step"] is not None:
        validate_str_list(topic, "next_step", item["next_step"])
    if "reading_minutes" in item and item["reading_minutes"] is not None:
        require(
            isinstance(item["reading_minutes"], int) and 1 <= item["reading_minutes"] <= 30,
            f"{topic}：reading_minutes 须为 1–30 的整数",
        )

    sources = item.get("sources")
    require(isinstance(sources, list) and len(sources) > 0, f"{topic}：至少提供一个原文")
    normalized_sources = set()
    for source in sources:
        require(isinstance(source, dict) and nonempty(source.get("title")), f"{topic}：缺来源名称")
        normalized_sources.add(source_key(source["url"]))
    return item, normalized_sources


def load_candidate_edition(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(payload, dict) and isinstance(payload.get("editions"), list), f"{path} 缺少有效的 editions 列表")
    editions = payload["editions"]
    require(len(editions) == 1, "单期模式下 data/new-findings.json 须且仅须包含最新 1 期")
    return editions[0]


def load_archive_editions(archive_root: Path) -> list[dict]:
    archive_dir = archive_root / "archive"
    if not archive_dir.exists():
        return []
    editions = []
    for path in sorted(archive_dir.glob("*.json"), reverse=True):
        edition = json.loads(path.read_text(encoding="utf-8"))
        require(edition.get("id") == path.stem, f"归档文件名与期号不一致：{path.name}")
        editions.append(edition)
    editions.sort(key=lambda entry: entry["id"], reverse=True)
    return editions


def validate_edition(edition: dict, existing_editions: list[dict] | None = None, *, allow_existing_latest: bool = False):
    item, candidate_sources = validate_edition_structure(edition)
    if not existing_editions:
        return

    edition_id = edition["id"]
    latest_existing = existing_editions[0]
    history = existing_editions

    if allow_existing_latest and edition_id == latest_existing["id"]:
        require(edition == latest_existing, f"{edition_id}：已存在归档，不允许篡改内容")
        history = existing_editions[1:]
    else:
        require(edition_id > latest_existing["id"], f"{edition_id}：新期号须晚于现有最新期 {latest_existing['id']}")

    topic = item["id"]
    candidate_title = title_key(item["title"])
    require(bool(candidate_title), f"{topic}：标题缺少有效字符")

    for old in history:
        old_item = old["items"][0]
        require(old_item["id"] != topic, f"{topic}：条目键与历史期 {old['id']} 重复")
        require(title_key(old_item["title"]) != candidate_title, f"{topic}：标题与历史期 {old['id']} 重复")
        old_sources = {source_key(src["url"]) for src in old_item.get("sources", [])}
        overlap = candidate_sources & old_sources
        require(not overlap, f"{topic}：来源链接与历史期 {old['id']} 重复")


def build_index_payload(editions: list[dict]) -> dict:
    index_entries = []
    for edition in editions:
        edition_id = edition["id"]
        lead = edition["items"][0]
        index_entries.append(
            {
                "id": edition_id,
                "date": edition["date"],
                "slug": lead["id"],
                "category": lead["category"],
                "title": lead["title"],
                "summary": lead["summary"],
                "evidence": lead.get("evidence", ""),
                "reading_minutes": lead.get("reading_minutes"),
                "path": f"archive/{edition_id}.json",
            }
        )
    return {
        "schemaVersion": 1,
        "count": len(index_entries),
        "latestId": index_entries[0]["id"] if index_entries else None,
        "editions": index_entries,
    }


def write_archive_and_index(edition: dict, archive_root: Path, existing_editions: list[dict]) -> Path:
    """Write the new per-edition archive JSON (without touching older files) and rebuild index.json."""
    archive_dir = archive_root / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    edition_id = edition["id"]
    dest = archive_dir / f"{edition_id}.json"
    if not dest.exists():
        dest.write_text(
            json.dumps(edition, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    merged = [edition] + [entry for entry in existing_editions if entry["id"] != edition_id]
    merged.sort(key=lambda entry: entry["id"], reverse=True)
    index_payload = build_index_payload(merged)
    (archive_root / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return archive_root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="单期候选 data/new-findings.json")
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=None,
        help="归档目录（默认为候选文件同级 new-findings/）",
    )
    parser.add_argument(
        "--allow-existing",
        action="store_true",
        help="允许候选文件与归档最新一期完全一致（用于日常巡检已发布状态）",
    )
    args = parser.parse_args()
    archive_root = args.archive_dir or (args.candidate.parent / "new-findings")
    try:
        edition = load_candidate_edition(args.candidate)
        existing = load_archive_editions(archive_root)
        validate_edition(edition, existing, allow_existing_latest=args.allow_existing)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        parser.exit(1, f"检查未通过：{error}\n")
    print(f"检查通过：{edition['id']} ({edition['items'][0]['id']})，历史归档 {len(existing)} 期")


if __name__ == "__main__":
    main()

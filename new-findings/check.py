"""Validate public New Findings editions, preserve history, and sync per-edition archives."""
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


def validate(editions):
    ids = [edition["id"] for edition in editions]
    require(ids == sorted(set(ids), reverse=True), "期号必须唯一，并按新到旧排列")
    last_topic, by_title, by_source = {}, {}, {}
    for edition in reversed(editions):
        id_ = edition["id"]
        require(EDITION.fullmatch(id_), f"{id_}：期号格式应为 YYYY-MM-DD-NN")
        require(edition["date"] == str(date.fromisoformat(id_[:10])), f"{id_}：日期与期号须一致")
        require(1 <= len(edition["items"]) <= 5, f"{id_}：每期须有 1–5 条")
        current = set()
        for item in edition["items"]:
            topic = item["id"]
            require(SLUG.fullmatch(topic) and topic not in current, f"{id_}：条目键无效或本期重复：{topic}")
            current.add(topic)
            require(all(nonempty(item.get(k)) for k in ("title", "summary", "category")), f"{topic}：缺标题、摘要或分类")
            require(item.get("evidence") in EVIDENCE, f"{topic}：缺少有效证据标签")

            has_sections = "sections" in item and item["sections"] is not None
            has_details = "details" in item and item["details"] is not None
            require(has_sections or has_details, f"{topic}：须提供 sections 或 details 正文")
            if has_sections:
                validate_sections(topic, item["sections"])
            if has_details:
                validate_str_list(topic, "details", item["details"])
            if "caveats" in item and item["caveats"] is not None:
                validate_str_list(topic, "caveats", item["caveats"])
            if "next_step" in item and item["next_step"] is not None:
                validate_str_list(topic, "next_step", item["next_step"])
            if "reading_minutes" in item and item["reading_minutes"] is not None:
                require(
                    isinstance(item["reading_minutes"], int) and 1 <= item["reading_minutes"] <= 30,
                    f"{topic}：reading_minutes 须为 1–30 的整数",
                )

            require(isinstance(item["sources"], list) and item["sources"], f"{topic}：至少提供一个原文")
            sources = set()
            for source in item["sources"]:
                require(nonempty(source.get("title")), f"{topic}：缺来源名称")
                sources.add(source_key(source["url"]))

            if topic in last_topic:
                require(
                    last_topic[topic] != id_
                    and item.get("update_of") == last_topic[topic]
                    and nonempty(item.get("what_changed")),
                    f"{topic}：已刊。续报须指向最近一期并说明实质变化",
                )
            else:
                require(not item.get("update_of") and not item.get("what_changed"), f"{topic}：续报找不到原条目")

            title = title_key(item["title"])
            require(title and by_title.get(title, topic) == topic, f"{topic}：换用条目键后仍与已刊标题重复")
            shared = set().union(*(by_source.get(s, set()) for s in sources)) - {topic}
            require(not shared or nonempty(item.get("why_distinct")), f"{topic}：与其他条目共用来源，须注明用途有何不同")
            for source in sources:
                by_source.setdefault(source, set()).add(topic)
            last_topic[topic] = id_
            by_title[title] = topic


def sync_archive(editions, candidate_path: Path):
    """Write per-edition archive JSON files and lightweight index.json alongside candidate."""
    archive_root = candidate_path.parent / "new-findings"
    archive_dir = archive_root / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    index_entries = []
    for edition in editions:
        edition_id = edition["id"]
        rel_path = f"archive/{edition_id}.json"
        dest = archive_dir / f"{edition_id}.json"
        dest.write_text(
            json.dumps(edition, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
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
                "item_count": len(edition["items"]),
                "path": rel_path,
            }
        )

    index_payload = {
        "schemaVersion": 1,
        "count": len(index_entries),
        "latestId": index_entries[0]["id"] if index_entries else None,
        "editions": index_entries,
    }
    (archive_root / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return archive_root


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))["editions"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--previous", type=Path, help="发布前从 main 读取的当前文件")
    parser.add_argument(
        "--sync-archive",
        action="store_true",
        help="校验通过后同步生成 data/new-findings/index.json 与各期独立归档 JSON",
    )
    args = parser.parse_args()
    try:
        editions = read(args.candidate)
        if args.previous:
            previous = read(args.previous)
            require(
                len(editions) == len(previous) + 1 and editions[1:] == previous,
                "每次只在文件开头新增一期。过去各期必须原样保留",
            )
        validate(editions)
        if args.sync_archive:
            archive_root = sync_archive(editions, args.candidate)
            print(f"归档已同步至 {archive_root}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, f"检查未通过：{error}\n")
    print(f"检查通过，共 {len(editions)} 期")


if __name__ == "__main__":
    main()

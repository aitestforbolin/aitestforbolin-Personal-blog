#!/usr/bin/env python3
# 用途：采集 RSS 与 YouTube 素材，按早晚时段筛选并去重后生成圆桌播客输入包。
"""Build morning (07:00) or evening (17:00) input packet for the 3-person Roundtable Podcast.

Features:
- Fetches upstream global RSS feeds + recent video titles/descriptions/subtitles from the 7 seed YouTube channels.
- Enforces strict physical deduplication against `data/roundtable/seen_ledger.json` so morning and evening
  30-minute episodes never repeat stories already covered in previous runs.
-Prioritizes slot-matched items (`morning` = overnight US/Europe/macro; `evening` = Asia/China daytime & social currents).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "roundtable" / "sources.json"
LEDGER_PATH = ROOT / "data" / "roundtable" / "seen_ledger.json"
PACKET_PATH = ROOT / "data" / "roundtable" / "latest_input_packet.json"


# 清理标题的空白和标点，用于识别重复素材。
def normalize_title(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", html.unescape(text or "")).strip().lower()
    cleaned = re.sub(r"[^\w\u4e00-\u9fff ]+", "", cleaned)
    return cleaned


# 优先用链接生成素材指纹，无链接时改用标题。
def item_fingerprint(url: str, title: str) -> str:
    base = (url or "").strip() or normalize_title(title)
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


# 读取 JSON 配置或记录，缺失或解析失败时返回默认值。
def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


# 删除超过保留期限的素材和话题记录。
def prune_ledger(ledger: dict, now: datetime, retention_days: int = 10) -> dict:
    cutoff = (now - timedelta(days=retention_days)).isoformat()
    seen_items = [
        it for it in ledger.get("seenItems", [])
        if (it.get("seenAt") or "") >= cutoff
    ]
    covered_topics = [
        tp for tp in ledger.get("coveredTopics", [])
        if (tp.get("coveredAt") or "") >= cutoff
    ]
    return {
        "schemaVersion": 1,
        "updatedAt": now.isoformat(timespec="seconds"),
        "retentionDays": retention_days,
        "seenItems": seen_items,
        "coveredTopics": covered_topics,
    }


# 去除 HTML 标签并还原实体字符，保留纯文本。
def strip_tags(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# 兼容 RSS 和 Atom 格式，提取候选报道及来源信息。
def parse_rss_xml(xml_bytes: bytes, source_meta: dict, limit: int = 12) -> list[dict]:
    items: list[dict] = []
    root = ET.fromstring(xml_bytes)
    # RSS 2.0 <item> or Atom <entry>
    nodes = root.findall(".//item")
    is_atom = False
    if not nodes:
        nodes = root.findall(".//{http://www.w3.org/2005/Atom}entry")
        is_atom = True

    for node in nodes[:limit]:
        if is_atom:
            ns = "{http://www.w3.org/2005/Atom}"
            title = (node.findtext(f"{ns}title") or "").strip()
            summary = strip_tags(node.findtext(f"{ns}summary") or node.findtext(f"{ns}content") or "")
            link_el = node.find(f"{ns}link")
            link = (link_el.attrib.get("href") if link_el is not None else "") or ""
            pub = (node.findtext(f"{ns}updated") or node.findtext(f"{ns}published") or "").strip()
        else:
            title = strip_tags(node.findtext("title") or "")
            summary = strip_tags(node.findtext("description") or "")
            link = (node.findtext("link") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()

        if not title:
            continue
        items.append({
            "fingerprint": item_fingerprint(link, title),
            "titleHash": hashlib.sha1(normalize_title(title).encode("utf-8")).hexdigest()[:16],
            "sourceId": source_meta["id"],
            "sourceName": source_meta["name"],
            "sourceType": "upstream_rss",
            "slotAffinity": source_meta.get("slotAffinity", "both"),
            "category": source_meta.get("category", "general"),
            "title": title,
            "summary": summary[:420],
            "url": link,
            "publishedRaw": pub,
        })
    return items


# 逐个抓取订阅源，汇总候选素材和各源错误。
def fetch_rss_feeds(feeds: list[dict]) -> tuple[list[dict], list[str]]:
    collected: list[dict] = []
    errors: list[str] = []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; BolinBriefRoundtable/1.0)"}
    for feed in feeds:
        try:
            req = urllib.request.Request(feed["url"], headers=headers)
            with urllib.request.urlopen(req, timeout=12) as resp:
                xml_bytes = resp.read()
            collected.extend(parse_rss_xml(xml_bytes, feed))
        except Exception as exc:
            errors.append(f"{feed['id']}: {exc}")
    return collected, errors


# 调用 yt-dlp 读取频道近期视频元数据，记录无法采集的频道。
def fetch_youtube_seed_channels(channels: list[dict], max_per_channel: int = 3) -> tuple[list[dict], list[str]]:
    """Use yt-dlp flat-playlist + metadata extraction if available; degrade cleanly if blocked."""
    collected: list[dict] = []
    errors: list[str] = []
    for ch in channels:
        try:
            cmd = [
                "yt-dlp",
                "--flat-playlist",
                "--playlist-end",
                str(max_per_channel),
                "--dump-single-json",
                "--no-warnings",
                ch["handleUrl"],
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
            if res.returncode != 0 or not res.stdout.strip():
                errors.append(f"{ch['id']}: yt-dlp exit {res.returncode}")
                continue
            payload = json.loads(res.stdout)
            for entry in (payload.get("entries") or [])[:max_per_channel]:
                vid = entry.get("id") or ""
                title = (entry.get("title") or "").strip()
                if not title:
                    continue
                url = entry.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")
                if url and not url.startswith("http"):
                    url = f"https://www.youtube.com/watch?v={vid}"
                desc = strip_tags(entry.get("description") or "")[:400]
                collected.append({
                    "fingerprint": item_fingerprint(url, title),
                    "titleHash": hashlib.sha1(normalize_title(title).encode("utf-8")).hexdigest()[:16],
                    "sourceId": ch["id"],
                    "sourceName": ch["name"],
                    "sourceType": "seed_youtube",
                    "slotAffinity": ch.get("slotAffinity", "both"),
                    "lens": ch.get("lens", ""),
                    "title": title,
                    "summary": desc,
                    "url": url,
                })
        except FileNotFoundError:
            errors.append("yt-dlp not installed")
            break
        except Exception as exc:
            errors.append(f"{ch['id']}: {exc}")
    return collected, errors


# 排除历史和本批重复素材，按早晚档偏好排序。
def filter_and_rank_candidates(
    raw_items: list[dict],
    ledger: dict,
    slot: str,
) -> list[dict]:
    seen_fps = {it.get("fingerprint") for it in ledger.get("seenItems", [])}
    seen_title_hashes = {it.get("titleHash") for it in ledger.get("seenItems", []) if it.get("titleHash")}

    batch_fps: set[str] = set()
    batch_titles: set[str] = set()
    fresh: list[dict] = []

    for item in raw_items:
        fp = item["fingerprint"]
        th = item.get("titleHash", "")
        if fp in seen_fps or (th and th in seen_title_hashes):
            continue
        if fp in batch_fps or (th and th in batch_titles):
            continue
        batch_fps.add(fp)
        if th:
            batch_titles.add(th)
        fresh.append(item)

    def sort_key(it: dict) -> tuple[int, int]:
        aff = it.get("slotAffinity", "both")
        aff_score = 0 if aff == slot else (1 if aff == "both" else 2)
        type_score = 0 if it.get("sourceType") == "seed_youtube" else 1
        return (aff_score, type_score)

    fresh.sort(key=sort_key)
    return fresh


# 读取时段和来源配置，采集素材并保存输入包与去重记录。
def main() -> int:
    parser = argparse.ArgumentParser(description="Build deduplicated roundtable input packet.")
    parser.add_argument("--slot", choices=["morning", "evening", "auto"], default="auto")
    parser.add_argument("--skip-youtube", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()

    cfg = load_json(SOURCES_PATH, {})
    if not cfg.get("cast") or not cfg.get("upstreamRssFeeds"):
        raise SystemExit("Invalid data/roundtable/sources.json")

    now = datetime.now(SHANGHAI)
    slot = args.slot
    if slot == "auto":
        slot = "morning" if now.hour < 12 else "evening"

    # 按配置的保留天数清理已使用素材和已覆盖话题。
    ledger = prune_ledger(
        load_json(LEDGER_PATH, {"schemaVersion": 1, "seenItems": [], "coveredTopics": []}),
        now,
        retention_days=int(cfg.get("podcast", {}).get("dedupRetentionDays", 10)),
    )

    if args.validate_only:
        print(f"VALIDATE_OK slot={slot} cast={list(cfg['cast'].keys())} feeds={len(cfg['upstreamRssFeeds'])}")
        return 0

    # 分别采集 RSS 和 YouTube，将单个来源错误汇总到输入包。
    rss_items, rss_errors = fetch_rss_feeds(cfg.get("upstreamRssFeeds", []))
    yt_items, yt_errors = ([], []) if args.skip_youtube else fetch_youtube_seed_channels(cfg.get("seedYoutubeChannels", []))

    # 合并候选素材，去除重复并按当前档位排序。
    fresh_candidates = filter_and_rank_candidates(rss_items + yt_items, ledger, slot)
    episode_id = f"{now.strftime('%Y-%m-%d')}-{slot}"

    packet = {
        "schemaVersion": 1,
        "episodeId": episode_id,
        "date": now.strftime("%Y-%m-%d"),
        "slot": slot,
        "slotLabel": "早间档 07:00（隔夜欧美与全球政经）" if slot == "morning" else "晚间档 17:00（亚太白天盘与社会暗流）",
        "generatedAt": now.isoformat(timespec="seconds"),
        "targetDurationMinutes": 30,
        "targetCharRange": cfg.get("podcast", {}).get("targetCharRange", [6800, 8500]),
        "recentlyCoveredTopicsDoNotRepeat": ledger.get("coveredTopics", [])[-20:],
        "stats": {
            "rawRssCount": len(rss_items),
            "rawYoutubeCount": len(yt_items),
            "freshCandidateCount": len(fresh_candidates),
            "rssErrors": rss_errors,
            "youtubeErrors": yt_errors,
        },
        "candidates": fresh_candidates[:45],
    }

    # 保存本档输入包及清理后的去重记录。
    PACKET_PATH.parent.mkdir(parents=True, exist_ok=True)
    PACKET_PATH.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"PACKET_OK episode={episode_id} fresh={len(fresh_candidates)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

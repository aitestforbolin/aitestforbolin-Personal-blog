#!/usr/bin/env python3
# 用途：每日采集过去24小时 RSS 正文与 YouTube 作者观点，不排序、不合并议题、不判断选题。
"""Collect a daily raw packet. Editorial choices belong to the writing stage."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, parse_qs, urlencode
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from roundtable_youtube import YoutubeExtractor, save_json, stamp, MIN_VIDEO_SECONDS, iso_duration

SHANGHAI = ZoneInfo("Asia/Shanghai")
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "roundtable"
SOURCES_PATH, LEDGER_PATH, PACKET_PATH, CACHE_PATH = [DATA / name for name in ("sources.json", "seen_ledger.json", "latest_input_packet.json", "youtube_cache.json")]
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; BolinRoundtable/2.0)"}


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def normalize_title(text):
    return re.sub(r"[^\w\u4e00-\u9fff ]+", "", re.sub(r"\s+", " ", html.unescape(text or "")).strip().lower())


def item_fingerprint(url, title):
    return hashlib.sha1(((url or "").strip() or normalize_title(title)).encode()).hexdigest()[:16]


def strip_tags(raw):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def published_at(value):
    result = stamp(value)
    if result:
        return result
    try:
        result = parsedate_to_datetime(value)
        return result if result.tzinfo else None
    except (ValueError, TypeError, IndexError):
        return None


def in_window(value, now):
    parsed = published_at(value)
    return parsed is not None and now - timedelta(hours=24) <= parsed <= now


def prune_ledger(ledger, now, retention_days=10):
    cutoff = now - timedelta(days=retention_days)
    seen, topics, keys, fingerprints = [], [], set(), set()
    for row in ledger.get("seenItems", []):
        if (stamp(row.get("seenAt")) or cutoff - timedelta(seconds=1)) < cutoff:
            continue
        if row.get("fingerprint") not in fingerprints:
            seen.append(row)
            fingerprints.add(row.get("fingerprint"))
    for row in ledger.get("coveredTopics", []):
        key = (row.get("episodeId"), row.get("topic"))
        if key in keys or (stamp(row.get("coveredAt")) or cutoff - timedelta(seconds=1)) < cutoff:
            continue
        keys.add(key)
        topics.append(row)
    return {"schemaVersion": 1, "updatedAt": now.isoformat(timespec="seconds"), "retentionDays": retention_days,
            "seenItems": seen, "coveredTopics": topics}


def fetch_bytes(url, timeout=9, limit=5_000_000):
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("Expected HTTP URL")
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout) as response:
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("Response size exceeds collection limit")
        return body


def fetch_page(url):
    return fetch_bytes(url).decode("utf-8", errors="replace")


def base_item(meta, title, url, published, source_type):
    return {"fingerprint": item_fingerprint(url, title),
            "titleHash": hashlib.sha1(normalize_title(title).encode()).hexdigest()[:16],
            "sourceId": meta["id"], "sourceName": meta["name"], "sourceType": source_type,
            "title": title, "url": url, "publishedRaw": published,
            "publishedAt": published_at(published).isoformat(), "summary": ""}


def parse_rss_xml(xml_bytes, source_meta, now):
    root = ET.fromstring(xml_bytes)
    nodes = root.findall(".//item")
    atom = not nodes
    if atom:
        nodes = root.findall(f".//{ATOM}entry")
    items = []
    for node in nodes:
        if atom:
            title = strip_tags(node.findtext(f"{ATOM}title") or "")
            links = node.findall(f"{ATOM}link")
            link = next((x.get("href", "") for x in links if x.get("rel", "alternate") == "alternate"), "")
            published = node.findtext(f"{ATOM}published") or node.findtext(f"{ATOM}updated") or ""
            summary = strip_tags(node.findtext(f"{ATOM}summary") or node.findtext(f"{ATOM}content") or "")
        else:
            title, link = strip_tags(node.findtext("title") or ""), (node.findtext("link") or "").strip()
            published, summary = node.findtext("pubDate") or "", strip_tags(node.findtext("description") or "")
        if title and link and in_window(published, now):
            item = base_item(source_meta, title, link, published, "upstream_rss")
            item.update(summary=summary[:420], category=source_meta.get("category", "general"))
            items.append(item)
    return items


def parse_youtube_atom(xml_bytes, meta, now):
    items = []
    for entry in ET.fromstring(xml_bytes).findall(f"{ATOM}entry"):
        published = entry.findtext(f"{ATOM}published") or ""  # Never substitute <updated>.
        video_id = entry.findtext(f"{YT}videoId") or ""
        title = (entry.findtext(f"{ATOM}title") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) or not title or not in_window(published, now):
            continue
        item = base_item(meta, title, f"https://www.youtube.com/watch?v={video_id}", published, "seed_youtube")
        item.update(sourceRole="opinion_only", lens=meta.get("lens", ""))
        items.append(item)
    return items


def collect_feeds(sources, parser, now, url_key):
    def one(meta):
        try:
            return parser(fetch_bytes(meta[url_key]), meta, now), None
        except Exception as exc:
            return [], f"{meta['id']}: {type(exc).__name__}"
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, sources))  # Preserve configured source order, no ranking.
    return [row for rows, _ in results for row in rows], [error for _, error in results if error]


def fresh_candidates(items, ledger):
    seen = {x.get("fingerprint") for x in ledger.get("seenItems", [])}
    result = []
    for item in items:
        fp = item["fingerprint"]
        if fp not in seen:
            result.append(item)
            seen.add(fp)
    return result


def enrich_rss(item):
    # This is a direct body excerpt, never a model summary. Failures preserve the RSS summary verbatim.
    item["contentExcerpt"] = ""
    try:
        import trafilatura
        body = trafilatura.extract(fetch_bytes(item["url"]), url=item["url"], fast=True,
            favor_precision=True, include_comments=False, include_tables=False, output_format="txt")
        if body:
            item["contentExcerpt"] = body.strip()[:1500]
    except Exception:
        pass
    return item


def round_robin(items, channels):
    groups = {ch["id"]: deque() for ch in channels}
    for item in items:
        groups[item["sourceId"]].append(item)
    ordered = []
    while any(groups.values()):
        for rows in groups.values():
            if rows:
                ordered.append(rows.popleft())
    return ordered


def youtube_api_durations(items, api_key):
    """Read finite durations in one public videos.list batch; never enable services or change key restrictions."""
    if not api_key or not items:
        return {}, {"status": "not_requested"}
    ids = list(dict.fromkeys(parse_qs(urlsplit(x["url"]).query)["v"][0] for x in items))
    found = {}
    for start in range(0, len(ids), 50):
        query = urlencode({"part": "contentDetails", "id": ",".join(ids[start:start+50]), "key": api_key})
        req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?" + query,
                                     headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=9) as response:
                payload = json.loads(response.read(1_000_000))
            for row in payload.get("items", []):
                try:
                    found[row["id"]] = iso_duration(row["contentDetails"]["duration"])
                except (ValueError, KeyError):
                    pass
        except urllib.error.HTTPError as exc:
            reason = ""
            try:
                error = json.loads(exc.read(20_000)).get("error", {})
                reason = next((x["reason"] for x in error.get("details", []) if "reason" in x), "")
                reason = reason or next((x["reason"] for x in error.get("errors", []) if "reason" in x), "")
            except (ValueError, TypeError, KeyError):
                pass
            return found, {"status": "failed", "httpStatus": exc.code, "reason": reason}
        except Exception as exc:
            return found, {"status": "failed", "errorType": type(exc).__name__}
    return found, {"status": "ok", "videosWithDuration": len(found)}


def inspect_youtube(items, extractor, api_key=""):
    missing = [x for x in items if not extractor.entries.get(x["fingerprint"], {}).get("durationSeconds")]
    durations, diagnostic = youtube_api_durations(missing, api_key)
    extractor.metadata_api_status = diagnostic
    prepared = []
    for original in items:
        item = dict(original)
        video_id = parse_qs(urlsplit(item["url"]).query).get("v", [""])[0]
        if video_id in durations:
            item.update(durationSeconds=durations[video_id], durationSource="youtube_data_api")
        prepared.append(item)
    with ThreadPoolExecutor(max_workers=3) as pool:
        inspected = list(pool.map(extractor.inspect_duration, prepared))
    kept, excluded = [], []
    for item in inspected:
        if item.get("durationSeconds"):
            cached = extractor.entries.setdefault(item["fingerprint"], {})
            cached.update(durationSeconds=item["durationSeconds"], cachedAt=extractor.current_time().isoformat())
        if item.get("durationSeconds", MIN_VIDEO_SECONDS + 1) <= MIN_VIDEO_SECONDS:
            excluded.append({k: item[k] for k in ("fingerprint", "sourceId", "title", "url", "durationSeconds")} | {"reason": f"duration_le_{MIN_VIDEO_SECONDS}"})
        else:
            kept.append(item)
    return kept, excluded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot", choices=["daily", "auto", "evening"], default="daily", help="auto/evening are legacy aliases for daily")
    parser.add_argument("--skip-youtube", action="store_true")
    parser.add_argument("--max-yt-gemini", type=int, default=6, help="Beijing daily new-video limit, persisted across reruns; default 6, 0 is discovery only")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--refresh-ledger-only", action="store_true", help="Reconcile packet with latest publication ledger without network/API calls")
    parser.add_argument("--time-budget-seconds", type=int, default=1440)
    args = parser.parse_args()
    if args.max_yt_gemini is not None and args.max_yt_gemini < 0:
        parser.error("--max-yt-gemini must be nonnegative")
    if not 120 <= args.time_budget_seconds <= 1440:
        parser.error("time budget must be 120..1440 seconds")
    tick, now = time.monotonic(), datetime.now(SHANGHAI)
    cfg = load_json(SOURCES_PATH, {})
    if not cfg.get("cast") or not cfg.get("upstreamRssFeeds"):
        raise SystemExit("Invalid sources.json")
    for ch in cfg.get("seedYoutubeChannels", []):
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", ch.get("channelId", "")) or ch.get("feedUrl") != f"https://www.youtube.com/feeds/videos.xml?channel_id={ch['channelId']}":
            raise SystemExit(f"Invalid official channel feed: {ch['id']}")
    ledger = prune_ledger(load_json(LEDGER_PATH, {}), now)
    if args.validate_only:
        print(f"VALIDATE_OK slot=daily feeds={len(cfg['upstreamRssFeeds'])} channels={len(cfg['seedYoutubeChannels'])}")
        return 0
    if args.refresh_ledger_only:
        packet = load_json(PACKET_PATH, {})
        packet["candidates"] = fresh_candidates(packet["candidates"], ledger)
        packet["recentlyCoveredTopicsDoNotRepeat"] = ledger["coveredTopics"]
        packet["stats"]["freshCandidateCount"] = len(packet["candidates"])
        save_json(PACKET_PATH, packet)
        save_json(LEDGER_PATH, ledger)
        return 0
    rss, rss_errors = collect_feeds(cfg["upstreamRssFeeds"], parse_rss_xml, now, "url")
    yt, yt_errors = ([], []) if args.skip_youtube else collect_feeds(cfg.get("seedYoutubeChannels", []), parse_youtube_atom, now, "feedUrl")
    extractor = YoutubeExtractor(CACHE_PATH, datetime.now(SHANGHAI), os.getenv("GEMINI_API_KEY", ""), fetch_page,
                                max_videos=args.max_yt_gemini, deadline=tick + args.time_budget_seconds)
    yt_fresh = fresh_candidates(round_robin(yt, cfg.get("seedYoutubeChannels", [])), ledger)
    yt_eligible, excluded_shorts = inspect_youtube(yt_fresh, extractor, os.getenv("YOUTUBE_API_KEY") or os.getenv("GEMINI_API_KEY", ""))
    candidates = fresh_candidates(rss + yt_eligible, ledger)
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(enrich_rss, (x for x in candidates if x["sourceType"] == "upstream_rss")))
    for item in candidates:
        if item["sourceType"] == "seed_youtube":
            item.update(extractor.extract(item))
    extractor.persist()
    extraction_counts = {status: sum(x.get("extractStatus") == status for x in candidates) for status in ("ok", "partial", "failed", "skipped")}
    packet = {"schemaVersion": 2, "episodeId": f"{now:%Y-%m-%d}-daily", "date": f"{now:%Y-%m-%d}",
        "slot": "daily", "slotLabel": "每日一更（16:00采集，目标17:00发布）", "generatedAt": now.isoformat(timespec="seconds"),
        "collectionWindow": {"start": (now - timedelta(hours=24)).isoformat(), "end": now.isoformat()},
        "targetDurationMinutes": 30, "targetCharRange": cfg["podcast"].get("targetCharRange", [8500, 9800]),
        "recentlyCoveredTopicsDoNotRepeat": ledger["coveredTopics"],
        "sourcePolicy": {"youtube": "仅作者观点与逻辑；论据未独立核实，硬事实以新闻正文和必要原始来源为准",
                         "rss": "contentExcerpt为正文直摘；为空则仅有summary，写稿时按证据不足处理"},
        "stats": {"rawRssCount": len(rss), "rawYoutubeCount": len(yt), "freshCandidateCount": len(candidates),
                  "rssErrors": rss_errors, "youtubeErrors": yt_errors, "youtubeExtraction": extractor.stats, "youtubeDailyBudget": extractor.usage_summary(),
                  "excludedShortVideoCount": len(excluded_shorts), "youtubeMetadataApi": extractor.metadata_api_status,
                  "youtubeStatuses": extraction_counts,
                  "collectionIncomplete": bool(extractor.stop_reason) or any(extraction_counts[x] for x in ("partial", "failed", "skipped")),
                  "incompleteReason": extractor.stop_reason},
        "shortVideoFilter": {"maxDurationSeconds": MIN_VIDEO_SECONDS},
        "excludedYoutubeVideos": excluded_shorts,
        "candidates": candidates}
    save_json(PACKET_PATH, packet)
    save_json(LEDGER_PATH, ledger)
    print(json.dumps({"status": "PACKET_OK", "episode": packet["episodeId"], "stats": packet["stats"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

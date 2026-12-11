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

from roundtable_youtube import YoutubeExtractor, save_json, stamp, MIN_VIDEO_SECONDS, iso_duration, canonical_url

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
    found, states, metadata = {}, {video_id: "unavailable" for video_id in ids}, {}
    for start in range(0, len(ids), 50):
        query = urlencode({"part": "snippet,contentDetails,liveStreamingDetails", "id": ",".join(ids[start:start+50]), "key": api_key})
        req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?" + query,
                                     headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=9) as response:
                payload = json.loads(response.read(1_000_000))
            for row in payload.get("items", []):
                video_id = row.get("id", "")
                broadcast = row.get("snippet", {}).get("liveBroadcastContent", "none")
                details = row.get("liveStreamingDetails")
                metadata[video_id] = {"liveBroadcastContent": broadcast,
                                      "liveStreamingDetails": details if isinstance(details, dict) else {}}
                ended = isinstance(details, dict) and bool(details.get("actualEndTime"))
                if broadcast in ("live", "upcoming"):
                    states[video_id] = broadcast
                    continue
                states[video_id] = ("ready" if ended else
                                    "end_time_pending" if isinstance(details, dict) else "not_live_replay")
                try:
                    found[video_id] = iso_duration(row["contentDetails"]["duration"])
                except (ValueError, KeyError, TypeError):
                    if ended:
                        states[video_id] = "processing"
        except urllib.error.HTTPError as exc:
            reason = ""
            try:
                error = json.loads(exc.read(20_000)).get("error", {})
                reason = next((x["reason"] for x in error.get("details", []) if "reason" in x), "")
                reason = reason or next((x["reason"] for x in error.get("errors", []) if "reason" in x), "")
            except (ValueError, TypeError, KeyError):
                pass
            return found, {"status": "failed", "httpStatus": exc.code, "reason": reason, "videoStates": states, "videoMetadata": metadata}
        except Exception as exc:
            return found, {"status": "failed", "errorType": type(exc).__name__, "videoStates": states, "videoMetadata": metadata}
    return found, {"status": "ok", "videosWithDuration": len(found), "videoStates": states, "videoMetadata": metadata}


def inspect_youtube(items, extractor, api_key="", *, sleeper=time.sleep, retry_delays=(30, 60)):
    # 每轮查询所有候选，不能用旧时长缓存绕过当前直播状态检查。
    pending = [dict(x, url=canonical_url(x["url"])) for x in items]
    durations, states, metadata, attempts = {}, {}, {}, []
    for attempt in range(len(retry_delays) + 1):
        if not pending or not api_key:
            break
        if attempt:
            sleeper(retry_delays[attempt-1])
        found, diagnostic = youtube_api_durations(pending, api_key)
        durations.update(found)
        states.update(diagnostic.get("videoStates", {}))
        metadata.update(diagnostic.get("videoMetadata", {}))
        attempts.append({"attempt": attempt + 1, **diagnostic})
        if diagnostic.get("httpStatus") in (400, 401, 403):
            break
        pending = [x for x in pending if (video_id := parse_qs(urlsplit(x["url"]).query)["v"][0]) not in durations
                   and states.get(video_id) not in ("live", "upcoming", "not_live_replay", "end_time_pending")]
    extractor.metadata_api_status = {
        "status": attempts[-1]["status"] if attempts else "not_requested",
        "attempts": attempts, "videosWithDuration": len(durations),
        "videoStates": states, "videoMetadata": metadata,
    }
    kept, excluded = [], []
    for original in items:
        item = dict(original, url=canonical_url(original["url"]))
        video_id = parse_qs(urlsplit(item["url"]).query)["v"][0]
        item.pop("durationSeconds", None)
        item.pop("liveStreamingDetails", None)
        item.pop("liveBroadcastContent", None)
        item.update(metadata.get(video_id, {}))
        item["metadataState"] = states.get(video_id, "unavailable")
        if video_id in durations and item["metadataState"] not in ("live", "upcoming"):
            item.update(durationSeconds=durations[video_id], durationSource="youtube_data_api")
        if item["metadataState"] == "not_live_replay":
            excluded.append({k: item[k] for k in ("fingerprint", "sourceId", "title", "url")} | {"reason": "not_completed_live_replay"})
        elif item.get("durationSeconds", MIN_VIDEO_SECONDS + 1) <= MIN_VIDEO_SECONDS:
            excluded.append({k: item[k] for k in ("fingerprint", "sourceId", "title", "url", "durationSeconds")} | {"reason": f"duration_le_{MIN_VIDEO_SECONDS}"})
        else:
            kept.append(item)
    # 元数据失败只进入本次素材包；不写当天失败缓存，也不占模型额度。
    return kept, excluded


def incomplete_reasons(candidates, stop_reason=""):
    reasons = [stop_reason] if stop_reason else []
    reasons.extend(f"{x.get('sourceName') or x.get('sourceId', 'YouTube')}: {x.get('extractError') or '提炼未完成'}"
                   for x in candidates if x.get('sourceType') == 'seed_youtube' and x.get('extractStatus') != 'ok')
    return "; ".join(dict.fromkeys(reasons))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot", choices=["daily", "auto", "evening"], default="daily", help="auto/evening are legacy aliases for daily")
    parser.add_argument("--skip-youtube", action="store_true")
    parser.add_argument("--max-yt-gemini", type=int, default=6, help="Beijing daily new-video limit, persisted across reruns; default 6, 0 is discovery only")
    parser.add_argument("--retry-failed", "--retry-failed-youtube", dest="retry_failed", action="store_true", help="Explicitly retry videos that failed today")
    parser.add_argument("--retry-video-ids", default="", help="Optional comma-separated YouTube IDs to restrict manual retries")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--refresh-ledger-only", action="store_true", help="Reconcile packet with latest publication ledger without network/API calls")
    args = parser.parse_args()
    if not 0 <= args.max_yt_gemini <= 8:
        parser.error("--max-yt-gemini must be 0..8 (default 6)")
    retry_ids = {x.strip() for x in args.retry_video_ids.split(",") if x.strip()}
    if any(not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) for video_id in retry_ids):
        parser.error("retry video IDs must be 11-character YouTube IDs")
    if retry_ids and not args.retry_failed:
        parser.error("--retry-video-ids requires --retry-failed")
    now = datetime.now(SHANGHAI)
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
                                max_videos=args.max_yt_gemini,
                                retry_failed=args.retry_failed, retry_video_ids=retry_ids)
    yt_fresh = fresh_candidates(round_robin(yt, cfg.get("seedYoutubeChannels", [])), ledger)
    yt_eligible, excluded_shorts = inspect_youtube(yt_fresh, extractor, os.getenv("YOUTUBE_API_KEY", ""))
    candidates = fresh_candidates(rss + yt_eligible, ledger)
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(enrich_rss, (x for x in candidates if x["sourceType"] == "upstream_rss")))
    for item in candidates:
        if item["sourceType"] == "seed_youtube":
            item.update(extractor.extract(item))
    extractor.persist()
    extraction_counts = {status: sum(x.get("extractStatus") == status for x in candidates) for status in ("ok", "failed", "skipped")}
    packet = {"schemaVersion": 2, "episodeId": f"{now:%Y-%m-%d}-daily", "date": f"{now:%Y-%m-%d}",
        "slot": "daily", "slotLabel": "工作日一更（16:00采集，目标17:00发布）", "generatedAt": now.isoformat(timespec="seconds"),
        "collectionWindow": {"start": (now - timedelta(hours=24)).isoformat(), "end": now.isoformat()},
        "targetDurationMinutes": 30, "targetCharRange": cfg["podcast"].get("targetCharRange", [8500, 9800]),
        "recentlyCoveredTopicsDoNotRepeat": ledger["coveredTopics"],
        "sourcePolicy": {"youtube": "仅作者观点与逻辑；论据未独立核实，硬事实以新闻正文和必要原始来源为准",
                         "rss": "contentExcerpt为正文直摘；为空则仅有summary，写稿时按证据不足处理"},
        "stats": {"rawRssCount": len(rss), "rawYoutubeCount": len(yt), "freshCandidateCount": len(candidates),
                  "rssErrors": rss_errors, "youtubeErrors": yt_errors, "youtubeExtraction": extractor.stats, "youtubeDailyBudget": extractor.usage_summary(),
                  "excludedShortVideoCount": sum(x["reason"].startswith("duration_le_") for x in excluded_shorts),
                  "excludedNonLiveVideoCount": sum(x["reason"] == "not_completed_live_replay" for x in excluded_shorts), "youtubeMetadataApi": extractor.metadata_api_status,
                  "youtubeStatuses": extraction_counts,
                  "collectionIncomplete": bool(incomplete_reasons(candidates, extractor.stop_reason)),
                  "incompleteReason": incomplete_reasons(candidates, extractor.stop_reason)},
        "retryPolicy": {"manualFailedRetry": args.retry_failed, "targetVideoIds": sorted(retry_ids),
                        "metadataMaxAttempts": 3, "metadataRetryDelaysSeconds": [30, 60],
                        "targetsNotFoundInWindow": sorted(retry_ids - {parse_qs(urlsplit(x["url"]).query).get("v", [""])[0] for x in yt})},
        "shortVideoFilter": {"maxDurationSeconds": MIN_VIDEO_SECONDS},
        "youtubeSelectionPolicy": "completed_live_replays_only",
        "excludedYoutubeVideos": excluded_shorts,
        "candidates": candidates}
    save_json(PACKET_PATH, packet)
    save_json(LEDGER_PATH, ledger)
    print(json.dumps({"status": "PACKET_OK", "episode": packet["episodeId"], "stats": packet["stats"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


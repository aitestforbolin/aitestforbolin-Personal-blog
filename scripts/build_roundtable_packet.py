#!/usr/bin/env python3
# 用途：工作日采集过去 24 小时中文 YouTube 已完结直播，输出全时间轴素材包，输出精简素材包。
from __future__ import annotations

# 1. 依赖与路径配置：引入标准库与提炼模块，锁定上海时区和四份数据文件路径。
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urlsplit
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from roundtable_youtube import (
    MIN_VIDEO_SECONDS,
    YoutubeExtractor,
    canonical_url,
    iso_duration,
    save_json,
    stamp,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
DATA = Path(__file__).resolve().parents[1] / "data" / "roundtable"
SOURCES_PATH, LEDGER_PATH, PACKET_PATH, CACHE_PATH = [
    DATA / name for name in ("sources.json", "seen_ledger.json", "latest_input_packet.json", "youtube_cache.json")
]
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; BolinRoundtable/2.0)"}


# 2. 基础工具与 永久视频台账与三天话题窗口：读 JSON、算去重指纹、校验 24 小时时间窗、清理过期台账与安全抓网页。
def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def strip_tags(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def item_fingerprint(url: str, title: str) -> str:
    norm = re.sub(r"[^\w\u4e00-\u9fff ]+", "", strip_tags(title).lower())
    return hashlib.sha1(((url or "").strip() or norm).encode()).hexdigest()[:16]


def parse_time(value: str):
    parsed = stamp(value)
    if parsed:
        return parsed
    try:
        parsed = parsedate_to_datetime(value)
        return parsed if parsed.tzinfo else None
    except (ValueError, TypeError, IndexError):
        return None


def prune_ledger(ledger: dict, now: datetime) -> dict:
    seen, seen_fps = [], set()
    for row in ledger.get("seenItems", []):
        fp = row.get("fingerprint")
        if fp and fp not in seen_fps:
            seen.append(row)
            seen_fps.add(fp)
    return {
        "schemaVersion": 1,
        "updatedAt": now.isoformat(timespec="seconds"),
        "videoRetentionDays": "permanent",
        "seenItems": seen,
    }


def fetch_bytes(url: str, timeout: int = 9, limit: int = 5_000_000) -> bytes:
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("Invalid HTTP URL")
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout) as resp:
        body = resp.read(limit + 1)
    if len(body) > limit:
        raise ValueError("Response too large")
    return body


def dedupe(items: list[dict], ledger: dict) -> list[dict]:
    seen = {x.get("fingerprint") for x in ledger.get("seenItems", [])}
    seen_ids = {x.get("videoId") for x in ledger.get("seenItems", []) if x.get("videoId")}
    out = []
    for item in items:
        if item["fingerprint"] not in seen and item.get("videoId") not in seen_ids:
            out.append(item)
            seen.add(item["fingerprint"])
            if item.get("videoId"):
                seen_ids.add(item["videoId"])
    return out


# 3. 并发读取 YouTube 频道订阅列表，仅用于发现视频。
def parse_youtube(xml_bytes: bytes, meta: dict, now: datetime) -> list[dict]:
    items, start = [], now - timedelta(hours=24)
    for entry in ET.fromstring(xml_bytes).findall(f"{ATOM}entry"):
        vid = entry.findtext(f"{YT}videoId") or ""
        title = (entry.findtext(f"{ATOM}title") or "").strip()
        pub = parse_time(entry.findtext(f"{ATOM}published") or "")
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) and title and pub and start <= pub <= now:
            url = f"https://www.youtube.com/watch?v={vid}"
            items.append({
                "videoId": vid,
                "fingerprint": item_fingerprint(url, title),
                "sourceId": meta["id"],
                "sourceName": meta["name"],
                "sourceType": "seed_youtube",
                "lens": meta.get("lens", ""),
                "title": title,
                "url": url,
                "publishedAt": pub.isoformat(),
                "summary": "",
            })
    return items


def fetch_youtube_playlist_items(meta: dict, now: datetime, api_key: str) -> list[dict]:
    """Fallback to official YouTube Data API uploads playlist (UC->UU, 1 quota unit) when RSS is throttled."""
    channel_id = (meta.get("channelId") or "").strip()
    if not (api_key and channel_id.startswith("UC")):
        raise ValueError("missing api_key or UC channelId")
    playlist_id = "UU" + channel_id[2:]
    query = urlencode({
        "part": "snippet",
        "playlistId": playlist_id,
        "maxResults": 10,
        "key": api_key,
    })
    payload = json.loads(fetch_bytes("https://www.googleapis.com/youtube/v3/playlistItems?" + query))
    items, start = [], now - timedelta(hours=24)
    for row in payload.get("items", []):
        snippet = row.get("snippet") or {}
        vid = (snippet.get("resourceId") or {}).get("videoId") or ""
        title = (snippet.get("title") or "").strip()
        pub = parse_time(snippet.get("publishedAt") or "")
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) and title and pub and start <= pub <= now:
            url = f"https://www.youtube.com/watch?v={vid}"
            items.append({
                "videoId": vid,
                "fingerprint": item_fingerprint(url, title),
                "sourceId": meta["id"],
                "sourceName": meta["name"],
                "sourceType": "seed_youtube",
                "lens": meta.get("lens", ""),
                "title": title,
                "url": url,
                "publishedAt": pub.isoformat(),
                "summary": "",
            })
    return items


def collect_feeds(sources: list[dict], parser, now: datetime, url_key: str, api_key: str = ""):
    def one(meta):
        try:
            return parser(fetch_bytes(meta[url_key]), meta, now), None
        except Exception as exc:
            if api_key and meta.get("channelId"):
                try:
                    return fetch_youtube_playlist_items(meta, now, api_key), None
                except Exception as api_exc:
                    return [], f"{meta['id']}: {type(exc).__name__} (API fallback: {type(api_exc).__name__})"
            return [], f"{meta['id']}: {type(exc).__name__}"

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, sources))
    return [row for rows, _ in results for row in rows], [err for _, err in results if err]


# 4. YouTube 已完结直播过滤：单次批量查询官方 API，只留已结束的直播长视频，直播中或无元数据则延后不拉黑。
def filter_youtube(items: list[dict], api_key: str) -> list[dict]:
    if not items:
        return []
    ids = [parse_qs(urlsplit(canonical_url(x["url"])).query)["v"][0] for x in items]
    durations, states, meta_map = {}, {vid: "unavailable" for vid in ids}, {}

    if api_key:
        for i in range(0, len(ids), 50):
            query = urlencode({
                "part": "snippet,contentDetails,liveStreamingDetails",
                "id": ",".join(ids[i : i + 50]),
                "key": api_key,
            })
            try:
                payload = json.loads(fetch_bytes("https://www.googleapis.com/youtube/v3/videos?" + query))
                for row in payload.get("items", []):
                    vid = row.get("id", "")
                    broadcast = row.get("snippet", {}).get("liveBroadcastContent", "none")
                    details = row.get("liveStreamingDetails")
                    meta_map[vid] = {
                        "liveBroadcastContent": broadcast,
                        "liveStreamingDetails": details if isinstance(details, dict) else {},
                    }
                    if broadcast in ("live", "upcoming"):
                        states[vid] = broadcast
                    elif not isinstance(details, dict):
                        states[vid] = "not_live_replay"
                    elif not details.get("actualEndTime"):
                        states[vid] = "end_time_pending"
                    else:
                        try:
                            durations[vid] = iso_duration(row["contentDetails"]["duration"])
                            states[vid] = "ready"
                        except (ValueError, KeyError, TypeError):
                            states[vid] = "processing"
            except Exception:
                break

    kept = []
    for raw in items:
        item = dict(raw, url=canonical_url(raw["url"]))
        vid = parse_qs(urlsplit(item["url"]).query)["v"][0]
        state = states.get(vid, "unavailable")
        if state == "not_live_replay":
            continue
        if vid in durations and durations[vid] <= MIN_VIDEO_SECONDS:
            continue
        item.update(meta_map.get(vid, {}), metadataState=state)
        if vid in durations and state not in ("live", "upcoming"):
            item["durationSeconds"] = durations[vid]
        kept.append(item)
    return kept


# 5. 提炼、动态计算参考篇幅并保存逐视频审计；无新视频跳过生成。
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-yt-gemini", type=int, default=6)
    args = parser.parse_args()

    now = datetime.now(SHANGHAI)
    cfg = load_json(SOURCES_PATH, {})
    ledger = prune_ledger(load_json(LEDGER_PATH, {}), now)

    yt_api_key = os.getenv("YOUTUBE_API_KEY", "")
    yt, yt_errors = collect_feeds(cfg.get("seedYoutubeChannels", []), parse_youtube, now, "feedUrl", api_key=yt_api_key)

    yt_eligible = filter_youtube(dedupe(yt, ledger), yt_api_key)
    extractor = YoutubeExtractor(
        CACHE_PATH,
        datetime.now(SHANGHAI),
        os.getenv("GEMINI_API_KEY", ""),
        max_videos=args.max_yt_gemini,
        retry_failed=True,  # 关闭失败拦截：失败视频直接允许重跑，仅已成功视频复用缓存
    )
    for item in yt_eligible:
        item.update(extractor.extract(item))
    extractor.persist()

    VIDEO_DROP_FIELDS = (
        "summary",
        "service_tier",
        "mode_used",
        "total_token_count",
        "liveBroadcastContent",
        "liveStreamingDetails",
    )
    videos = [
        {k: val for k, val in v.items() if k not in VIDEO_DROP_FIELDS}
        for v in yt_eligible
        if v.get("extractStatus") == "ok"
    ]
    total_seconds = sum(v.get("durationSeconds", 0) for v in videos)
    target_chars = min(9200, max(2800, round(total_seconds / 3600 * 2400))) if videos else 0
    target_range = [max(2800, round(target_chars * 0.95)), min(9200, round(target_chars * 1.1))] if videos else [0, 0]
    yt_statuses = {s: sum(x.get("extractStatus") == s for x in yt_eligible) for s in ("ok", "failed", "skipped")}
    reasons = ([extractor.stop_reason] if extractor.stop_reason else []) + [
        f"{x['sourceName']}: {x.get('extractError') or '提炼未完成'}"
        for x in yt_eligible
        if x.get("extractStatus") != "ok"
    ]
    # 订阅源失败或素材为空同样代表采集不完整，不能因没有视频而误报完整。
    reasons.extend(f"YouTube 抓取失败：{error}" for error in yt_errors)
    incomplete_reason = "; ".join(dict.fromkeys(reasons))

    packet = {
        "schemaVersion": 3,
        "sourceMode": "youtube_only",
        "episodeId": f"{now:%Y-%m-%d}-daily",
        "date": f"{now:%Y-%m-%d}",
        "slot": "daily",
        "generatedAt": now.isoformat(timespec="seconds"),
        "totalVideoSeconds": total_seconds,
        "skipGeneration": not videos,
        "targetDurationMinutes": round(target_chars / 285, 1),
        "hardMaxChars": 15000,
        "softMaxChars": 9200,
        "targetCharRange": target_range,
        "stats": {
            "freshCandidateCount": len(yt_eligible),
            "youtubeErrors": yt_errors,
            "youtubeExtraction": extractor.public_stats(),
            "youtubeDailyBudget": extractor.usage_summary(),
            "youtubeStatuses": yt_statuses,
            "collectionIncomplete": bool(incomplete_reason),
            "incompleteReason": incomplete_reason,
        },
        "videos": videos,
    }
    save_json(PACKET_PATH, packet)
    save_json(LEDGER_PATH, ledger)
    print(json.dumps({"status": "PACKET_OK", "episode": packet["episodeId"], "stats": packet["stats"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


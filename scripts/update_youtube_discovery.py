#!/usr/bin/env python3
"""Build a human-curated YouTube discovery pool from top Hacker News submissions."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "data" / "youtube-discovery.json"

HN_API_BASE = "https://hn.algolia.com/api/v1"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_MODEL = "gemini-helium"

ALL_TIME_MIN_POINTS = 120
RECENT_MIN_POINTS = 50
RECENT_WINDOW_DAYS = 365
MAX_PER_CHANNEL = 2
MAX_POOL_SIZE = 450
TRANSLATE_BATCH_SIZE = 30
GEMINI_INPUT_USD_PER_M = 1.5
GEMINI_OUTPUT_USD_PER_M = 7.5

DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_iso8601_duration(raw: str | None) -> int | None:
    m = DURATION_RE.match((raw or "").strip())
    if not m:
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def extract_youtube_video_id(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except Exception:
        return None
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]

    vid: str | None = None
    if host == "youtu.be":
        seg = parsed.path.strip("/").split("/")[0]
        vid = seg
    elif host in ("youtube.com", "youtube-nocookie.com"):
        path = parsed.path.rstrip("/")
        if path == "/watch":
            vid = (urllib.parse.parse_qs(parsed.query).get("v") or [None])[0]
        elif path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = path.strip("/").split("/")
            vid = parts[1] if len(parts) > 1 else None

    if vid and VIDEO_ID_RE.match(vid):
        return vid
    return None


def http_get_json(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "BolinDiscover/4.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_hn_candidates(now_ts: int | None = None) -> list[dict]:
    """Collect deduplicated YouTube video candidates from Hacker News via Algolia API."""
    now = int(now_ts if now_ts is not None else time.time())
    cutoff = now - RECENT_WINDOW_DAYS * 86400

    queries = [
        ("search", "youtube.com/watch", f"points>{ALL_TIME_MIN_POINTS}", 4),
        ("search", "youtu.be", f"points>{ALL_TIME_MIN_POINTS}", 2),
        ("search_by_date", "youtube.com/watch", f"points>{RECENT_MIN_POINTS},created_at_i>{cutoff}", 3),
        ("search_by_date", "youtu.be", f"points>{RECENT_MIN_POINTS},created_at_i>{cutoff}", 1),
    ]

    by_id: dict[str, dict] = {}
    for endpoint, query, num_filter, max_pages in queries:
        for page in range(max_pages):
            params = {
                "query": query,
                "restrictSearchableAttributes": "url",
                "numericFilters": num_filter,
                "hitsPerPage": "100",
                "page": str(page),
            }
            url = f"{HN_API_BASE}/{endpoint}?{urllib.parse.urlencode(params)}"
            try:
                data = http_get_json(url, timeout=20)
            except Exception as exc:
                print(f"WARN: HN query {endpoint}/{query} p{page} failed: {exc}", file=sys.stderr)
                break

            hits = data.get("hits") or []
            if not hits:
                break

            for hit in hits:
                vid = extract_youtube_video_id(hit.get("url"))
                if not vid:
                    continue
                points = int(hit.get("points") or 0)
                hn_title = (hit.get("title") or "").strip()
                prev = by_id.get(vid)
                if prev is None or points > prev["hnPoints"]:
                    by_id[vid] = {"id": vid, "hnPoints": points, "hnTitle": hn_title}

            if page + 1 >= int(data.get("nbPages") or 0):
                break

    candidates = list(by_id.values())
    candidates.sort(key=lambda item: item["hnPoints"], reverse=True)
    return candidates


def fetch_videos_meta(api_key: str, video_ids: list[str]) -> dict[str, dict]:
    meta: dict[str, dict] = {}
    unique = list(dict.fromkeys(video_ids))
    for i in range(0, len(unique), 50):
        params = {
            "part": "snippet,contentDetails,status",
            "id": ",".join(unique[i : i + 50]),
            "key": api_key,
        }
        url = f"{YT_API_BASE}/videos?{urllib.parse.urlencode(params)}"
        data = http_get_json(url, timeout=20)
        for item in data.get("items") or []:
            if item.get("id"):
                meta[item["id"]] = item
    return meta


def collect_videos(
    candidates: list[dict],
    meta: dict[str, dict],
    max_per_channel: int = MAX_PER_CHANNEL,
    max_pool: int = MAX_POOL_SIZE,
) -> list[dict]:
    """Filter public non-live videos and enforce per-channel diversity cap (no duration limit)."""
    channel_counts: dict[str, int] = {}
    videos: list[dict] = []

    for cand in candidates:
        if len(videos) >= max_pool:
            break
        vid = cand["id"]
        item = meta.get(vid)
        if not item or (item.get("status") or {}).get("privacyStatus") != "public":
            continue
        snippet = item.get("snippet") or {}
        if snippet.get("liveBroadcastContent") not in (None, "", "none"):
            continue

        channel_name = (snippet.get("channelTitle") or "").strip() or "Unknown"
        channel_key = (snippet.get("channelId") or channel_name).strip()
        if channel_counts.get(channel_key, 0) >= max_per_channel:
            continue

        dur = parse_iso8601_duration((item.get("contentDetails") or {}).get("duration")) or 0
        thumbs = snippet.get("thumbnails") or {}
        thumb = (
            (thumbs.get("high") or thumbs.get("medium") or {}).get("url")
            or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        )
        desc = re.sub(r"\s+", " ", (snippet.get("description") or "").strip())[:300]

        videos.append(
            {
                "id": vid,
                "title": (snippet.get("title") or cand.get("hnTitle") or "").strip(),
                "channel": channel_name,
                "durationSec": dur,
                "thumbnail": thumb,
                "hnPoints": int(cand.get("hnPoints") or 0),
                "_desc": desc,
            }
        )
        channel_counts[channel_key] = channel_counts.get(channel_key, 0) + 1

    return videos


def load_translation_cache(path: Path) -> dict[str, tuple[str, str]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    cache: dict[str, tuple[str, str]] = {}
    for v in payload.get("videos") or []:
        vid = v.get("id")
        tz = (v.get("titleZh") or "").strip()
        sz = (v.get("summaryZh") or "").strip()
        if vid and tz and sz:
            cache[vid] = (tz, sz)
    return cache


def translate_batch_gemini(api_key: str, batch: list[dict]) -> tuple[dict[str, tuple[str, str]], dict]:
    items_for_prompt = [
        {
            "id": v["id"],
            "title": v["title"],
            "channel": v["channel"],
            "desc": v.get("_desc") or "",
        }
        for v in batch
    ]
    prompt = (
        "你是一位品味极佳的中文视频杂志编辑。请为下面每个 YouTube 视频生成：\n"
        "1. titleZh：自然地道的中文标题（12–28字，保留重要专有名词/人名，不要标题党，不要加书名号或引号）；\n"
        "2. summaryZh：一句简洁中文看点（25–48字），直接说清视频讲什么或为什么有趣，禁止以「这个视频介绍了/本视频」开头。\n"
        "严格返回 JSON 数组，每个元素包含 id、titleZh、summaryZh 三个字符串字段，顺序与输入一致。\n\n"
        + json.dumps(items_for_prompt, ensure_ascii=False)
    )
    url = f"{GEMINI_API_BASE}/{GEMINI_MODEL}:generateContent?key={urllib.parse.quote(api_key, safe='')}"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "thinkingConfig": {"thinkingLevel": "LOW"},
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "BolinDiscover/4.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    usage = raw.get("usageMetadata") or {}
    text = ""
    for cand in raw.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            if part.get("text"):
                text += part["text"]

    parsed = json.loads(text)
    if isinstance(parsed, dict):
        parsed = parsed.get("items") or parsed.get("videos") or []
    result: dict[str, tuple[str, str]] = {}
    if isinstance(parsed, list):
        for entry in parsed:
            if not isinstance(entry, dict):
                continue
            vid = str(entry.get("id") or "").strip()
            tz = str(entry.get("titleZh") or "").strip()
            sz = str(entry.get("summaryZh") or "").strip()
            if vid and tz:
                result[vid] = (tz, sz)
    return result, usage


def enrich_chinese_metadata(
    videos: list[dict],
    cache: dict[str, tuple[str, str]],
    gemini_api_key: str,
) -> list[dict]:
    pending = [v for v in videos if v["id"] not in cache]
    translated: dict[str, tuple[str, str]] = dict(cache)
    prompt_tokens = 0
    output_tokens = 0

    if pending and gemini_api_key:
        print(f"Translating {len(pending)} new videos with {GEMINI_MODEL} LOW thinking (cached: {len(videos) - len(pending)})")
        for i in range(0, len(pending), TRANSLATE_BATCH_SIZE):
            batch = pending[i : i + TRANSLATE_BATCH_SIZE]
            try:
                res = translate_batch_gemini(gemini_api_key, batch)
                batch_res, usage = res if isinstance(res, tuple) else (res, {})
                translated.update(batch_res)
                prompt_tokens += int(usage.get("promptTokenCount") or 0)
                output_tokens += int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
            except Exception as exc:
                print(f"WARN: Gemini batch {i // TRANSLATE_BATCH_SIZE + 1} failed: {exc}", file=sys.stderr)
            if i + TRANSLATE_BATCH_SIZE < len(pending):
                time.sleep(0.3)
        if prompt_tokens or output_tokens:
            est_usd = (prompt_tokens / 1_000_000) * GEMINI_INPUT_USD_PER_M + (output_tokens / 1_000_000) * GEMINI_OUTPUT_USD_PER_M
            print(f"Gemini usage: input={prompt_tokens} tok, output+thoughts={output_tokens} tok, est=${est_usd:.4f}")
    elif pending:
        print("WARN: GEMINI_API_KEY not set; keeping English titles for new videos.", file=sys.stderr)

    cleaned: list[dict] = []
    for v in videos:
        tz, sz = translated.get(v["id"], ("", ""))
        item = {
            "id": v["id"],
            "title": v["title"],
            "titleZh": tz,
            "summaryZh": sz,
            "channel": v["channel"],
            "durationSec": v["durationSec"],
            "thumbnail": v["thumbnail"],
            "hnPoints": v["hnPoints"],
        }
        cleaned.append(item)
    return cleaned


def main() -> int:
    yt_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not yt_key:
        print("ERROR: YOUTUBE_API_KEY is required.", file=sys.stderr)
        return 1
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()

    candidates = fetch_hn_candidates()
    if not candidates:
        print("ERROR: fetched 0 HN candidates; keeping previous pool.", file=sys.stderr)
        return 1

    meta = fetch_videos_meta(yt_key, [c["id"] for c in candidates])
    videos = collect_videos(candidates, meta)
    if not videos:
        print("ERROR: 0 valid public videos after filtering; keeping previous pool.", file=sys.stderr)
        return 1

    cache = load_translation_cache(OUTPUT_PATH)
    enriched = enrich_chinese_metadata(videos, cache, gemini_key)

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Hacker News (Algolia)",
        "videos": enriched,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    zh_count = sum(1 for v in enriched if v.get("titleZh"))
    print(f"Updated {OUTPUT_PATH} ({len(enriched)} videos, {zh_count} with Chinese copy)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

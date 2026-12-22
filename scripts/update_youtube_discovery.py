#!/usr/bin/env python3
"""Fetch and maintain the evergreen + fresh YouTube discovery pool.

Primary mode uses YouTube Data API v3 (`YOUTUBE_API_KEY`) to fetch exact
durations and strictly enforce the 4–30 minute window while excluding Shorts
and livestreams. Falls back to official YouTube Atom RSS feeds when no API key
is set (useful for local dry-runs).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "youtube-discovery-sources.json"
OUTPUT_PATH = ROOT / "data" / "youtube-discovery.json"

YT_API_BASE = "https://www.googleapis.com/youtube/v3"
YT_RSS_BASE = "https://www.youtube.com/feeds/videos.xml"
USER_AGENT = "Mozilla/5.0 (compatible; BolinDiscoverBot/1.0)"
DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def parse_iso8601_duration(raw: str | None) -> int | None:
    if not raw:
        return None
    m = DURATION_RE.match(raw.strip())
    if not m:
        return None
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def channel_to_uploads_playlist(channel_id: str) -> str:
    if channel_id.startswith("UC") and len(channel_id) == 24:
        return "UU" + channel_id[2:]
    return channel_id


def http_get_json(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_playlist_video_ids_api(api_key: str, playlist_id: str, limit: int) -> list[str]:
    video_ids: list[str] = []
    page_token = ""
    while len(video_ids) < limit:
        batch = min(50, limit - len(video_ids))
        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": str(batch),
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        url = f"{YT_API_BASE}/playlistItems?{urllib.parse.urlencode(params)}"
        data = http_get_json(url)
        for item in data.get("items") or []:
            vid = (item.get("contentDetails") or {}).get("videoId")
            if vid:
                video_ids.append(vid)
        page_token = data.get("nextPageToken") or ""
        if not page_token:
            break
    return video_ids


def fetch_videos_metadata_api(api_key: str, video_ids: list[str]) -> dict[str, dict]:
    meta: dict[str, dict] = {}
    unique_ids = list(dict.fromkeys(video_ids))
    for idx in range(0, len(unique_ids), 50):
        chunk = unique_ids[idx : idx + 50]
        params = {
            "part": "snippet,contentDetails,status",
            "id": ",".join(chunk),
            "key": api_key,
        }
        url = f"{YT_API_BASE}/videos?{urllib.parse.urlencode(params)}"
        data = http_get_json(url)
        for item in data.get("items") or []:
            vid = item.get("id")
            if vid:
                meta[vid] = item
    return meta


def pick_thumbnail(snippet: dict, video_id: str) -> str:
    thumbs = snippet.get("thumbnails") or {}
    for key in ("high", "medium", "standard", "default"):
        url = (thumbs.get(key) or {}).get("url")
        if url:
            return url
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def fetch_via_api(config: dict, api_key: str, existing_by_id: dict[str, dict]) -> tuple[list[dict], list[str]]:
    min_dur = int(config.get("minDurationSec", 240))
    max_dur = int(config.get("maxDurationSec", 1800))
    max_per_ch = int(config.get("maxPerChannel", 18))
    max_per_win = int(config.get("maxPerWindowChannel", 24))

    warnings: list[str] = []
    source_entries: list[tuple[dict, list[str]]] = []
    all_ids: list[str] = []

    for ch in config.get("channels") or []:
        cid = ch["channelId"]
        is_window = bool(ch.get("isWindow"))
        target_cap = max_per_win if is_window else max_per_ch
        # Fetch 2.5x cap so filtering out Shorts / >30m videos still leaves a healthy pool.
        fetch_limit = min(50, target_cap * 3)
        playlist_id = channel_to_uploads_playlist(cid)
        try:
            ids = fetch_playlist_video_ids_api(api_key, playlist_id, fetch_limit)
            source_entries.append((ch, ids))
            all_ids.extend(ids)
        except Exception as e:
            warnings.append(f"{ch['name']} ({cid}): {e}")

    for pl in config.get("customPlaylists") or []:
        pid = (pl.get("playlistId") or "").strip()
        if not pid:
            continue
        try:
            ids = fetch_playlist_video_ids_api(api_key, pid, 30)
            source_entries.append(
                (
                    {
                        "name": pl.get("name") or "Custom Playlist",
                        "channelId": pid,
                        "category": pl.get("category") or "window",
                        "isWindow": bool(pl.get("isWindow", True)),
                    },
                    ids,
                )
            )
            all_ids.extend(ids)
        except Exception as e:
            warnings.append(f"Playlist {pid}: {e}")

    # Also re-verify existing items so evergreen entries stay in pool without going stale.
    all_ids.extend(existing_by_id.keys())
    metadata = fetch_videos_metadata_api(api_key, all_ids) if all_ids else {}

    videos_by_id: dict[str, dict] = {}
    channel_counts: dict[str, int] = {}

    for src, ids in source_entries:
        is_window = bool(src.get("isWindow"))
        cap = max_per_win if is_window else max_per_ch
        src_key = src["channelId"]
        for vid in ids:
            if channel_counts.get(src_key, 0) >= cap:
                break
            if vid in videos_by_id:
                continue
            item = metadata.get(vid)
            if not item:
                continue
            status = item.get("status") or {}
            if status.get("privacyStatus") != "public":
                continue
            snippet = item.get("snippet") or {}
            if snippet.get("liveBroadcastContent") not in (None, "", "none"):
                continue
            duration_sec = parse_iso8601_duration((item.get("contentDetails") or {}).get("duration"))
            if duration_sec is None or duration_sec < min_dur or duration_sec > max_dur:
                continue

            videos_by_id[vid] = {
                "id": vid,
                "title": (snippet.get("title") or "").strip(),
                "channel": src["name"],
                "channelId": snippet.get("channelId") or src["channelId"],
                "category": src["category"],
                "isWindow": is_window,
                "durationSec": duration_sec,
                "publishedAt": (snippet.get("publishedAt") or "")[:10],
                "thumbnail": pick_thumbnail(snippet, vid),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
            channel_counts[src_key] = channel_counts.get(src_key, 0) + 1

    # Preserve valid evergreen videos from prior pool up to cap per channel.
    for vid, old in existing_by_id.items():
        if vid in videos_by_id:
            continue
        item = metadata.get(vid)
        if not item:
            continue
        if (item.get("status") or {}).get("privacyStatus") != "public":
            continue
        duration_sec = parse_iso8601_duration((item.get("contentDetails") or {}).get("duration"))
        if duration_sec is None or duration_sec < min_dur or duration_sec > max_dur:
            continue
        src_key = old.get("channelId") or old.get("channel") or ""
        is_window = bool(old.get("isWindow"))
        cap = max_per_win if is_window else max_per_ch
        if channel_counts.get(src_key, 0) >= cap:
            continue
        updated = dict(old)
        updated["durationSec"] = duration_sec
        videos_by_id[vid] = updated
        channel_counts[src_key] = channel_counts.get(src_key, 0) + 1

    videos = sorted(videos_by_id.values(), key=lambda x: (x.get("publishedAt") or "", x["id"]), reverse=True)
    return videos, warnings


def fetch_via_rss(config: dict) -> tuple[list[dict], list[str]]:
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    max_per_ch = int(config.get("maxPerChannel", 18))
    max_per_win = int(config.get("maxPerWindowChannel", 24))
    videos_by_id: dict[str, dict] = {}
    warnings: list[str] = []

    for ch in config.get("channels") or []:
        cid = ch["channelId"]
        is_window = bool(ch.get("isWindow"))
        cap = max_per_win if is_window else max_per_ch
        url = f"{YT_RSS_BASE}?channel_id={urllib.parse.quote(cid)}"
        try:
            xml_text = http_get_text(url)
            root = ET.fromstring(xml_text)
        except Exception as e:
            warnings.append(f"RSS {ch['name']} ({cid}): {e}")
            continue

        count = 0
        for entry in root.findall("atom:entry", ns):
            if count >= cap:
                break
            vid_el = entry.find("yt:videoId", ns)
            title_el = entry.find("atom:title", ns)
            pub_el = entry.find("atom:published", ns)
            link_el = entry.find("atom:link", ns)
            if vid_el is None or not vid_el.text:
                continue
            href = (link_el.attrib.get("href") if link_el is not None else "") or ""
            if "/shorts/" in href:
                continue
            vid = vid_el.text.strip()
            if vid in videos_by_id:
                continue
            title = (title_el.text or "").strip() if title_el is not None else ""
            published = (pub_el.text or "")[:10] if pub_el is not None else ""
            videos_by_id[vid] = {
                "id": vid,
                "title": title,
                "channel": ch["name"],
                "channelId": cid,
                "category": ch["category"],
                "isWindow": is_window,
                "durationSec": None,
                "publishedAt": published,
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
            count += 1

    videos = sorted(videos_by_id.values(), key=lambda x: (x.get("publishedAt") or "", x["id"]), reverse=True)
    return videos, warnings


def build_payload(config: dict, videos: list[dict], mode: str, warnings: list[str]) -> dict:
    return {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": mode,
        "totalVideos": len(videos),
        "categories": config.get("categories") or [],
        "warnings": warnings,
        "videos": videos,
    }


def main() -> int:
    config = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    existing_by_id: dict[str, dict] = {}
    if OUTPUT_PATH.exists():
        try:
            old = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
            for v in old.get("videos") or []:
                if v.get("id"):
                    existing_by_id[v["id"]] = v
        except Exception:
            pass

    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if api_key:
        mode = "youtube-data-api-v3"
        videos, warnings = fetch_via_api(config, api_key, existing_by_id)
    else:
        mode = "youtube-atom-rss-fallback"
        videos, warnings = fetch_via_rss(config)

    if not videos:
        print("ERROR: fetched 0 videos; refusing to overwrite pool.", file=sys.stderr)
        for w in warnings:
            print(f"  WARN: {w}", file=sys.stderr)
        return 1

    payload = build_payload(config, videos, mode, warnings)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {OUTPUT_PATH} ({len(videos)} videos via {mode}, {len(warnings)} warnings)")
    for w in warnings:
        print(f"  WARN: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Fetch a flat pool of 2.5–30 min public YouTube videos from seed channels."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "youtube-discovery-sources.json"
OUTPUT_PATH = ROOT / "data" / "youtube-discovery.json"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"
DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def parse_iso8601_duration(raw: str | None) -> int | None:
    m = DURATION_RE.match((raw or "").strip())
    if not m:
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def channel_to_uploads_playlist(channel_id: str) -> str:
    return ("UU" + channel_id[2:]) if channel_id.startswith("UC") and len(channel_id) == 24 else channel_id


def api_get(endpoint: str, params: dict) -> dict:
    url = f"{YT_API_BASE}/{endpoint}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "BolinDiscover/2.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_channel_video_ids(api_key: str, channel_id: str, limit: int = 100) -> list[str]:
    playlist_id = channel_to_uploads_playlist(channel_id)
    ids: list[str] = []
    page_token = ""
    while len(ids) < limit:
        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": str(min(50, limit - len(ids))),
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        data = api_get("playlistItems", params)
        for item in data.get("items") or []:
            vid = (item.get("contentDetails") or {}).get("videoId")
            if vid:
                ids.append(vid)
        page_token = data.get("nextPageToken") or ""
        if not page_token:
            break
    return ids


def fetch_videos_meta(api_key: str, video_ids: list[str]) -> dict[str, dict]:
    meta: dict[str, dict] = {}
    unique = list(dict.fromkeys(video_ids))
    for i in range(0, len(unique), 50):
        data = api_get(
            "videos",
            {"part": "snippet,contentDetails,status", "id": ",".join(unique[i : i + 50]), "key": api_key},
        )
        for item in data.get("items") or []:
            if item.get("id"):
                meta[item["id"]] = item
    return meta


def collect_videos(config: dict, api_key: str) -> list[dict]:
    min_dur = int(config.get("minDurationSec", 150))
    max_dur = int(config.get("maxDurationSec", 1800))
    per_ch = int(config.get("perChannel", 20))

    raw_by_channel: list[tuple[dict, list[str]]] = []
    all_ids: list[str] = []
    for ch in config.get("channels") or []:
        try:
            ids = fetch_channel_video_ids(api_key, ch["channelId"], limit=100)
            raw_by_channel.append((ch, ids))
            all_ids.extend(ids)
        except Exception as exc:
            print(f"WARN: skip {ch['name']}: {exc}", file=sys.stderr)

    meta = fetch_videos_meta(api_key, all_ids) if all_ids else {}
    seen: set[str] = set()
    videos: list[dict] = []

    for ch, ids in raw_by_channel:
        kept = 0
        for vid in ids:
            if kept >= per_ch or vid in seen:
                continue
            item = meta.get(vid)
            if not item or (item.get("status") or {}).get("privacyStatus") != "public":
                continue
            snippet = item.get("snippet") or {}
            if snippet.get("liveBroadcastContent") not in (None, "", "none"):
                continue
            dur = parse_iso8601_duration((item.get("contentDetails") or {}).get("duration"))
            if dur is None or dur < min_dur or dur > max_dur:
                continue
            thumbs = snippet.get("thumbnails") or {}
            thumb = (thumbs.get("high") or thumbs.get("medium") or {}).get("url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            videos.append({
                "id": vid,
                "title": (snippet.get("title") or "").strip(),
                "channel": ch["name"],
                "durationSec": dur,
                "thumbnail": thumb,
            })
            seen.add(vid)
            kept += 1

    return videos


def main() -> int:
    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        print("ERROR: YOUTUBE_API_KEY is required.", file=sys.stderr)
        return 1

    config = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    videos = collect_videos(config, api_key)
    if not videos:
        print("ERROR: fetched 0 videos; keeping previous pool.", file=sys.stderr)
        return 1

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "videos": videos,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {OUTPUT_PATH} ({len(videos)} videos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Build a curated YouTube discovery pool from documentary, craft, food, and culture sources."""

from __future__ import annotations

from datetime import datetime, timezone
import html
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

TDF_API_BASE = "https://topdocumentaryfilms.com/wp-json/wp/v2/posts"
CRAFTSMANSHIP_API_BASE = "https://craftsmanship.net/wp-json/wp/v2/posts"
TKSST_API_BASE = "https://thekidshouldseethis.com/wp-json/wp/v2/posts"
HN_API_BASE = "https://hn.algolia.com/api/v1"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_MODEL = "gemini-helium"

# Top Documentary Films categories: Society, History, Sports, Biography,
# Performing Arts, Art & Artists, Economics, Environment, Religion, Documentary News.
# Intentionally excludes pure Science (21), Technology (2709), Conspiracy (10), 9/11 (71).
TDF_CATEGORIES = "2707,14,22,7,13,3148,2706,2575,20,3199"
TDF_PAGES = 2
TDF_MAX_VIDEOS = 40

CRAFTSMANSHIP_PAGES = 3
CRAFTSMANSHIP_MAX_VIDEOS = 25

# Small accent quotas for legacy TKSST + non-CS HN tracks (~12% of total pool).
TKSST_PAGES = 1
TKSST_MAX_VIDEOS = 25
HN_ALL_TIME_MIN_POINTS = 150
HN_RECENT_MIN_POINTS = 60
HN_RECENT_WINDOW_DAYS = 365
HN_MAX_VIDEOS = 25

MAX_PER_CHANNEL_INDIE = 2
MAX_PER_CHANNEL_TDF = 6
TRANSLATE_BATCH_SIZE = 30
GEMINI_INPUT_USD_PER_M = 1.5
GEMINI_OUTPUT_USD_PER_M = 7.5

DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YT_EMBED_RE = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/(?:watch\?v=|embed/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)

# Filter out pure programming/AI/software-talk content from HN so the pool stays broad and relaxing.
HN_TECH_EXCLUDE_RE = re.compile(
    r"\b("
    r"linux|ubuntu|kernel|rust|python|javascript|typescript|golang|c\+\+|java|ruby|php|swift|kotlin|"
    r"sql|postgres|sqlite|mysql|redis|docker|kubernetes|k8s|git|github|vim|neovim|emacs|vscode|"
    r"llm|llms|gpt|chatgpt|openai|claude|anthropic|pytorch|tensorflow|cuda|transformer|agentic|"
    r"compiler|interpreter|assembler|assembly|bytecode|wasm|webassembly|cpu|gpu|fpga|asic|riscv|risc-v|"
    r"algorithm|algorithms|data structure|programming|programmer|coding|codebase|software engineer|"
    r"developer|devops|backend|frontend|fullstack|microservices|distributed system|database|tcp|http/|"
    r"browser engine|operating system|open source|open-source|hackathon|keynote|conference talk|"
    r"y combinator|yc startup|silicon valley|machine learning|deep learning|neural network|"
    r"cybersecurity|vulnerability|exploit|reverse engineer|decompile|benchmark|cli tool|terminal|"
    r"commodore|atari|amiga|ms-dos|dosbox|mainframe|x86|arm64"
    r")\b",
    re.IGNORECASE,
)

# Filter out daily news bulletins / promos / trailers from public broadcasters (e.g. NHK WORLD-JAPAN).
NEWS_OR_PROMO_EXCLUDE_RE = re.compile(
    r"(?:\bNHK WORLD-JAPAN NEWS\b|\bNEWSLINE\b|\bNewsroom Tokyo\b|\bBIZ STREAM\b|"
    r"\bDirect Talk\b|\bTrailer\b|\bTeaser\b|\bPreview\b|#shorts\b)",
    re.IGNORECASE,
)

# Business Insider: keep only Still Standing / traditional craft & food making features.
STILL_STANDING_INCLUDE_RE = re.compile(
    r"(?:\bStill Standing\b|\bSo Expensive\b|\bTraditional\b|\bHandcrafted\b|"
    r"\bAncient\b|\bArtisan\b|\bHow .{3,50} (?:Is|Are) Made\b)",
    re.IGNORECASE,
)

# Curated institutional YouTube sources fetched via official Data API v3 playlistItems (1 unit/call).
# No regionRestriction filtering is applied because the user can watch region-locked videos directly.
YOUTUBE_CURATED_SOURCES: list[dict] = [
    {
        "source": "FRONTLINE",
        "handle": "@frontline",
        "limit": 25,
        "fetch_pages": 1,
        "min_duration": 300,
        "exclude_news": True,
    },
    {
        "source": "ARTE",
        "handle": "@artetvdocumentary",
        "limit": 35,
        "fetch_pages": 1,
        "min_duration": 300,
        "exclude_news": True,
    },
    {
        "source": "NFB",
        "username": "nfb",
        "handle": "@NFB",
        "limit": 25,
        "fetch_pages": 1,
        "min_duration": 180,
        "exclude_news": True,
    },
    {
        "source": "AEON",
        "channel_id": "UC88WrCBH7BJi1je9q5AMf4Q",
        "limit": 35,
        "fetch_pages": 1,
        "min_duration": 180,
        "exclude_news": True,
    },
    {
        "source": "WITNESS",
        "playlist_id": "PL6698BA1F3CDC7323",
        "limit": 35,
        "fetch_pages": 1,
        "min_duration": 300,
        "exclude_news": True,
    },
    {
        "source": "NHK",
        "handle": "@NHKWORLDJAPAN",
        "limit": 35,
        "fetch_pages": 3,
        "min_duration": 300,
        "exclude_news": True,
    },
    {
        "source": "DW",
        "channel_id": "UCW39zufHfsuGgpLviKh297Q",
        "limit": 35,
        "fetch_pages": 1,
        "min_duration": 300,
        "exclude_news": True,
    },
    {
        "source": "CNA",
        "channel_id": "UC_Lnb8ZHqqgLbp-7hltuT9w",
        "limit": 35,
        "fetch_pages": 2,
        "min_duration": 300,
        "exclude_news": True,
    },
    {
        "source": "INSIDER_FOOD",
        "handle": "@InsiderFood",
        "limit": 30,
        "fetch_pages": 2,
        "min_duration": 240,
        "exclude_news": True,
    },
    {
        "source": "STILL_STANDING",
        "handle": "@BusinessInsider",
        "limit": 25,
        "fetch_pages": 4,
        "min_duration": 240,
        "exclude_news": True,
        "include_re": STILL_STANDING_INCLUDE_RE,
    },
]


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
        vid = parsed.path.strip("/").split("/")[0]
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


def is_hn_tech_video(title: str, channel: str = "", desc: str = "") -> bool:
    blob = f"{title} {channel} {desc[:200]}"
    return bool(HN_TECH_EXCLUDE_RE.search(blob))


def is_news_or_promo_video(title: str) -> bool:
    return bool(NEWS_OR_PROMO_EXCLUDE_RE.search(title or ""))


def http_get_json(url: str, timeout: int = 20):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; BolinDiscover/5.0)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_wp_youtube_candidates(
    api_base: str,
    source_name: str,
    *,
    max_pages: int = 2,
    per_page: int = 50,
    extra_params: dict[str, str] | None = None,
) -> list[dict]:
    """Fetch embedded YouTube video IDs from a WordPress REST API posts endpoint."""
    seen: set[str] = set()
    candidates: list[dict] = []

    for page in range(1, max_pages + 1):
        params = {
            "per_page": str(per_page),
            "page": str(page),
            "_fields": "id,title,content",
        }
        if extra_params:
            params.update(extra_params)
        url = f"{api_base}?{urllib.parse.urlencode(params)}"
        try:
            posts = http_get_json(url, timeout=25)
        except Exception as exc:
            print(f"WARN: {source_name} page {page} failed: {exc}", file=sys.stderr)
            break

        if not isinstance(posts, list) or not posts:
            break

        for post in posts:
            content = (post.get("content") or {}).get("rendered") or ""
            m = YT_EMBED_RE.search(content)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            raw_title = (post.get("title") or {}).get("rendered") or ""
            candidates.append(
                {
                    "id": vid,
                    "source": source_name,
                    "hnPoints": 0,
                    "fallbackTitle": html.unescape(raw_title).strip(),
                }
            )

    return candidates


def fetch_tdf_candidates(max_pages: int = TDF_PAGES) -> list[dict]:
    """Fetch human-curated free documentaries from Top Documentary Films (non-Science)."""
    return fetch_wp_youtube_candidates(
        TDF_API_BASE,
        "TDF",
        max_pages=max_pages,
        per_page=50,
        extra_params={"categories": TDF_CATEGORIES},
    )


def fetch_craftsmanship_candidates(max_pages: int = CRAFTSMANSHIP_PAGES) -> list[dict]:
    """Fetch traditional artisan, craft, and heritage food videos from Craftsmanship Magazine."""
    return fetch_wp_youtube_candidates(
        CRAFTSMANSHIP_API_BASE,
        "CRAFTSMANSHIP",
        max_pages=max_pages,
        per_page=40,
    )


def fetch_tksst_candidates(max_pages: int = TKSST_PAGES) -> list[dict]:
    """Fetch curated curiosity YouTube videos from The Kid Should See This WP REST API."""
    return fetch_wp_youtube_candidates(
        TKSST_API_BASE,
        "TKSST",
        max_pages=max_pages,
        per_page=50,
    )


def resolve_uploads_playlist_id(api_key: str, spec: dict) -> str | None:
    """Resolve a YouTube playlist ID from an explicit playlist_id, channel_id, handle, or username."""
    if spec.get("playlist_id"):
        return str(spec["playlist_id"]).strip()

    channel_id = (spec.get("channel_id") or "").strip()
    if channel_id.startswith("UC") and len(channel_id) == 24:
        return "UU" + channel_id[2:]

    lookups: list[tuple[str, str]] = []
    if spec.get("handle"):
        lookups.append(("forHandle", str(spec["handle"]).strip()))
    if spec.get("username"):
        lookups.append(("forUsername", str(spec["username"]).strip()))

    for param_key, param_val in lookups:
        params = {
            "part": "contentDetails",
            param_key: param_val,
            "key": api_key,
        }
        url = f"{YT_API_BASE}/channels?{urllib.parse.urlencode(params)}"
        try:
            data = http_get_json(url, timeout=20)
            items = data.get("items") or []
            if items:
                uploads = (
                    (items[0].get("contentDetails") or {})
                    .get("relatedPlaylists", {})
                    .get("uploads")
                )
                if uploads:
                    return str(uploads).strip()
        except Exception as exc:
            print(f"WARN: channel resolve failed for {spec['source']} ({param_val}): {exc}", file=sys.stderr)
    return None


def fetch_youtube_playlist_candidates(
    api_key: str,
    spec: dict,
) -> list[dict]:
    """Fetch recent videos from an institutional YouTube channel uploads or curated playlist."""
    playlist_id = resolve_uploads_playlist_id(api_key, spec)
    if not playlist_id:
        print(f"WARN: could not resolve playlist for {spec['source']}", file=sys.stderr)
        return []

    max_pages = int(spec.get("fetch_pages") or 1)
    include_re = spec.get("include_re")
    seen: set[str] = set()
    candidates: list[dict] = []
    page_token = ""

    for page in range(max_pages):
        params = {
            "part": "snippet,contentDetails",
            "playlistId": playlist_id,
            "maxResults": "50",
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        url = f"{YT_API_BASE}/playlistItems?{urllib.parse.urlencode(params)}"
        try:
            data = http_get_json(url, timeout=20)
        except Exception as exc:
            print(f"WARN: playlistItems failed for {spec['source']} p{page + 1}: {exc}", file=sys.stderr)
            break

        items = data.get("items") or []
        if not items:
            break

        for item in items:
            snippet = item.get("snippet") or {}
            vid = (
                (item.get("contentDetails") or {}).get("videoId")
                or (snippet.get("resourceId") or {}).get("videoId")
                or ""
            ).strip()
            if not vid or not VIDEO_ID_RE.match(vid) or vid in seen:
                continue
            title = (snippet.get("title") or "").strip()
            if title in ("Private video", "Deleted video"):
                continue
            if include_re and not include_re.search(title):
                continue
            seen.add(vid)
            candidates.append(
                {
                    "id": vid,
                    "source": spec["source"],
                    "hnPoints": 0,
                    "fallbackTitle": title,
                }
            )

        page_token = (data.get("nextPageToken") or "").strip()
        if not page_token:
            break

    return candidates


def fetch_hn_candidates(now_ts: int | None = None) -> list[dict]:
    """Collect deduplicated YouTube video candidates from Hacker News via Algolia API."""
    now = int(now_ts if now_ts is not None else time.time())
    cutoff = now - HN_RECENT_WINDOW_DAYS * 86400

    queries = [
        ("search", "youtube.com/watch", f"points>{HN_ALL_TIME_MIN_POINTS}", 2),
        ("search_by_date", "youtube.com/watch", f"points>{HN_RECENT_MIN_POINTS},created_at_i>{cutoff}", 2),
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
                    by_id[vid] = {
                        "id": vid,
                        "source": "HN",
                        "hnPoints": points,
                        "fallbackTitle": hn_title,
                    }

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


def _filter_track(
    candidates: list[dict],
    meta: dict[str, dict],
    *,
    seen_ids: set[str],
    channel_counts: dict[str, int],
    max_per_channel: int | None,
    max_count: int,
    exclude_tech: bool = False,
    exclude_news: bool = False,
    min_duration: int = 0,
) -> list[dict]:
    videos: list[dict] = []
    for cand in candidates:
        if len(videos) >= max_count:
            break
        vid = cand["id"]
        if vid in seen_ids:
            continue
        item = meta.get(vid)
        if not item or (item.get("status") or {}).get("privacyStatus") != "public":
            continue
        snippet = item.get("snippet") or {}
        if snippet.get("liveBroadcastContent") not in (None, "", "none"):
            continue

        title = (snippet.get("title") or cand.get("fallbackTitle") or "").strip()
        channel_name = (snippet.get("channelTitle") or "").strip() or "Unknown"
        desc = re.sub(r"\s+", " ", (snippet.get("description") or "").strip())[:300]

        if exclude_tech and is_hn_tech_video(title, channel_name, desc):
            continue
        if exclude_news and is_news_or_promo_video(title):
            continue

        dur = parse_iso8601_duration((item.get("contentDetails") or {}).get("duration")) or 0
        if min_duration and dur < min_duration:
            continue

        channel_key = (snippet.get("channelId") or channel_name).strip()
        if max_per_channel is not None and channel_counts.get(channel_key, 0) >= max_per_channel:
            continue

        thumbs = snippet.get("thumbnails") or {}
        thumb = (
            (thumbs.get("high") or thumbs.get("medium") or {}).get("url")
            or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        )

        videos.append(
            {
                "id": vid,
                "title": title,
                "channel": channel_name,
                "durationSec": dur,
                "thumbnail": thumb,
                "source": cand.get("source") or "TDF",
                "hnPoints": int(cand.get("hnPoints") or 0),
                "_desc": desc,
            }
        )
        seen_ids.add(vid)
        channel_counts[channel_key] = channel_counts.get(channel_key, 0) + 1
    return videos


def collect_tracks(tracks: list[dict], meta: dict[str, dict]) -> list[dict]:
    """Merge multiple curated tracks with per-track quotas and channel limits."""
    seen_ids: set[str] = set()
    channel_counts: dict[str, int] = {}
    all_videos: list[dict] = []

    for track in tracks:
        picked = _filter_track(
            track["candidates"],
            meta,
            seen_ids=seen_ids,
            channel_counts=channel_counts,
            max_per_channel=track.get("max_per_channel"),
            max_count=int(track["limit"]),
            exclude_tech=bool(track.get("exclude_tech", False)),
            exclude_news=bool(track.get("exclude_news", False)),
            min_duration=int(track.get("min_duration") or 0),
        )
        all_videos.extend(picked)

    return all_videos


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
            "source": v.get("source") or "",
            "desc": v.get("_desc") or "",
        }
        for v in batch
    ]
    prompt = (
        "你是一位品味极佳的中文纪录片与人文杂志编辑。请为下面每个 YouTube 视频生成：\n"
        "1. titleZh：自然地道的中文标题（12–28字，保留地名/人物/专有名词，克制有画面感，不要标题党，不要加书名号或引号）；\n"
        "2. summaryZh：一句简洁中文看点（25–48字），直接点出故事、工艺或现实切口，禁止以「这个视频介绍了/本片讲述了/本视频」开头。\n"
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
        headers={"Content-Type": "application/json", "User-Agent": "BolinDiscover/5.0"},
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
        print(
            f"Translating {len(pending)} new videos with {GEMINI_MODEL} LOW thinking "
            f"(cached: {len(videos) - len(pending)})"
        )
        for i in range(0, len(pending), TRANSLATE_BATCH_SIZE):
            batch = pending[i : i + TRANSLATE_BATCH_SIZE]
            try:
                res = translate_batch_gemini(gemini_api_key, batch)
                batch_res, usage = res if isinstance(res, tuple) else (res, {})
                translated.update(batch_res)
                prompt_tokens += int(usage.get("promptTokenCount") or 0)
                output_tokens += int(usage.get("candidatesTokenCount") or 0) + int(
                    usage.get("thoughtsTokenCount") or 0
                )
            except Exception as exc:
                print(f"WARN: Gemini batch {i // TRANSLATE_BATCH_SIZE + 1} failed: {exc}", file=sys.stderr)
            if i + TRANSLATE_BATCH_SIZE < len(pending):
                time.sleep(0.3)
        if prompt_tokens or output_tokens:
            est_usd = (prompt_tokens / 1_000_000) * GEMINI_INPUT_USD_PER_M + (
                output_tokens / 1_000_000
            ) * GEMINI_OUTPUT_USD_PER_M
            print(
                f"Gemini usage: input={prompt_tokens} tok, output+thoughts={output_tokens} tok, est=${est_usd:.4f}"
            )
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
            "source": v["source"],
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

    tracks: list[dict] = []

    # 1. Human-curated editorial sites (WP REST API)
    tracks.append(
        {
            "name": "TDF",
            "candidates": fetch_tdf_candidates(),
            "limit": TDF_MAX_VIDEOS,
            "max_per_channel": MAX_PER_CHANNEL_TDF,
            "min_duration": 300,
        }
    )
    tracks.append(
        {
            "name": "CRAFTSMANSHIP",
            "candidates": fetch_craftsmanship_candidates(),
            "limit": CRAFTSMANSHIP_MAX_VIDEOS,
            "max_per_channel": 4,
            "min_duration": 60,
        }
    )

    # 2. Institutional documentary, craft, and food broadcasters (YouTube Data API v3)
    for spec in YOUTUBE_CURATED_SOURCES:
        cands = fetch_youtube_playlist_candidates(yt_key, spec)
        tracks.append(
            {
                "name": spec["source"],
                "candidates": cands,
                "limit": spec["limit"],
                "max_per_channel": None,  # Institutional channels rotate across diverse global topics
                "exclude_news": bool(spec.get("exclude_news", False)),
                "min_duration": int(spec.get("min_duration") or 0),
            }
        )

    # 3. Accent tracks: keep a light slice of TKSST & non-CS HN for serendipity
    tracks.append(
        {
            "name": "TKSST",
            "candidates": fetch_tksst_candidates(),
            "limit": TKSST_MAX_VIDEOS,
            "max_per_channel": MAX_PER_CHANNEL_INDIE,
        }
    )
    tracks.append(
        {
            "name": "HN",
            "candidates": fetch_hn_candidates(),
            "limit": HN_MAX_VIDEOS,
            "max_per_channel": MAX_PER_CHANNEL_INDIE,
            "exclude_tech": True,
        }
    )

    all_ids = [c["id"] for t in tracks for c in t["candidates"]]
    if not all_ids:
        print("ERROR: fetched 0 candidates across all sources; keeping previous pool.", file=sys.stderr)
        return 1

    meta = fetch_videos_meta(yt_key, all_ids)
    videos = collect_tracks(tracks, meta)
    if not videos:
        print("ERROR: 0 valid public videos after filtering; keeping previous pool.", file=sys.stderr)
        return 1

    cache = load_translation_cache(OUTPUT_PATH)
    enriched = enrich_chinese_metadata(videos, cache, gemini_key)

    counts: dict[str, int] = {}
    for v in enriched:
        src = v.get("source") or "UNKNOWN"
        counts[src] = counts.get(src, 0) + 1
    breakdown = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))

    payload = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Curated Documentaries, Craft & Culture (+ light TKSST/HN)",
        "videos": enriched,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    zh_count = sum(1 for v in enriched if v.get("titleZh"))
    print(f"Updated {OUTPUT_PATH} ({len(enriched)} videos: {breakdown}; {zh_count} with Chinese copy)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

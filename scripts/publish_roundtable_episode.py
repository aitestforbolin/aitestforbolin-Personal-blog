#!/usr/bin/env python3
# 用途：将圆桌播客脚本合成为三人音频并上传 GitHub Releases，同时更新节目归档、去重记录和 RSS。
"""Synthesize 3-person Roundtable Podcast MP3 (Yunxi + Xiaoxiao + Yunjian), upload to GitHub Releases,
update episode archive, anti-duplication ledger, and Podcast RSS 2.0 `roundtable/feed.xml`.

Zero monthly cost ($0):
- Voices: Free Microsoft Edge Neural TTS (`zh-CN-YunxiNeural`, `zh-CN-XiaoxiaoNeural`, `zh-CN-YunjianNeural`)
- Audio hosting: Free GitHub Releases (`roundtable-audio` tag) — zero Git repo bloat, global CDN URL
- Static page & RSS feed: Free GitHub Pages (`roundtable/index.html` & `roundtable/feed.xml`)
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
from email.utils import format_datetime
import html
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "roundtable" / "sources.json"
REQUEST_PATH = ROOT / "data" / "roundtable" / "publish_request.json"
INDEX_PATH = ROOT / "data" / "roundtable.json"
ARCHIVE_DIR = ROOT / "data" / "roundtable" / "episodes"
LEDGER_PATH = ROOT / "data" / "roundtable" / "seen_ledger.json"
FEED_PATH = ROOT / "roundtable" / "feed.xml"


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def fmt_mmss(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    m, rem = divmod(s, 60)
    if m >= 60:
        h, m2 = divmod(m, 60)
        return f"{h:02d}:{m2:02d}:{rem:02d}"
    return f"{m:02d}:{rem:02d}"


def validate_publish_request(req: dict, cast_cfg: dict) -> list[str]:
    errors: list[str] = []
    if req.get("schemaVersion") != 1:
        errors.append("schemaVersion must be 1")
    ep_id = req.get("episodeId") or ""
    if not ep_id:
        errors.append("missing episodeId")
    slot = req.get("slot")
    if slot not in ("morning", "evening", "pilot"):
        errors.append("slot must be morning, evening, or pilot")
    if not (req.get("title") or "").strip():
        errors.append("missing title")
    turns = req.get("dialogue")
    if not isinstance(turns, list) or len(turns) < 6:
        errors.append("dialogue must contain at least 6 turns")
        return errors

    valid_speakers = set(cast_cfg.keys())
    for idx, turn in enumerate(turns):
        spk = turn.get("speaker")
        txt = (turn.get("text") or "").strip()
        if spk not in valid_speakers:
            errors.append(f"turn[{idx}] invalid speaker '{spk}'")
        if not txt:
            errors.append(f"turn[{idx}] empty text")
    return errors


async def synthesize_episode_mp3(
    dialogue: list[dict],
    cast_cfg: dict,
    out_mp3: Path,
    concurrency: int = 5,
) -> tuple[list[dict], float]:
    import edge_tts

    sem = asyncio.Semaphore(concurrency)
    tmpdir = Path(tempfile.mkdtemp(prefix="roundtable_tts_"))
    try:
        async def synth_one(idx: int, turn: dict) -> tuple[int, Path]:
            cfg = cast_cfg[turn["speaker"]]
            seg_path = tmpdir / f"seg_{idx:04d}.mp3"
            async with sem:
                for attempt in range(3):
                    try:
                        comm = edge_tts.Communicate(
                            turn["text"].strip(),
                            voice=cfg["voice"],
                            rate=cfg.get("rate", "+0%"),
                            pitch=cfg.get("pitch", "+0Hz"),
                        )
                        await comm.save(str(seg_path))
                        if seg_path.exists() and seg_path.stat().st_size > 200:
                            return idx, seg_path
                    except Exception:
                        if attempt == 2:
                            raise
                        await asyncio.sleep(1.2 * (attempt + 1))
            return idx, seg_path

        tasks = [synth_one(i, t) for i, t in enumerate(dialogue)]
        results = await asyncio.gather(*tasks)
        results.sort(key=lambda x: x[0])

        gap_mp3 = tmpdir / "gap.mp3"
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-t", "0.14", "-q:a", "4", str(gap_mp3),
            ],
            check=True,
            capture_output=True,
        )

        timed_dialogue: list[dict] = []
        cum_sec = 0.0
        concat_lines: list[str] = []

        for i, (_, seg_path) in enumerate(results):
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", str(seg_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            dur = float(probe.stdout.strip())
            enriched = dict(dialogue[i])
            enriched["start"] = round(cum_sec, 2)
            enriched["duration"] = round(dur, 2)
            enriched["end"] = round(cum_sec + dur, 2)
            timed_dialogue.append(enriched)

            concat_lines.append(f"file '{seg_path}'")
            if i < len(results) - 1:
                concat_lines.append(f"file '{gap_mp3}'")
                cum_sec += dur + 0.14
            else:
                cum_sec += dur

        concat_file = tmpdir / "concat.txt"
        concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
                "-ar", "24000", "-ac", "1", "-b:a", "48k", str(out_mp3),
            ],
            check=True,
            capture_output=True,
        )
        return timed_dialogue, round(cum_sec, 2)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def compute_chapters(timed_dialogue: list[dict]) -> list[dict]:
    chapters: list[dict] = []
    seen_sections: set[str] = set()
    for turn in timed_dialogue:
        sec = (turn.get("section") or "").strip()
        if sec and sec not in seen_sections:
            seen_sections.add(sec)
            chapters.append({
                "title": sec,
                "start": turn["start"],
                "timeLabel": fmt_mmss(turn["start"]),
            })
    return chapters


def publish_to_audio_cdn_branch(
    mp3_path: Path,
    branch: str = "roundtable-audio-cdn",
    repo_slug: str = "aitestforbolin/aitestforbolin-Personal-blog",
    keep_latest: int = 14,
) -> str:
    """Maintain a single-commit squashed orphan branch holding the latest N MP3s
    so jsDelivr serves proper `Content-Type: audio/mpeg` + `Accept-Ranges: bytes`
    without ever bloating `main` Git history."""
    origin_url = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    tmpdir = Path(tempfile.mkdtemp(prefix="roundtable_cdn_"))
    try:
        # Clone existing CDN branch (depth 1) if present to retain recent episodes
        clone = subprocess.run(
            ["git", "clone", "--depth", "1", "--branch", branch, origin_url, str(tmpdir / "prev")],
            capture_output=True,
            text=True,
            check=False,
        )
        stage = tmpdir / "stage"
        stage.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=str(stage), check=True)
        subprocess.run(["git", "config", "user.name", "github-actions[bot]"], cwd=str(stage), check=True)
        subprocess.run(
            ["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"],
            cwd=str(stage),
            check=True,
        )

        # Copy existing recent MP3s (sorted newest-first by filename date)
        if clone.returncode == 0 and (tmpdir / "prev").exists():
            existing_mp3s = sorted(
                (tmpdir / "prev").glob("roundtable-*.mp3"),
                key=lambda p: p.name,
                reverse=True,
            )
            for old_mp3 in existing_mp3s[: max(0, keep_latest - 1)]:
                if old_mp3.name != mp3_path.name:
                    shutil.copy2(old_mp3, stage / old_mp3.name)

        shutil.copy2(mp3_path, stage / mp3_path.name)
        subprocess.run(["git", "add", "."], cwd=str(stage), check=True)
        subprocess.run(["git", "commit", "-q", "-m", f"Publish {mp3_path.name}"], cwd=str(stage), check=True)
        commit_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(stage),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        subprocess.run(
            ["git", "push", "-f", origin_url, f"HEAD:refs/heads/{branch}"],
            cwd=str(stage),
            check=True,
        )
        return f"https://cdn.jsdelivr.net/gh/{repo_slug}@{commit_sha}/{mp3_path.name}"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def build_rss_xml(podcast_cfg: dict, episodes_meta: list[dict]) -> str:
    title = html.escape(podcast_cfg.get("title", "三人圆桌"))
    desc = html.escape(podcast_cfg.get("subtitle", "高密度大白话时政对谈"))
    site_url = html.escape(podcast_cfg.get("siteUrl", ""))
    feed_url = html.escape(podcast_cfg.get("feedUrl", ""))

    items_xml: list[str] = []
    for ep in episodes_meta[:40]:
        ep_title = html.escape(ep["title"])
        ep_summary = html.escape(ep.get("summary") or "")
        audio_url = html.escape(ep["audioUrl"])
        audio_bytes = int(ep.get("audioBytes") or 0)
        guid = html.escape(ep["episodeId"])
        dur = html.escape(ep.get("durationLabel") or "30:00")
        try:
            dt = datetime.fromisoformat(ep["publishedAt"])
        except Exception:
            dt = datetime.now(SHANGHAI)
        pub_rfc = format_datetime(dt)

        items_xml.append(
            f"""    <item>
      <title>{ep_title}</title>
      <description>{ep_summary}</description>
      <link>{site_url}?ep={guid}</link>
      <guid isPermaLink="false">{guid}</guid>
      <pubDate>{pub_rfc}</pubDate>
      <enclosure url="{audio_url}" length="{audio_bytes}" type="audio/mpeg" />
      <itunes:duration>{dur}</itunes:duration>
    </item>"""
        )

    joined_items = "\n".join(items_xml)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{title}</title>
    <link>{site_url}</link>
    <atom:link href="{feed_url}" rel="self" type="application/rss+xml" />
    <description>{desc}</description>
    <language>zh-cn</language>
    <itunes:author>Bolin Brief Roundtable</itunes:author>
    <itunes:explicit>false</itunes:explicit>
{joined_items}
  </channel>
</rss>
"""


def update_dedup_ledger(req: dict, now_iso: str) -> None:
    ledger = load_json(LEDGER_PATH, {"schemaVersion": 1, "seenItems": [], "coveredTopics": []})
    existing_fps = {it.get("fingerprint") for it in ledger.get("seenItems", [])}

    for fp in req.get("usedFingerprints") or []:
        if fp and fp not in existing_fps:
            ledger.setdefault("seenItems", []).append({
                "fingerprint": fp,
                "episodeId": req["episodeId"],
                "seenAt": now_iso,
            })
            existing_fps.add(fp)

    for topic in req.get("coveredTopics") or []:
        if topic:
            ledger.setdefault("coveredTopics", []).append({
                "topic": topic,
                "episodeId": req["episodeId"],
                "slot": req.get("slot"),
                "coveredAt": now_iso,
            })

    ledger["updatedAt"] = now_iso
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Synthesize and publish Roundtable episode.")
    parser.add_argument("--request", type=Path, default=REQUEST_PATH)
    parser.add_argument("--local-audio-out", type=Path, help="Save MP3 locally instead of uploading to GitHub Releases")
    parser.add_argument("--audio-url-override", help="Override audioUrl when testing locally without Release upload")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()

    cfg = load_json(SOURCES_PATH, {})
    cast_cfg = cfg.get("cast") or {}
    podcast_cfg = cfg.get("podcast") or {}

    req = load_json(args.request, {})
    errs = validate_publish_request(req, cast_cfg)
    if errs:
        raise SystemExit("Invalid publish_request: " + "; ".join(errs))

    if args.validate_only:
        total_chars = sum(len(t["text"]) for t in req["dialogue"])
        print(f"VALIDATE_OK episode={req['episodeId']} turns={len(req['dialogue'])} chars={total_chars}")
        return 0

    ep_id = req["episodeId"]
    mp3_filename = f"roundtable-{ep_id}.mp3"
    out_mp3 = args.local_audio_out or (Path(tempfile.gettempdir()) / mp3_filename)
    if out_mp3.is_dir() or out_mp3.suffix.lower() != ".mp3":
        out_mp3 = out_mp3 / mp3_filename

    timed_dialogue, total_sec = asyncio.run(synthesize_episode_mp3(req["dialogue"], cast_cfg, out_mp3))
    audio_bytes = out_mp3.stat().st_size

    if args.audio_url_override:
        audio_url = args.audio_url_override
    elif args.local_audio_out:
        audio_url = f"./audio/{out_mp3.name}"
    else:
        audio_url = publish_to_audio_cdn_branch(out_mp3)

    now_iso = datetime.now(SHANGHAI).isoformat(timespec="seconds")
    chapters = compute_chapters(timed_dialogue)
    total_chars = sum(len(t["text"]) for t in timed_dialogue)

    episode_full = {
        "schemaVersion": 1,
        "episodeId": ep_id,
        "date": req.get("date") or ep_id[:10],
        "slot": req["slot"],
        "slotLabel": "早间档 07:00" if req["slot"] == "morning" else ("晚间档 17:00" if req["slot"] == "evening" else "试播特辑"),
        "title": req["title"].strip(),
        "summary": (req.get("summary") or "").strip(),
        "publishedAt": now_iso,
        "durationSeconds": total_sec,
        "durationLabel": fmt_mmss(total_sec),
        "charCount": total_chars,
        "audioUrl": audio_url,
        "audioBytes": audio_bytes,
        "topics": req.get("coveredTopics") or [],
        "sources": req.get("sources") or [],
        "chapters": chapters,
        "cast": {k: {"name": v["name"], "role": v["role"], "voice": v["voice"]} for k, v in cast_cfg.items()},
        "dialogue": timed_dialogue,
    }

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ep_path = ARCHIVE_DIR / f"{ep_id}.json"
    ep_path.write_text(json.dumps(episode_full, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Update master index `data/roundtable.json`
    index_data = load_json(INDEX_PATH, {"schemaVersion": 1, "episodes": []})
    existing_eps = [e for e in index_data.get("episodes", []) if e.get("episodeId") != ep_id]

    summary_entry = {
        "episodeId": ep_id,
        "date": episode_full["date"],
        "slot": episode_full["slot"],
        "slotLabel": episode_full["slotLabel"],
        "title": episode_full["title"],
        "summary": episode_full["summary"],
        "publishedAt": now_iso,
        "durationSeconds": total_sec,
        "durationLabel": episode_full["durationLabel"],
        "charCount": total_chars,
        "audioUrl": audio_url,
        "audioBytes": audio_bytes,
        "topics": episode_full["topics"],
        "chapters": chapters,
        "detailPath": f"../data/roundtable/episodes/{ep_id}.json",
    }
    episodes_sorted = [summary_entry] + existing_eps
    episodes_sorted.sort(key=lambda x: x.get("publishedAt") or "", reverse=True)

    master_payload = {
        "schemaVersion": 1,
        "updatedAt": now_iso,
        "podcast": podcast_cfg,
        "cast": episode_full["cast"],
        "latestEpisodeId": episodes_sorted[0]["episodeId"],
        "episodes": episodes_sorted,
    }
    INDEX_PATH.write_text(json.dumps(master_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Rebuild Podcast RSS 2.0 feed
    FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    FEED_PATH.write_text(build_rss_xml(podcast_cfg, episodes_sorted), encoding="utf-8")

    # Commit covered topics & fingerprints to dedup ledger
    update_dedup_ledger(req, now_iso)

    print(f"PUBLISH_OK episode={ep_id} duration={episode_full['durationLabel']} audio={audio_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

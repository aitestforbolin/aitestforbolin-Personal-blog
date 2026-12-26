#!/usr/bin/env python3
# 用途：将每日内参脚本合成为双人音频并上传 GitHub Releases，同时更新节目归档、去重记录和 RSS。
"""Synthesize channel brief MP3 (Yunxi + Xiaoxiao; legacy Yunjian supported), upload to GitHub Releases,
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
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
from zoneinfo import ZoneInfo

from roundtable_youtube import extraction_telemetry, canonical_url, MODEL

SHANGHAI = ZoneInfo("Asia/Shanghai")
ROOT = Path(__file__).resolve().parents[1]
SOURCES_PATH = ROOT / "data" / "roundtable" / "sources.json"
REQUEST_PATH = ROOT / "data" / "roundtable" / "publish_request.json"
INDEX_PATH = ROOT / "data" / "roundtable.json"
ARCHIVE_DIR = ROOT / "data" / "roundtable" / "episodes"
LEDGER_PATH = ROOT / "data" / "roundtable" / "seen_ledger.json"
PACKET_PATH = ROOT / "data" / "roundtable" / "latest_input_packet.json"
FEED_PATH = ROOT / "roundtable" / "feed.xml"


# 读取节目配置或索引，文件不存在时使用默认值。
def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


# 将秒数转换为分秒或时分秒，供播放器和章节展示。
def fmt_mmss(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    m, rem = divmod(s, 60)
    if m >= 60:
        h, m2 = divmod(m, 60)
        return f"{h:02d}:{m2:02d}:{rem:02d}"
    return f"{m:02d}:{rem:02d}"


# 检查节目编号、档位、标题和每段对话的角色及正文。
def validate_publish_request(req: dict, cast_cfg: dict) -> list[str]:
    errors: list[str] = []
    if req.get("schemaVersion") != 1:
        errors.append("schemaVersion must be 1")
    ep_id = req.get("episodeId") or ""
    if not ep_id:
        errors.append("missing episodeId")
    slot = req.get("slot")
    if slot not in ("morning", "evening", "pilot", "daily"):
        errors.append("slot must be morning, evening, pilot, or daily")
    if slot == "daily" and ep_id != f"{req.get('date', '')}-daily":
        errors.append("daily episodeId must equal date + '-daily'")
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
        if idx > 0 and spk == turns[idx - 1].get("speaker"):
            errors.append(f"turn[{idx}] consecutive speaker '{spk}' (same as turn[{idx - 1}])")
    return errors


# 指定旧输入重写时读取独立快照，不覆盖或重抓 latest_input_packet。
def load_request_packet(req):
    replay_path = req.get('inputPacketPath')
    if not replay_path:
        return load_json(PACKET_PATH, {})
    expected = f"data/roundtable/replays/{req.get('date')}-input.json"
    if replay_path != expected or req.get('editorialVersion') != '3.0':
        raise ValueError('invalid replay input path')
    path = (ROOT / replay_path).resolve()
    if not path.is_relative_to((ROOT / 'data/roundtable/replays').resolve()):
        raise ValueError('replay path outside allowed directory')
    packet = load_json(path, {})
    if packet.get('inputOrigin') != 'legacy_input_replay' or packet.get('sourceSchemaVersion') != 2:
        raise ValueError('replay requires explicit legacy provenance')
    return packet


# v3 素材绑定与覆盖清单校验：写稿只提交内容引用，技术用量由程序联表。
def validate_v3_request(req, packet):
    errors = []
    if packet.get('schemaVersion') != 3 or packet.get('sourceMode') != 'youtube_only':
        return ['v3 requires a fresh youtube_only schemaVersion=3 packet']
    if packet.get('episodeId') != req.get('episodeId') or packet.get('date') != req.get('date'):
        errors.append('publish request does not match input packet')
    if packet.get('skipGeneration') or not packet.get('videos'):
        errors.append('no new usable videos; skip generation')
    turns = req.get('dialogue', [])
    chars = sum(len(t.get('text', '').strip()) for t in turns)
    if not 2800 <= chars <= 15000:
        errors.append('v3 char count must be 2800..15000 (9200 is a soft limit)')
    if any(t.get('speaker') not in ('A', 'B') for t in turns):
        errors.append('v3 only uses speakers A/B')
    if any(len(t.get('text', '').strip()) > 240 for t in turns):
        errors.append('v3 turn exceeds 240 chars')
    videos = {v['fingerprint']: v for v in packet.get('videos', [])}
    used = req.get('usedFingerprints') or []
    if not used or len(used) != len(set(used)) or set(used) - videos.keys():
        errors.append('usedFingerprints must uniquely reference usable input videos')
    expected = {f"{fp}:{i}" for fp, v in videos.items() for i, _ in enumerate(v.get('items', []))}
    groups = req.get('coverageGroups')
    if not isinstance(groups, list) or not groups:
        return errors + ['coverageGroups required for merged-topic coverage audit']
    seen, covered, eligible = set(), 0, 0
    for group in groups:
        refs = group.get('itemRefs', [])
        if not refs or any(r not in expected or r in seen for r in refs) or len(set(refs)) != len(refs):
            errors.append('coverageGroups contains missing/duplicate/unknown item refs')
        seen.update(refs)
        state = group.get('status')
        if state not in ('covered', 'omitted', 'no_new_information'):
            errors.append('invalid coverage status')
        if state != 'covered' and not group.get('reason', '').strip():
            errors.append('omitted topics require a reason')
        if state == 'no_new_information':
            continue
        eligible += 1
        if state == 'covered':
            covered += 1
            if any(r.split(':')[0] not in used for r in refs):
                errors.append('covered topic refers to an unused video')
            indices = group.get('turnIndices', [])
            if not indices or any(type(i) is not int or not 0 <= i < len(turns) for i in indices):
                errors.append('covered topic requires valid zero-based turnIndices')
    if seen != expected:
        errors.append('coverageGroups must account for every input item')
    if not eligible or covered / eligible < 0.85:
        errors.append('merged-topic coverage below 85%')
    return errors


def build_topic_navigation(video, coverage_groups):
    """原片定位只取输入时间戳；无效或越界时间不生成链接。"""
    def seconds_of(ts):
        parts = str(ts).split(':')
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            return None
        values = list(map(int, parts))
        if values[-1] >= 60 or (len(values) == 3 and values[-2] >= 60):
            return None
        seconds = sum(n * unit for n, unit in zip(reversed(values), (1, 60, 3600)))
        return seconds if 0 <= seconds < video.get('durationSeconds', 0) else None

    labels = {ref: g.get('topic', '') for g in coverage_groups for ref in g.get('itemRefs', [])}
    candidates = []
    if video.get('sourceTimestamps'):
        for line in video['sourceTimestamps']:
            match = re.match(r'^\s*(\d{1,3}:\d{2}(?::\d{2})?)\s*-\s*(.+)$', line)
            if match:
                candidates.append((match[1], match[2]))
    else:
        for i, item in enumerate(video.get('items', [])):
            label = labels.get(f"{video['fingerprint']}:{i}") or item.get('creator_take') or item.get('facts_and_details', '')
            candidates.append((item.get('ts', ''), label))
    result, seen = [], set()
    for ts, label in candidates:
        seconds = seconds_of(ts)
        if seconds is None:
            continue
        label = re.sub(r'【(?:作者观点/推测|作者引用，未独立核实|时间戳待核对)】', '', str(label))
        label = re.sub(r'\s+', ' ', label).strip()
        label = re.split(r'[。\n]', label, maxsplit=1)[0]
        if len(label) > 64:
            label = label[:64] + '…'
        if not label or (seconds, label) in seen:
            continue
        seen.add((seconds, label))
        result.append({'ts': f'{seconds // 60:02d}:{seconds % 60:02d}', 'seconds': seconds,
                       'topic': label, 'url': canonical_url(video['url']) + f'&t={seconds}s'})
    return sorted(result, key=lambda row: row['seconds'])


# 官方标价快照；港币按固定参考汇率估算，不读取账户账单或扣减赠金。
EXTRACTION_PRICING = {
    'model': 'gemini-4-hydrogen',
    'asOf': '2026-12-17',
    'source': 'https://aistudio.google.com/docs/pricing#gemini-4-hydrogen',
    'usdToHkd': 7.8,
    'usdPerMillionTokens': {
        'standard': {'input': 1.5, 'cachedInput': 0.075, 'output': 7.5},
        'flex': {'input': 0.75, 'cachedInput': 0.0375, 'output': 3.75},
    },
}


def estimate_extraction_cost(telemetry):
    """逐调用按实际层级计价，思考Token计入输出；缺失用量不补造。"""
    usd, priced, unpriced = 0.0, 0, 0
    for call in telemetry.get('calls', []):
        usage = call.get('usageMetadata')
        tier = str(call.get('service_tier') or call.get('requested_service_tier') or '').lower()
        rates = EXTRACTION_PRICING['usdPerMillionTokens'].get(tier)
        if MODEL != EXTRACTION_PRICING['model'] or not isinstance(usage, dict) or not rates or usage.get('prompt_token_count') is None:
            unpriced += 1
            continue
        prompt = usage['prompt_token_count']
        cached = min(prompt, usage.get('cached_content_token_count') or 0)
        output = (usage.get('candidates_token_count') or 0) + (usage.get('thoughts_token_count') or 0)
        usd += ((prompt - cached) * rates['input'] + cached * rates['cachedInput'] + output * rates['output']) / 1_000_000
        priced += 1
    hkd = round(usd * EXTRACTION_PRICING['usdToHkd'], 6) if priced else None
    return {
        'estimatedHkd': hkd, 'estimatedUsd': round(usd, 8) if priced else None,
        'currentRunEstimatedHkd': 0.0 if telemetry.get('cacheHit') else hkd,
        'pricedCalls': priced, 'unpricedCalls': unpriced,
        'basis': 'reported_usage_only_before_credits',
    }


def build_extraction_audit(packet, req, audio_seconds):
    # 仅信任采集包；忽略发布请求中的同名审计字段。
    if packet.get('schemaVersion') != 3:
        return None
    chosen = set(req.get('usedFingerprints') or [])
    rows = []
    for v in packet.get('videos', []):
        if chosen and v.get('fingerprint') not in chosen:
            continue
        telemetry = v.get('extractionTelemetry')
        if not isinstance(telemetry, dict):
            raise ValueError('input video is missing extractionTelemetry')
        rows.append({
            'fingerprint': v['fingerprint'], 'channelName': v.get('sourceName', ''),
            'title': v.get('title', ''), 'url': v.get('url', ''),
            'durationSeconds': v.get('durationSeconds', 0), **telemetry,
            'topicNavigation': build_topic_navigation(v, req.get('coverageGroups', [])),
            'costEstimate': estimate_extraction_cost(telemetry),
        })
    seconds = sum(v['durationSeconds'] for v in rows)
    return {
        'sourceMode': 'youtube_only', 'totalVideoSeconds': seconds,
        'inputOrigin': packet.get('inputOrigin', 'native_v3'),
        'sourceSchemaVersion': packet.get('sourceSchemaVersion', 3),
        'contentLimitations': packet.get('contentLimitations', []),
        'costPricing': EXTRACTION_PRICING,
        'compressionRatio': round(seconds / audio_seconds, 2) if audio_seconds else None,
        'totals': {
            'videoCount': len(rows),
            'estimatedHkd': round(sum(v['costEstimate']['estimatedHkd'] or 0 for v in rows), 6) if any(v['costEstimate']['estimatedHkd'] is not None for v in rows) else None,
            'currentRunEstimatedHkd': round(sum(v['costEstimate']['currentRunEstimatedHkd'] or 0 for v in rows), 6) if any(v['costEstimate']['currentRunEstimatedHkd'] is not None for v in rows) else None,
            'unpricedCalls': sum(v['costEstimate']['unpricedCalls'] for v in rows),
            **{label: sum(v.get('tokens', {}).get(key, 0) for v in rows)
               for label, key in (('promptTokens', 'prompt'), ('outputTokens', 'output'),
                                 ('thoughtsTokens', 'thoughts'), ('totalTokens', 'total'))},
            'retryApiCalls': sum(v.get('retryCount', 0) for v in rows),
            'currentRunTotalTokens': sum(v.get('currentRunTokens', {}).get('total', 0) for v in rows),
            'unknownUsageCalls': sum(v.get('unknownUsageCalls', 0) for v in rows),
        }, 'videos': rows,
    }


GAP_SAME_TOPIC_SEC = 0.25
GAP_NEW_TOPIC_SEC = 0.65
GAP_NEW_SECTION_SEC = 1.20


def build_turn_group_map(coverage_groups: list[dict] | None) -> dict[int, set[int]]:
    """Map each dialogue turn index to the set of covered coverageGroup indices it belongs to."""
    turn_groups: dict[int, set[int]] = {}
    for g_idx, group in enumerate(coverage_groups or []):
        if not isinstance(group, dict) or group.get("status") != "covered":
            continue
        for t_idx in group.get("turnIndices") or []:
            if isinstance(t_idx, int):
                turn_groups.setdefault(t_idx, set()).add(g_idx)
    return turn_groups


def compute_turn_gap_seconds(
    dialogue: list[dict],
    idx: int,
    turn_groups: dict[int, set[int]] | None = None,
) -> float:
    """Compute silence gap after turn `idx`: 1.20s across sections, 0.65s across topics, 0.25s within same topic."""
    if idx < 0 or idx >= len(dialogue) - 1:
        return 0.0
    cur_sec = (dialogue[idx].get("section") or "").strip()
    nxt_sec = (dialogue[idx + 1].get("section") or "").strip()
    if cur_sec != nxt_sec:
        return GAP_NEW_SECTION_SEC
    if turn_groups:
        cur_groups = turn_groups.get(idx)
        nxt_groups = turn_groups.get(idx + 1)
        if cur_groups and nxt_groups and (cur_groups & nxt_groups):
            return GAP_SAME_TOPIC_SEC
        if cur_groups or nxt_groups:
            return GAP_NEW_TOPIC_SEC
    return GAP_SAME_TOPIC_SEC


# 并发合成各段对白，计算时间轴并拼接成整期 MP3。
async def synthesize_episode_mp3(
    dialogue: list[dict],
    cast_cfg: dict,
    out_mp3: Path,
    concurrency: int = 5,
    coverage_groups: list[dict] | None = None,
) -> tuple[list[dict], float]:
    import edge_tts

    sem = asyncio.Semaphore(concurrency)
    tmpdir = Path(tempfile.mkdtemp(prefix="roundtable_tts_"))
    try:
        # 按角色声线合成单段对白，失败时最多尝试三次。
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

        # 并发合成各段对白，再按原始对话顺序排列。
        tasks = [synth_one(i, t) for i, t in enumerate(dialogue)]
        results = await asyncio.gather(*tasks)
        results.sort(key=lambda x: x[0])

        # 生成三级静音片段：同议题接力 0.25s、同板块换题 0.65s、跨大板块 1.20s。
        gap_files: dict[float, Path] = {}
        for label, sec in (
            ("same", GAP_SAME_TOPIC_SEC),
            ("topic", GAP_NEW_TOPIC_SEC),
            ("section", GAP_NEW_SECTION_SEC),
        ):
            gap_path = tmpdir / f"gap_{label}.mp3"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", f"{sec:.2f}", "-q:a", "4", str(gap_path),
                ],
                check=True,
                capture_output=True,
            )
            gap_files[sec] = gap_path

        turn_groups = build_turn_group_map(coverage_groups)
        timed_dialogue: list[dict] = []
        cum_sec = 0.0
        concat_lines: list[str] = []

        # 测量每段音频时长，累积起止时间并生成拼接清单。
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
                gap_sec = compute_turn_gap_seconds(dialogue, i, turn_groups)
                concat_lines.append(f"file '{gap_files[gap_sec]}'")
                cum_sec += dur + gap_sec
            else:
                cum_sec += dur

        # 按清单拼接对白与静音，输出整期单声道 MP3。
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


# 按话题首次出现的位置生成章节跳转时间。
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


# 保留最近若干期音频并重建独立分支，返回带提交版本的 CDN 链接。
def publish_to_audio_cdn_branch(
    mp3_path: Path,
    branch: str = "roundtable-audio-cdn",
    repo_slug: str = "aitestforbolin/aitestforbolin-Personal-blog",
    keep_latest: int = 14,
) -> str:
    """Maintain a single-commit squashed orphan branch holding the latest N MP3s
    so jsDelivr serves proper `Content-Type: audio/mpeg` + `Accept-Ranges: bytes`
    without ever bloating `main` Git history."""
    # Temporary repositories do not inherit checkout\'s local authentication header.
    # Let Git use the runner\'s existing GH_TOKEN through the credential helper.
    if os.environ.get("GH_TOKEN"):
        subprocess.run(["gh", "auth", "setup-git"], check=True, capture_output=True)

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


# 将节目配置和最近节目列表转换为可订阅的 RSS。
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


# 将本期使用的素材指纹和已覆盖话题写入去重记录。
def update_dedup_ledger(req: dict, now_iso: str) -> None:
    ledger = load_json(LEDGER_PATH, {"schemaVersion": 1, "seenItems": [], "coveredTopics": []})
    # 读取已使用的素材指纹，防止重复写入去重记录。
    existing_fps = {it.get("fingerprint") for it in ledger.get("seenItems", [])}

    packet = load_request_packet(req)
    video_ids = {v.get("fingerprint"): v.get("videoId") for v in packet.get("videos", [])}
    for fp in req.get("usedFingerprints") or []:
        if fp and fp not in existing_fps:
            ledger.setdefault("seenItems", []).append({
                "fingerprint": fp,
                "videoId": video_ids.get(fp),
                "episodeId": req["episodeId"],
                "seenAt": now_iso,
            })
            existing_fps.add(fp)

    ledger["coveredTopics"] = [t for t in ledger.get("coveredTopics", []) if t.get("episodeId") != req["episodeId"]]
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


# 校验发布请求，合成音频并更新节目详情、索引和订阅源。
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
    packet = load_request_packet(req)
    errs = validate_publish_request(req, cast_cfg)
    # v3 声明或新素材包任一出现，都必须走完整新契约，避免遗漏版本绕过校验。
    is_v3 = req.get("editorialVersion") == "3.0" or packet.get("schemaVersion") == 3
    if is_v3:
        errs.extend(validate_v3_request(req, packet))
        if not errs:
            build_extraction_audit(packet, req, 1)  # TTS 前确认技术审计可联表
    if errs:
        raise SystemExit("Invalid publish_request: " + "; ".join(errs))

    # 仅校验模式输出基本统计后退出，不进行语音合成。
    if args.validate_only:
        total_chars = sum(len(t["text"]) for t in req["dialogue"])
        print(f"VALIDATE_OK episode={req['episodeId']} turns={len(req['dialogue'])} chars={total_chars}")
        return 0

    ep_id = req["episodeId"]
    mp3_filename = f"roundtable-{ep_id}.mp3"
    out_mp3 = args.local_audio_out or (Path(tempfile.gettempdir()) / mp3_filename)
    if out_mp3.is_dir() or out_mp3.suffix.lower() != ".mp3":
        out_mp3 = out_mp3 / mp3_filename

    # 合成完整节目并读取文件大小，供播放和 RSS 使用。
    timed_dialogue, total_sec = asyncio.run(
        synthesize_episode_mp3(
            req["dialogue"],
            cast_cfg,
            out_mp3,
            coverage_groups=req.get("coverageGroups"),
        )
    )
    audio_bytes = out_mp3.stat().st_size

    # 按参数选用测试链接、本地路径或独立音频分支的 CDN 链接。
    if args.audio_url_override:
        audio_url = args.audio_url_override
    elif args.local_audio_out:
        audio_url = f"./audio/{out_mp3.name}"
    else:
        audio_url = publish_to_audio_cdn_branch(out_mp3)

    now_iso = datetime.now(SHANGHAI).isoformat(timespec="seconds")
    chapters = compute_chapters(timed_dialogue)
    total_chars = sum(len(t["text"]) for t in timed_dialogue)

    # 将音频地址、章节、角色和逐段时间轴组装为节目详情。
    episode_full = {
        "schemaVersion": 1,
        "episodeId": ep_id,
        "date": req.get("date") or ep_id[:10],
        "slot": req["slot"],
        "slotLabel": "早间档 07:00" if req["slot"] == "morning" else ("晚间档 17:00" if req["slot"] == "evening" else ("每日内参" if req["slot"] == "daily" else "试播特辑")),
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

    if is_v3:
        episode_full["extractionAudit"] = build_extraction_audit(packet, req, total_sec)
        episode_full["coverageGroups"] = req["coverageGroups"]
        episode_full["editorialVersion"] = "3.0"

    # 按节目编号保存完整详情，供页面加载逐字稿和章节。
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ep_path = ARCHIVE_DIR / f"{ep_id}.json"
    ep_path.write_text(json.dumps(episode_full, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Update master index `data/roundtable.json`
    # 替换同编号节目并更新按发布时间排序的首页索引。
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
    # 根据最新节目索引重建 RSS 订阅源。
    FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    FEED_PATH.write_text(build_rss_xml(podcast_cfg, episodes_sorted), encoding="utf-8")

    # Commit covered topics & fingerprints to dedup ledger
    # 将本期使用的素材和话题记入后续节目去重记录。
    update_dedup_ledger(req, now_iso)

    print(f"PUBLISH_OK episode={ep_id} duration={episode_full['durationLabel']} audio={audio_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


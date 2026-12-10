#!/usr/bin/env python3
# 用途：以 Flash-Lite 时间切片提取作者观点，保存十天缓存和实际 Token 用量。
"""YouTube opinions only; no ranking, external facts, implicit retries or model fallback."""
from __future__ import annotations
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from roundtable_youtube_prompt import OPINION_PROMPT, PROMPT_VERSION

MODEL = "gemini-3.5-flash-lite"
FIELDS = ("outline", "evidence", "timestamps")
SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "extractStatus": {"type": "string", "enum": ["ok", "partial", "failed"]},
    "extractError": {"type": "string"},
    **{k: {"type": "array", "items": {"type": "string"}} for k in FIELDS},
}, "required": ["extractStatus", "extractError", *FIELDS]}


def stamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except (AttributeError, TypeError, ValueError):
        return None


def save_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def empty(status, reason):
    return {"extractStatus": status, "extractError": reason, **{k: [] for k in FIELDS}}


def plan_segments(duration: int):
    if not 0 < duration <= 86400:
        raise ValueError("Invalid finite video duration")
    # Balanced slices avoid a few-second tail; each is at most twenty minutes.
    count = math.ceil(duration / 1200)
    return [(i * duration // count, (i + 1) * duration // count) for i in range(count)]


def validate(value, start, end):
    if not isinstance(value, dict) or set(value) != set(SCHEMA["required"]):
        return False
    status = value["extractStatus"]
    if status not in ("ok", "partial", "failed") or not isinstance(value["extractError"], str):
        return False
    if status == "ok" and (value["extractError"] or not value["outline"] or not value["timestamps"]):
        return False
    if status != "ok" and not value["extractError"]:
        return False
    for field in FIELDS:
        if not isinstance(value[field], list):
            return False
        if status == "failed" and value[field]:
            return False
        for line in value[field]:
            pattern = r"(\d{2,}):([0-5]\d) - .+" if field == "timestamps" else r"\[(\d{2,}):([0-5]\d)\] .+"
            match = re.fullmatch(pattern, line) if isinstance(line, str) else None
            if not match or not start <= int(match[1]) * 60 + int(match[2]) <= end:
                return False
    return status == "failed" or bool(value["outline"])


def merge_segments(records, count):
    usable = [r["extraction"] for r in records if r.get("extraction", {}).get("extractStatus") in ("ok", "partial")]
    if not usable:
        return empty("failed", "没有可用观点切片；不得凭标题补写")
    complete = len(usable) == count and all(x["extractStatus"] == "ok" for x in usable)
    notes = [x["extractError"] for x in usable if x["extractError"]]
    if len(usable) < count:
        notes.append(f"仅 {len(usable)}/{count} 个切片可用，缺失部分不得补写")
    # Mechanical concatenation, preserving the author's wording and video order.
    return {"extractStatus": "ok" if complete else "partial", "extractError": "; ".join(notes),
            **{k: list(dict.fromkeys(line for x in usable for line in x[k])) for k in FIELDS}}


def duration_from_html(page: str) -> int:
    for pattern in (r'"lengthSeconds"\s*:\s*"?(\d+)"?', r'"approxDurationMs"\s*:\s*"?(\d+)"?'):
        match = re.search(pattern, page)
        if match:
            value = int(match[1]) // (1000 if "approxDuration" in pattern else 1)
            if 0 < value <= 86400:
                return value
    match = re.search(r'"duration"\s*:\s*"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"', page)
    if match:
        value = sum(int(n or 0) * unit for n, unit in zip(match.groups(), (3600, 60, 1)))
        if 0 < value <= 86400:
            return value
    raise ValueError("No finite duration in public video metadata")


class YoutubeExtractor:
    def __init__(self, path, now, api_key, fetch_page, *, max_videos=None, deadline=None, sleeper=time.sleep, clock=time.monotonic, generate=None):
        self.path, self.now, self.key, self.fetch_page = path, now, api_key, fetch_page
        self.max_videos, self.deadline = max_videos, deadline
        self.sleep, self.clock, self.generate = sleeper, clock, generate or self._generate
        self.last_end, self.stop_reason = None, ""
        self.stats = {"cacheHits": 0, "newVideosAttempted": 0, "apiCalls": 0, "promptTokens": 0, "outputTokens": 0}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        cutoff = now - timedelta(days=10)
        self.entries = {fp: entry for fp, entry in data.get("entries", {}).items()
                        if isinstance(entry, dict) and (stamp(entry.get("cachedAt")) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff}

    def persist(self):
        save_json(self.path, {"schemaVersion": 1, "retentionDays": 10, "updatedAt": self.now.isoformat(), "entries": self.entries})

    @staticmethod
    def _generate(url, start, end, key):
        from google import genai
        from google.genai import types
        http = types.HttpOptions(timeout=120_000, retry_options=types.HttpRetryOptions(attempts=1))
        config = types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=SCHEMA,
            max_output_tokens=4096, candidate_count=1, automatic_continuation=False,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        part = types.Part(file_data=types.FileData(file_uri=url, mime_type="video/mp4"),
                          video_metadata=types.VideoMetadata(start_offset=f"{start}s", end_offset=f"{end}s"))
        scope = f"\n本次范围 {start // 60:02d}:{start % 60:02d} 至 {end // 60:02d}:{end % 60:02d}，时间戳必须是原视频绝对时间。"
        with genai.Client(api_key=key, http_options=http) as client:
            response = client.models.generate_content(model=MODEL, contents=[types.Content(role="user", parts=[part, types.Part.from_text(text=OPINION_PROMPT + scope)])], config=config)
        reasons = [str(getattr(c.finish_reason, "value", c.finish_reason)) for c in response.candidates or []]
        usage = response.usage_metadata.model_dump(mode="json") if response.usage_metadata else {}
        try:
            value = json.loads(response.text or "") if reasons == ["STOP"] else None
        except (ValueError, TypeError):
            value = None
        return value, usage

    def extract(self, item):
        fp = item["fingerprint"]
        cached = self.entries.get(fp, {})
        version_matches = cached.get("model") == MODEL and cached.get("promptVersion") == PROMPT_VERSION
        if version_matches and cached.get("extractStatus") in ("ok", "partial") and cached.get("outline"):
            self.stats["cacheHits"] += 1
            return {k: cached[k] for k in SCHEMA["required"]} | {"cacheHit": True}
        if self.deadline is not None and self.clock() + 120 >= self.deadline:
            self.stop_reason = self.stop_reason or "达到本次运行时间预算；已有切片已缓存"
        reason = self.stop_reason or ("GEMINI_API_KEY 未配置" if not self.key else "")
        if self.max_videos is not None and self.stats["newVideosAttempted"] >= self.max_videos:
            reason = reason or "达到本次手动指定的视频上限"
        if reason:
            return empty("skipped", reason)
        self.stats["newVideosAttempted"] += 1
        try:
            duration = duration_from_html(self.fetch_page(item["url"]))
        except Exception:
            value = empty("failed", "公开页面未提供可读取的有限时长；未调用 Gemini")
            self.entries[fp] = dict(value, model=MODEL, promptVersion=PROMPT_VERSION, cachedAt=self.now.isoformat())
            self.persist()
            return value
        windows = plan_segments(duration)
        records = []
        # A failed previous run can resume already successful slices, with exact model/prompt/duration identity.
        prior = cached.get("segments", []) if version_matches and cached.get("durationSeconds") == duration else []
        previous = {(r.get("start"), r.get("end")): r for r in prior if isinstance(r, dict)}
        entry = {"model": MODEL, "promptVersion": PROMPT_VERSION, "cachedAt": self.now.isoformat(),
                 "durationSeconds": duration, "segments": records}
        self.entries[fp] = entry
        for start, end in windows:
            old = previous.get((start, end), {})
            if validate(old.get("extraction"), start, end) and old["extraction"]["extractStatus"] in ("ok", "partial"):
                records.append(old)
                continue
            wait = max(0, 65 - (self.clock() - self.last_end)) if self.last_end is not None else 0
            if self.deadline is not None and self.clock() + wait + 120 >= self.deadline:
                self.stop_reason = "达到本次运行时间预算；已有切片已缓存"
                break
            if wait:
                self.sleep(wait)
            record = {"start": start, "end": end}
            self.stats["apiCalls"] += 1
            try:
                value, usage = self.generate(item["url"], start, end, self.key)
                record["usageMetadata"] = usage
                self.stats["promptTokens"] += usage.get("prompt_token_count") or 0
                self.stats["outputTokens"] += usage.get("candidates_token_count") or 0
                if not validate(value, start, end):
                    raise ValueError("Extraction schema or timestamp validation failed")
                record["extraction"] = value
            except Exception as exc:
                code = getattr(exc, "code", None)
                record["errorType"] = type(exc).__name__
                record["httpStatus"] = code if isinstance(code, int) else None
                if code in (401, 403, 429, 503):
                    self.stop_reason = f"API 返回 {code}；本次不重试、不再发起新请求"
            finally:
                self.last_end = self.clock()
                records.append(record)
                entry.update(merge_segments(records, len(windows)))
                self.persist()
            if self.stop_reason:
                break
        entry.update(merge_segments(records, len(windows)))
        if self.stop_reason and entry["extractStatus"] != "ok":
            entry["extractError"] += "; " + self.stop_reason
        self.persist()
        return {k: entry[k] for k in SCHEMA["required"]} | {"cacheHit": False, "durationSeconds": duration}

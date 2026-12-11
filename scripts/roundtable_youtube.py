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
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
MIN_VIDEO_SECONDS = 900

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


def validation_errors(value, start, end):
    """Explain contract failures without interpreting or rewriting extracted claims."""
    if not isinstance(value, dict):
        return ["response is not a JSON object"]
    errors = []
    if set(value) != set(SCHEMA["required"]):
        errors.append("response fields do not match extraction contract")
    status = value.get("extractStatus")
    if status not in ("ok", "partial", "failed"):
        errors.append("invalid extractStatus")
    if not isinstance(value.get("extractError"), str):
        errors.append("extractError must be a string")
    if status == "ok" and (value.get("extractError") or not value.get("outline") or not value.get("timestamps")):
        errors.append("ok requires outline, timestamps and empty extractError")
    if status in ("partial", "failed") and not value.get("extractError"):
        errors.append("partial/failed requires extractError")
    for field in FIELDS:
        lines = value.get(field)
        if not isinstance(lines, list):
            errors.append(f"{field} must be an array")
            continue
        if status == "failed" and lines:
            errors.append(f"failed response contains {field}")
        for index, line in enumerate(lines):
            pattern = r"(\d{2,}):([0-5]\d) - .+" if field == "timestamps" else r"\[(\d{2,}):([0-5]\d)\] .+"
            match = re.fullmatch(pattern, line) if isinstance(line, str) else None
            if not match:
                errors.append(f"{field}[{index}] has no valid timestamp prefix")
            elif not start <= int(match[1]) * 60 + int(match[2]) <= end:
                errors.append(f"{field}[{index}] timestamp is outside slice {start}..{end}")
    if status != "failed" and not value.get("outline"):
        errors.append("usable response requires outline")
    return errors


def validate(value, start, end):
    return not validation_errors(value, start, end)


def merge_segments(records, count):
    usable = [r["extraction"] for r in records if r.get("extraction", {}).get("extractStatus") in ("ok", "partial")]
    failure_notes = [f"{r['start']}..{r['end']}: {', '.join(r.get('validationErrors', [])[:3])}" for r in records if r.get("validationErrors")]
    if not usable:
        return empty("failed", "没有可用观点切片；不得凭标题补写" + ("; " + "; ".join(failure_notes) if failure_notes else ""))
    complete = len(usable) == count and all(x["extractStatus"] == "ok" for x in usable)
    notes = [x["extractError"] for x in usable if x["extractError"]]
    if len(usable) < count:
        notes.append(f"仅 {len(usable)}/{count} 个切片可用，缺失部分不得补写")
    notes.extend(failure_notes)
    # Mechanical concatenation, preserving the author's wording and video order.
    return {"extractStatus": "ok" if complete else "partial", "extractError": "; ".join(notes),
            **{k: list(dict.fromkeys(line for x in usable for line in x[k])) for k in FIELDS}}


class DurationMetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == "meta" and attrs.get("itemprop") == "duration":
            self.values.append(attrs.get("content", ""))


def iso_duration(value):
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value)
    if match:
        seconds = sum(int(n or 0) * unit for n, unit in zip(match.groups(), (3600, 60, 1)))
        if 0 < seconds <= 86400:
            return seconds
    raise ValueError("Invalid finite ISO duration")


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
    parser = DurationMetaParser()
    parser.feed(page)
    for value in parser.values:
        try:
            return iso_duration(value)
        except ValueError:
            pass
    raise ValueError("No finite duration in public video metadata")


class YoutubeExtractor:
    def __init__(self, path, now, api_key, fetch_page, *, max_videos=6, deadline=None, retry_failed=False, retry_video_ids=None, sleeper=time.sleep, clock=time.monotonic, generate=None):
        if not isinstance(max_videos, int) or max_videos < 0:
            raise ValueError("Daily video limit must be a nonnegative integer")
        self.path, self.now, self.key, self.fetch_page = path, now, api_key, fetch_page
        self.max_videos, self.deadline = max_videos, deadline
        self.retry_failed = retry_failed
        self.retry_video_ids = set(retry_video_ids or [])
        self.sleep, self.clock, self.generate = sleeper, clock, generate or self._generate
        self.started = self.clock()
        self.last_end, self.stop_reason = None, ""
        self.stats = {"cacheHits": 0, "newVideosAttempted": 0, "apiCalls": 0, "promptTokens": 0, "outputTokens": 0, "manualRetryVideos": 0, "retryApiCalls": 0}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        cutoff = now - timedelta(days=10)
        self.entries = {fp: entry for fp, entry in data.get("entries", {}).items()
                        if isinstance(entry, dict) and (stamp(entry.get("cachedAt")) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff}
        self.daily_usage = {day: usage for day, usage in data.get("dailyUsage", {}).items()
                            if cutoff.astimezone(SHANGHAI).date().isoformat() <= day <= now.astimezone(SHANGHAI).date().isoformat()}
        self.last_request_finished_at = stamp(data.get("lastRequestFinishedAt"))
        self.last_request_started_at = stamp(data.get("lastRequestStartedAt"))

    def current_time(self):
        return self.now + timedelta(seconds=self.clock() - self.started)

    def today_usage(self):
        day = self.current_time().astimezone(SHANGHAI).date().isoformat()
        return self.daily_usage.setdefault(day, {"videoFingerprints": [], "requestsIssued": 0, "promptTokens": 0, "outputTokens": 0})

    def usage_summary(self):
        usage = self.today_usage()
        return {"date": self.current_time().astimezone(SHANGHAI).date().isoformat(),
                "limit": self.max_videos, "videosUsed": len(usage["videoFingerprints"]),
                "requestsIssued": usage["requestsIssued"], "promptTokens": usage["promptTokens"], "outputTokens": usage["outputTokens"]}

    def persist(self):
        save_json(self.path, {"schemaVersion": 2, "retentionDays": 10, "updatedAt": self.current_time().isoformat(),
                             "entries": self.entries, "dailyUsage": self.daily_usage,
                             "lastRequestStartedAt": self.last_request_started_at.isoformat() if self.last_request_started_at else None,
                             "lastRequestFinishedAt": self.last_request_finished_at.isoformat() if self.last_request_finished_at else None})

    def inspect_duration(self, item):
        """No API calls or cache writes; safe to inspect public pages concurrently."""
        result = dict(item)
        if result.get("metadataState") in ("live", "upcoming"):
            result.pop("durationSeconds", None)
            return result
        cached = self.entries.get(item["fingerprint"], {})
        duration = item.get("durationSeconds") or cached.get("durationSeconds")
        if isinstance(duration, int) and 0 < duration <= 86400:
            result["durationSeconds"] = duration
            result["metadataState"] = "ready"
            return result
        video_id = parse_qs(urlsplit(item["url"]).query).get("v", [""])[0]
        urls = [("watch", item["url"])]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            urls.append(("embed", f"https://www.youtube.com/embed/{video_id}"))
        attempts = []
        for source, url in urls:
            diagnostic = {"source": source}
            try:
                page = self.fetch_page(url)
                diagnostic["pageChars"] = len(page)
                diagnostic["durationMetaPresent"] = bool(re.search(r'itemprop=["\']duration', page))
                result["durationSeconds"] = duration_from_html(page)
                result["durationSource"] = source
                result["metadataState"] = "ready"
                return result
            except Exception as exc:
                diagnostic["errorType"] = type(exc).__name__
                code = getattr(exc, "code", None)
                diagnostic["httpStatus"] = code if isinstance(code, int) else None
                attempts.append(diagnostic)
        result["metadataError"] = "暂未取得可用的有限时长；保留待重查，不调用 Gemini"
        result["metadataState"] = result.get("metadataState", "duration_pending")
        result["metadataDiagnostics"] = attempts
        return result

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
        debug = {"finishReasons": reasons}
        try:
            value = json.loads(response.text or "") if reasons == ["STOP"] else None
        except (ValueError, TypeError) as exc:
            value = None
            debug["jsonErrorType"] = type(exc).__name__
        if value is None:
            debug["rawResponseText"] = response.text or ""
        return value, usage, debug

    def extract(self, item):
        fp = item["fingerprint"]
        cached = self.entries.get(fp, {})
        item = item if "durationSeconds" in item or "metadataError" in item else self.inspect_duration(item)
        metadata_state = item.get("metadataState")
        if metadata_state in ("live", "upcoming") or (metadata_state in ("processing", "duration_pending", "unavailable") and not item.get("durationSeconds")):
            reasons = {"live": "直播尚未结束，等待结束后下次运行复查", "upcoming": "直播或首映尚未开始，等待结束后下次运行复查",
                       "processing": "直播已结束但有限时长尚未就绪，后续运行重新检查", "duration_pending": "本次重查后时长仍未就绪，后续运行重新检查",
                       "unavailable": "官方接口暂未提供此视频的可用时长，后续运行重新检查"}
            saved = self.entries.setdefault(fp, {})
            saved.update(metadataState=metadata_state, cachedAt=self.current_time().isoformat())
            if metadata_state in ("live", "upcoming"):
                saved.pop("durationSeconds", None)
            self.persist()
            return empty("skipped", reasons[metadata_state]) | {"metadataRetryable": True}
        if item.get("metadataError"):
            value = empty("failed", item["metadataError"])
            self.entries[fp] = dict(value, model=MODEL, promptVersion=PROMPT_VERSION, cachedAt=self.current_time().isoformat())
            self.persist()
            return value
        duration = item["durationSeconds"]
        if duration <= MIN_VIDEO_SECONDS:
            return empty("skipped", "时长不超过15分钟（900秒），按短视频规则排除")
        version_matches = cached.get("model") == MODEL and cached.get("promptVersion") == PROMPT_VERSION
        video_id = parse_qs(urlsplit(item["url"]).query).get("v", [""])[0]
        retry_selected = self.retry_failed and (not self.retry_video_ids or video_id in self.retry_video_ids)
        # 成功缓存始终复用；只有显式手动重试才重新处理 partial 中缺失的切片。
        if version_matches and cached.get("extractStatus") in ("ok", "partial") and cached.get("outline") and not (retry_selected and cached.get("extractStatus") == "partial"):
            self.stats["cacheHits"] += 1
            return {k: cached[k] for k in SCHEMA["required"]} | {"cacheHit": True, "durationSeconds": duration}
        if self.retry_failed and self.retry_video_ids and not retry_selected:
            return empty("skipped", "本次手动调试只处理指定视频；未调用模型")
        if self.deadline is not None and self.clock() + 120 >= self.deadline:
            self.stop_reason = self.stop_reason or "达到本次运行时间预算；已有切片已缓存"
        reason = self.stop_reason or ("GEMINI_API_KEY 未配置" if not self.key else "")
        usage = self.today_usage()
        if self.max_videos == 0:
            reason = reason or "本次为仅发现模式，未调用 Gemini"
        elif fp not in usage["videoFingerprints"] and len(usage["videoFingerprints"]) >= self.max_videos:
            reason = reason or "达到北京时间当日新视频提炼上限"
        elif fp in usage["videoFingerprints"] and cached.get("extractStatus") == "failed" and not retry_selected:
            reason = reason or "此视频当天已尝试失败；不自动重复调用"
        if reason:
            return empty("skipped", reason)
        windows = plan_segments(duration)
        records = []
        prior = cached.get("segments", []) if version_matches and cached.get("durationSeconds") == duration else []
        previous = {(r.get("start"), r.get("end")): r for r in prior if isinstance(r, dict)}
        entry = {"model": MODEL, "promptVersion": PROMPT_VERSION, "cachedAt": self.current_time().isoformat(),
                 "durationSeconds": duration, "segments": records}
        retrying_cached = retry_selected and version_matches and cached.get("extractStatus") in ("failed", "partial")
        if retrying_cached:
            entry["retryOfCachedAt"] = cached.get("cachedAt")
        self.entries[fp] = entry
        retry_counted = False
        for start, end in windows:
            old = previous.get((start, end), {})
            if validate(old.get("extraction"), start, end) and old["extraction"]["extractStatus"] in ("ok", "partial"):
                records.append(old)
                continue
            prior_call = self.last_request_finished_at or self.last_request_started_at
            wait = max(0, 65 - (self.current_time() - prior_call).total_seconds()) if prior_call else 0
            if self.last_end is not None:
                wait = max(wait, 65 - (self.clock() - self.last_end))
            if self.deadline is not None and self.clock() + wait + 120 >= self.deadline:
                self.stop_reason = "达到本次运行时间预算；已有切片已缓存"
                break
            if wait:
                self.sleep(wait)
            # Reserve BEFORE issuing a request, so errors still consume a daily video slot.
            usage = self.today_usage()
            if fp not in usage["videoFingerprints"]:
                if len(usage["videoFingerprints"]) >= self.max_videos:
                    break
                usage["videoFingerprints"].append(fp)
                self.stats["newVideosAttempted"] += 1
            if retrying_cached:
                self.stats["retryApiCalls"] += 1
                if not retry_counted:
                    self.stats["manualRetryVideos"] += 1
                    retry_counted = True
            usage["requestsIssued"] += 1
            self.stats["apiCalls"] += 1
            self.last_request_started_at = self.current_time()
            self.persist()
            record = {"start": start, "end": end}
            try:
                result = self.generate(item["url"], start, end, self.key)
                value, tokens = result[:2]
                if len(result) > 2:
                    record.update(result[2])
                record["usageMetadata"] = tokens
                input_tokens, output_tokens = tokens.get("prompt_token_count") or 0, tokens.get("candidates_token_count") or 0
                self.stats["promptTokens"] += input_tokens
                self.stats["outputTokens"] += output_tokens
                usage["promptTokens"] += input_tokens
                usage["outputTokens"] += output_tokens
                errors = validation_errors(value, start, end)
                if errors:
                    record["validationErrors"] = errors
                    record["rawExtraction"] = value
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
                self.last_request_finished_at = self.current_time()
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

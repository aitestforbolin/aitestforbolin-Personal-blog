#!/usr/bin/env python3
# 用途：整条提取 YouTube 作者观点，记录 Flex/Standard 调用、Token 与每日额度。
"""Full-video opinion extraction; bounded retries and a ten-day durable cache."""
from __future__ import annotations

# 1. 依赖与输出契约配置：引入标准库与提示词，锁定上海时区、15分钟短视频阈值、gemini-helium 模型及严格 JSON 结构。
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from roundtable_youtube_prompt import OPINION_PROMPT, PROMPT_VERSION

SHANGHAI = ZoneInfo('Asia/Shanghai')
MIN_VIDEO_SECONDS = 900
MODEL = 'gemini-helium'
FIELDS = ('items',)
ITEM_FIELDS = ('ts', 'scope', 'facts_and_details', 'creator_take')
VALID_SCOPES = ('china', 'overseas')
SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'extractStatus': {'type': 'string', 'enum': ['ok', 'failed']},
        'extractError': {'type': 'string'},
        'items': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False,
            'properties': {
                'ts': {'type': 'string'},
                'scope': {'type': 'string', 'enum': list(VALID_SCOPES)},
                'facts_and_details': {'type': 'string'},
                'creator_take': {'type': 'string'},
            }, 'required': list(ITEM_FIELDS),
        }},
    }, 'required': ['extractStatus', 'extractError', 'items'],
}


# 2. 基础工具与链接/分段清洗：解析时间戳、原子写入 JSON、清洗标准 YouTube 链接，并将 150 分钟内视频设为整条不分段。
def stamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else None
    except (AttributeError, TypeError, ValueError):
        return None


def save_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def empty(status, reason):
    return {'extractStatus': status, 'extractError': reason, **{k: [] for k in FIELDS}}


def canonical_url(url):
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    if host in ('youtu.be', 'www.youtu.be'):
        video_id = parsed.path.strip('/').split('/')[0]
    elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
        video_id = parse_qs(parsed.query).get('v', [''])[0]
        if not video_id and parsed.path.startswith(('/shorts/', '/embed/', '/live/')):
            video_id = parsed.path.split('/')[2]
    else:
        raise ValueError('Unsupported YouTube host')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise ValueError('Invalid YouTube video ID')
    return f'https://www.youtube.com/watch?v={video_id}'


def iso_duration(value):
    match = re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', value)
    if match:
        seconds = sum(int(n or 0) * unit for n, unit in zip(match.groups(), (3600, 60, 1)))
        if 0 < seconds <= 86400:
            return seconds
    raise ValueError('Invalid finite ISO duration')


def plan_segments(duration):
    if not isinstance(duration, int) or not 0 < duration <= 86400:
        raise ValueError('Invalid finite video duration')
    return [(0, duration)] if duration <= 9000 else [(0, duration // 2), (duration // 2, duration)]


# 3. 输出校验与时间戳容错：结构错误仍阻断；时间格式先规范，缺失或越界留空定位，保留正文且不补造时间。
def normalize_timestamps(value, start, end):
    if not isinstance(value, dict) or not isinstance(value.get('items'), list):
        return value, []
    normalized = dict(value)
    normalized['items'] = []
    warnings = []
    for i, row in enumerate(value['items']):
        if not isinstance(row, dict):
            normalized['items'].append(row)
            continue
        row = dict(row)
        raw = row.get('ts', '')
        parts = re.fullmatch(r'\s*[\[【(（]?\s*(\d{1,3})[:：](\d{2})(?:[:：](\d{2}))?\s*[\]】)）]?\s*', str(raw))
        sec = None
        if parts and int(parts[2]) < 60 and (parts[3] is None or int(parts[3]) < 60):
            sec = int(parts[1]) * (3600 if parts[3] else 60) + int(parts[2]) * (60 if parts[3] else 1) + int(parts[3] or 0)
        if sec is not None and start <= sec <= end:
            row['ts'] = f'{sec // 60:02d}:{sec % 60:02d}'
        else:
            row['ts'] = ''  # 保留内容，不伪造导航时间，也不向正文插入标签。
            warnings.append(f'items[{i}] invalid timestamp; navigation omitted')
        normalized['items'].append(row)
    return normalized, warnings


def validation_errors(value, start, end):
    if not isinstance(value, dict):
        return ['response is not a JSON object']
    errors = []
    if set(value) != set(SCHEMA['required']):
        errors.append('response fields do not match extraction contract')
    status = value.get('extractStatus')
    if status not in ('ok', 'failed') or not isinstance(value.get('extractError'), str):
        errors.append('invalid status or error')
    rows = value.get('items')
    if not isinstance(rows, list):
        return errors + ['items must be an array']
    if status == 'ok' and (not rows or value.get('extractError')):
        errors.append('ok requires items and empty extractError')
    if status == 'failed' and (rows or not value.get('extractError')):
        errors.append('failed requires error and empty items')
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != set(ITEM_FIELDS):
            errors.append(f'items[{i}] invalid fields')
            continue
        if not all(isinstance(row[k], str) for k in ITEM_FIELDS):
            errors.append(f'items[{i}] fields must be strings')
        if row['scope'] not in VALID_SCOPES:
            errors.append(f'items[{i}] invalid scope')
        if not str(row['facts_and_details']).strip():
            errors.append(f'items[{i}] missing facts_and_details')
    return errors


def extraction_telemetry(calls, cache_hit=False):
    # Token 累计所有实际尝试，包括返回了用量的失败或媒体回退；缓存另标本次零调用。
    successful = [c for c in calls if c.get('extractOk') or c.get('extraction', {}).get('extractStatus') == 'ok']
    final = successful[-1] if successful else (calls[-1] if calls else {})
    def count(key):
        return sum((c.get('usageMetadata') or {}).get(key) or c.get(key) or 0 for c in calls)
    tokens = {label: count(key) for label, key in (
        ('prompt', 'prompt_token_count'), ('output', 'candidates_token_count'),
        ('thoughts', 'thoughts_token_count'), ('total', 'total_token_count'))}
    return {
        'modeUsed': {'audio_only': 'audio', 'low_fps': 'video'}.get(final.get('mode_used'), final.get('mode_used')),
        'serviceTier': final.get('service_tier'), 'requestedTier': (calls[0].get('requested_service_tier') if calls else None) or 'standard',
        'retryCount': max(0, len(calls) - len(successful)), 'cacheHit': cache_hit,
        'tokens': tokens, 'currentRunTokens': {k: 0 if cache_hit else v for k, v in tokens.items()},
        'currentRunApiCalls': 0 if cache_hit else len(calls),
        'unknownUsageCalls': sum(not c.get('usageReported') for c in calls),
        'thinkingLevel': final.get('thinkingLevel'),
        'calls': [{k: c.get(k) for k in ('start', 'end', 'requested_mode', 'mode_used',
                  'requested_service_tier', 'service_tier', 'thinkingLevel', 'retry', 'httpStatus',
                  'usageMetadata', 'usageReported', 'fallbackReason', 'errorType')} for c in calls],
    }


def validate(value, start, end):
    return not validation_errors(value, start, end)


def metadata_deferred(item):
    state = item.get('metadataState')
    if state in ('live', 'upcoming'):
        return '直播中或尚未开始，等待后续运行复查'
    if not item.get('liveStreamingDetails', {}).get('actualEndTime') or item.get('liveBroadcastContent') == 'live':
        return '不是已完结直播回放或 actualEndTime 尚未就绪，等待后续运行复查'
    if state != 'ready' or not isinstance(item.get('durationSeconds'), int) or item['durationSeconds'] <= 0:
        return item.get('metadataError') or '官方元数据暂无有限时长，等待后续运行补录'
    return ''


def layer_unavailable(exc, mode):
    # 只识别当前媒体层明确不支持或无字幕，不吞掉认证/限流/链接错误。
    text = str(exc).lower()
    eligible = isinstance(exc, (TypeError, ValueError)) or getattr(exc, 'code', None) in (400, 404, 422)
    if not eligible:
        return False
    layer_error = any(word in text for word in ('content_layers', 'contentlayers', 'content layer', 'audio layer', 'transcript layer'))
    no_transcript = mode == 'transcript' and any(
        word in text
        for word in (
            'no transcript',
            'no caption',
            'no subtitle',
            'transcript unavailable',
            'transcript not available',
            'transcript is not available',
            'transcript is unavailable',
            'captions unavailable',
            'subtitles unavailable',
            'subtitles are not available',
            '无字幕',
            '没有字幕',
            '字幕不可用',
            '未提供字幕',
        )
    )
    return layer_error or no_transcript


# 4. 提取器初始化与 10 天缓存管理：加载并清理 10 天内的提炼缓存与每日调用统计，提供当日额度汇总和缓存持久化。
class YoutubeExtractor:
    def __init__(self, path, now, api_key, fetch_page=None, *, max_videos=6, retry_failed=False, retry_video_ids=None, sleeper=time.sleep, clock=time.monotonic, generate=None, max_seconds=None):
        if not isinstance(max_videos, int) or not 0 <= max_videos <= 8:
            raise ValueError('Daily video limit must be 0..8')
        self.path, self.now, self.key = path, now, api_key
        self.max_videos, self.retry_failed = max_videos, retry_failed
        self.retry_video_ids = set(retry_video_ids or [])
        self.sleep, self.clock, self.generate = sleeper, clock, generate or self._generate
        self.started = self.clock()
        self.max_seconds = int(os.getenv('ROUNDTABLE_MAX_SECONDS', '1200')) if max_seconds is None else max_seconds
        self.last_end, self.stop_reason = None, ''
        self.unsupported_layers = set()
        self.stats = {
            'cacheHits': 0,
            'newVideosAttempted': 0,
            'apiCalls': 0,
            'promptTokens': 0,
            'outputTokens': 0,
            'thoughtsTokens': 0,
            'total_token_count': 0,
            'manualRetryVideos': 0,
            'retryApiCalls': 0,
            'service_tier': {},
            'mode_used': {},
            'unknownUsageCalls': 0,
            'calls': [],
        }
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            data = {}
        cutoff = now - timedelta(days=3)
        self.entries = {
            fp: entry
            for fp, entry in data.get('entries', {}).items()
            if isinstance(entry, dict) and (stamp(entry.get('cachedAt')) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff
        }
        self.daily_usage = {
            day: usage
            for day, usage in data.get('dailyUsage', {}).items()
            if cutoff.astimezone(SHANGHAI).date().isoformat() <= day <= now.astimezone(SHANGHAI).date().isoformat()
        }

    def current_time(self):
        return self.now + timedelta(seconds=self.clock() - self.started)

    def today_usage(self):
        day = self.current_time().astimezone(SHANGHAI).date().isoformat()
        return self.daily_usage.setdefault(day, {'videoFingerprints': [], 'requestsIssued': 0, 'promptTokens': 0, 'outputTokens': 0, 'total_token_count': 0})

    def usage_summary(self):
        usage = self.today_usage()
        return {
            'date': self.current_time().astimezone(SHANGHAI).date().isoformat(),
            'limit': self.max_videos,
            'videosUsed': len(usage['videoFingerprints']),
            **{k: usage.get(k, 0) for k in ('requestsIssued', 'promptTokens', 'outputTokens', 'total_token_count')},
        }

    def persist(self):
        clean_entries = {}
        for fp, entry in self.entries.items():
            if not isinstance(entry, dict):
                continue
            clean_calls = [
                {k: v for k, v in call.items() if k not in ('extraction', 'rawExtraction')}
                for call in entry.get('calls', [])
                if isinstance(call, dict)
            ]
            clean_entries[fp] = {**entry, 'calls': clean_calls}
        save_json(self.path, {'schemaVersion': 3, 'retentionDays': 3, 'updatedAt': self.current_time().isoformat(), 'entries': clean_entries, 'dailyUsage': self.daily_usage})

    # 5. Gemini 底层单次调用：以 180 秒超时调用 gemini-helium，默认配置 Standard 层级、LOW 思考深度及字幕/音频/低帧率元数据。
    @staticmethod
    def _generate(url, start, end, key, *, mode, tier, clipped, thinking_level="LOW", timeout_ms=180_000):
        from google import genai
        from google.genai import types

        http = types.HttpOptions(timeout=max(10_000, int(timeout_ms)), retry_options=types.HttpRetryOptions(attempts=1))
        config = types.GenerateContentConfig(
            response_mime_type='application/json',
            response_json_schema=SCHEMA,
            max_output_tokens=16384,
            candidate_count=1,
            automatic_continuation=False,
            service_tier=tier,
            thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            media_resolution='MEDIA_RESOLUTION_LOW' if mode == 'low_fps' else None,
        )
        meta = {'content_layers': ['TRANSCRIPT' if mode == 'transcript' else 'AUDIO']} if mode != 'low_fps' else {'fps': 0.1}
        if clipped:
            meta.update(start_offset=f'{start}s', end_offset=f'{end}s')
        part = types.Part(file_data=types.FileData(file_uri=canonical_url(url)), video_metadata=types.VideoMetadata(**meta))
        scope = f'\n范围 {start // 60:02d}:{start % 60:02d} 至 {end // 60:02d}:{end % 60:02d}，时间戳必须是原视频绝对时间；覆盖开头、中段和结尾。'
        with genai.Client(api_key=key, http_options=http) as client:
            response = client.models.generate_content(
                model=MODEL,
                contents=[types.Content(role='user', parts=[part, types.Part.from_text(text=OPINION_PROMPT + scope)])],
                config=config,
            )
        reasons = [str(getattr(c.finish_reason, 'value', c.finish_reason)) for c in response.candidates or []]
        usage = response.usage_metadata.model_dump(mode='json') if response.usage_metadata else {}
        debug = {'finishReasons': reasons}
        try:
            value = json.loads(response.text or '') if reasons == ['STOP'] else None
        except (ValueError, TypeError) as exc:
            value = None
            debug['jsonErrorType'] = type(exc).__name__
        if value is None:
            debug['rawResponseText'] = response.text or ''
        return value, usage, debug

    # 6. 自动降级与拥堵重试循环：按“字幕 → 纯音频 → 低帧率”顺序自动回退，遇到 429/503 退避重试 2 次并最终切回 Standard 兜底。
    def request(self, item, start, end, *, clipped):
        # 无字幕是视频自身状态，不能让一个无字幕视频永久关闭后续视频的字幕尝试。
        from google.genai import types

        modes = ['transcript', 'audio_only', 'low_fps']

        def supported(candidate):
            if candidate in self.unsupported_layers:
                return False
            if candidate == 'low_fps':
                return True
            layer = 'TRANSCRIPT' if candidate == 'transcript' else 'AUDIO'
            try:
                if 'content_layers' not in types.VideoMetadata.model_fields:
                    raise TypeError('content_layers unavailable')
                types.VideoMetadata(content_layers=[layer])
                return True
            except (TypeError, ValueError, AttributeError):
                self.unsupported_layers.add(candidate)
                return False

        mode_index = 0

        def next_mode():
            nonlocal mode_index
            while mode_index < len(modes):
                candidate = modes[mode_index]
                mode_index += 1
                if supported(candidate):
                    return candidate
            raise RuntimeError('No video reading mode available')

        mode = next_mode()
        retry = 0
        while True:
            tier = 'standard'
            record = {
                'start': start,
                'end': end,
                'requested_mode': mode,
                'mode_used': None,
                'requested_service_tier': tier,
                'service_tier': None,
                'total_token_count': None,
                'retry': retry,
                'thinkingLevel': 'LOW',
            }
            usage = self.today_usage()
            usage['requestsIssued'] += 1
            self.stats['apiCalls'] += 1
            if retry:
                self.stats['retryApiCalls'] += 1
            self.stats['calls'].append(record)
            self.entries[item['fingerprint']]['calls'].append(record)
            # 在发出 HTTP 前持久化每日占位和请求计数，失败也不能重置额度。
            self.persist()
            try:
                remaining_s = self.max_seconds - (self.clock() - self.started) if self.max_seconds else 180
                if self.max_seconds and remaining_s <= 10:
                    self.stop_reason = f'已达到总耗时上限（{self.max_seconds}秒），停止后续调用以预留写稿窗口'
                    return empty('failed', self.stop_reason)
                gen_kwargs = dict(mode=mode, tier=tier, clipped=clipped, thinking_level="LOW")
                if self.generate == self._generate:
                    gen_kwargs['timeout_ms'] = min(180_000, max(10_000, int(remaining_s * 1000)))
                value, tokens, debug = self.generate(item['url'], start, end, self.key, **gen_kwargs)
                record.update(debug, usageMetadata=tokens, usageReported=True)
                actual_tier = tokens.get('service_tier')
                record['service_tier'] = getattr(actual_tier, 'value', actual_tier) or tier
                record['service_tier_source'] = 'response' if actual_tier else 'request (response omitted tier)'
                for source, target in (('prompt_token_count', 'promptTokens'), ('candidates_token_count', 'outputTokens'), ('thoughts_token_count', 'thoughtsTokens'), ('total_token_count', 'total_token_count')):
                    count = tokens.get(source) or 0
                    record[source] = count
                    self.stats[target] = self.stats.get(target, 0) + count
                    usage[target] = usage.get(target, 0) + count
                if mode != 'low_fps' and (tokens.get('prompt_token_count') or 0) < 1000:
                    record['fallbackReason'] = mode + '_prompt_tokens_below_1000'
                    mode = next_mode()
                    continue
                value, timestamp_warnings = normalize_timestamps(value, start, end)
                if timestamp_warnings:
                    record['timestampWarnings'] = timestamp_warnings
                errors = validation_errors(value, start, end)
                if mode == 'transcript' and isinstance(value, dict) and value.get('extractStatus') == 'failed' and layer_unavailable(ValueError(value.get('extractError', '')), mode):
                    record['fallbackReason'] = 'transcript_unavailable'
                    mode = next_mode()
                    continue
                record['mode_used'] = mode
                for field in ('service_tier', 'mode_used'):
                    label = record[field]
                    self.stats[field][label] = self.stats[field].get(label, 0) + 1
                if errors:
                    record['validationErrors'] = errors
                    raise ValueError('输出校验失败: ' + '; '.join(errors[:3]))
                record['extractOk'] = True
                return value
            except Exception as exc:
                code = getattr(exc, 'code', None)
                record.update(errorType=type(exc).__name__, httpStatus=code if isinstance(code, int) else None)
                if not record.get('usageReported'):
                    self.stats['unknownUsageCalls'] += 1
                if mode != 'low_fps' and layer_unavailable(exc, mode):
                    record['fallbackReason'] = mode + '_layer_unavailable'
                    mode = next_mode()
                    continue
                is_timeout = isinstance(exc, TimeoutError) or 'timeout' in type(exc).__name__.lower()
                if (code in (429, 500, 502, 503, 504) or is_timeout) and retry < 2:
                    delay = (15, 30)[retry]
                    if self.max_seconds and (self.clock() - self.started + delay) >= self.max_seconds:
                        self.stop_reason = f'已达到总耗时上限（{self.max_seconds}秒），停止重试以预留写稿窗口'
                    else:
                        self.sleep(delay)
                        retry += 1
                        continue
                if code in (401, 403):
                    self.stop_reason = f'API 返回 {code}；认证失败，停止后续调用'
                # 不输出原始 HTTP 异常正文，避免日志暴露密钥或整条请求。
                detail = '; '.join(record.get('validationErrors', [])[:3])
                return empty('failed', f'Gemini 提炼失败：{type(exc).__name__}' + (f' HTTP {code}' if code else '') + (f'；{detail}' if detail else ''))
            finally:
                print(json.dumps({'event': 'youtube_generate', 'model': MODEL, **record}, ensure_ascii=False))
                self.persist()

    # 7. 缓存恢复：仅挽回因时间戳校验被拒的完整原始结果，覆盖全部分段且不再调用模型或增加用量。
    def recover_timestamp_cache(self, cached, duration):
        if cached.get('extractStatus') != 'failed':
            return False
        recovered, warnings, records = [], [], []
        for start, end in plan_segments(duration):
            found = None
            for record in reversed(cached.get('calls', [])):
                errors = record.get('validationErrors', [])
                if (record.get('start'), record.get('end')) != (start, end) or record.get('finishReasons') != ['STOP']:
                    continue
                if not errors or not all('timestamp' in error for error in errors):
                    continue
                value, notes = normalize_timestamps(record.get('rawExtraction'), start, end)
                if isinstance(value, dict) and value.get('extractStatus') == 'ok' and validate(value, start, end):
                    found = (record, value, notes)
                    break
            if found is None:
                return False
            record, value, notes = found
            recovered.append(value)
            warnings.extend(notes)
            records.append((record, value, notes))
        for record, value, notes in records:
            record.update(extraction=value, timestampWarnings=notes, recoveredFromTimestampError=True)
        cached.update(extractStatus='ok', extractError='', recoveredFromTimestampError=True,
                      timestampWarnings=warnings,
                      **{k: [line for value in recovered for line in value[k]] for k in FIELDS})
        return True

    # 8. 单条视频提取总入口：依次执行元数据就绪检查、短视频过滤、成功缓存复用、每日上限与间隔控制，并汇总最终提炼结果。
    def extract(self, item):
        fp = item['fingerprint']
        deferred = metadata_deferred(item)
        if deferred:
            # 未调用模型不创建 failed 缓存、不占每日额度，下一轮可直接补录。
            return empty('skipped', deferred) | {'metadataRetryable': True}
        duration = item['durationSeconds']
        if duration <= MIN_VIDEO_SECONDS:
            return empty('skipped', '时长不超过15分钟（900秒），按短视频规则排除')
        try:
            item['url'] = canonical_url(item['url'])
        except ValueError as exc:
            return empty('skipped', str(exc))
        cached = self.entries.get(fp, {})
        version_matches = cached.get('model') == MODEL and cached.get('promptVersion') == PROMPT_VERSION
        if version_matches and cached.get('durationSeconds') == duration and self.recover_timestamp_cache(cached, duration):
            self.persist()
        if version_matches and cached.get('extractStatus') == 'ok' and cached.get('durationSeconds') == duration and validate({k: cached.get(k) for k in SCHEMA['required']}, 0, duration):
            self.stats['cacheHits'] += 1
            return {k: cached[k] for k in SCHEMA['required']} | {'cacheHit': True, 'extractionTelemetry': extraction_telemetry(cached.get('calls', []), True), 'durationSeconds': duration, **{k: cached.get(k) for k in ('service_tier', 'mode_used', 'total_token_count', 'timestampWarnings', 'recoveredFromTimestampError')}}
        video_id = parse_qs(urlsplit(item['url']).query)['v'][0]
        retry_selected = self.retry_failed and (not self.retry_video_ids or video_id in self.retry_video_ids)
        usage = self.today_usage()
        reason = self.stop_reason or ('GEMINI_API_KEY 未配置' if not self.key else '')
        if self.max_videos == 0:
            reason = reason or '本次为仅发现模式，未调用 Gemini'
        elif fp not in usage['videoFingerprints'] and len(usage['videoFingerprints']) >= self.max_videos:
            reason = reason or '达到北京时间当日新视频提炼上限'
        elif fp in usage['videoFingerprints'] and cached.get('extractStatus') in ('failed', 'in_flight') and not retry_selected:
            reason = reason or '此视频当天已尝试失败；手动 retry_failed 才可重试'
        if self.retry_failed and self.retry_video_ids and not retry_selected:
            reason = reason or '本次手动调试只处理指定视频；未调用模型'
        if reason:
            return empty('skipped', reason)
        if self.last_end is not None:
            self.sleep(max(0, 4 - (self.clock() - self.last_end)))
        if fp not in usage['videoFingerprints']:
            usage['videoFingerprints'].append(fp)
            self.stats['newVideosAttempted'] += 1
        elif retry_selected and cached.get('extractStatus') in ('failed', 'in_flight'):
            self.stats['manualRetryVideos'] += 1
        entry = {'model': MODEL, 'promptVersion': PROMPT_VERSION, 'cachedAt': self.current_time().isoformat(), 'durationSeconds': duration, 'extractStatus': 'in_flight', 'calls': []}
        self.entries[fp] = entry
        offset = len(self.stats['calls'])
        # 150分钟内无剪裁元数据；超长视频仅均分两段，两段都成功才输出ok。
        windows = plan_segments(duration)
        results = []
        for start, end in windows:
            result = self.request(item, start, end, clipped=len(windows) == 2)
            results.append(result)
            if result['extractStatus'] != 'ok':
                break
        complete = len(results) == len(windows) and all(x['extractStatus'] == 'ok' for x in results)
        result = (
            {'extractStatus': 'ok', 'extractError': '', **{k: [line for value in results for line in value[k]] for k in FIELDS}}
            if complete
            else empty('failed', next((x['extractError'] for x in results if x['extractStatus'] != 'ok'), '超长视频未完整提炼'))
        )
        entry.update(result, calls=self.stats['calls'][offset:])
        entry['timestampWarnings'] = [note for call in entry['calls'] for note in call.get('timestampWarnings', [])]
        entry['service_tier'] = list(dict.fromkeys(r['service_tier'] for r in entry['calls'] if r.get('service_tier')))
        entry['mode_used'] = list(dict.fromkeys(r['mode_used'] for r in entry['calls'] if r.get('mode_used')))
        entry['modes_attempted'] = list(dict.fromkeys(r['requested_mode'] for r in entry['calls']))
        entry['total_token_count'] = sum(r.get('total_token_count') or 0 for r in entry['calls'])
        self.last_end = self.clock()
        self.persist()
        return result | {'cacheHit': False, 'extractionTelemetry': extraction_telemetry(entry['calls']), 'durationSeconds': duration, **{k: entry[k] for k in ('service_tier', 'mode_used', 'total_token_count', 'timestampWarnings')}}

    def public_stats(self):
        """Return stats dict with raw extraction payloads stripped from per-call telemetry."""
        clean_calls = [
            {k: v for k, v in call.items() if k not in ('extraction', 'rawExtraction')}
            for call in self.stats.get('calls', [])
        ]
        return {**self.stats, 'calls': clean_calls}



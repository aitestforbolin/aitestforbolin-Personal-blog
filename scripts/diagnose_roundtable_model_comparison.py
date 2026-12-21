#!/usr/bin/env python3
# 用途：隔离对比 12/18 两条完整视频的 Helium/Hydrogen 提炼，不写生产文件。
from __future__ import annotations
import hashlib, importlib.metadata, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
from google import genai
from google.genai import types
sys.path.insert(0, str(Path(__file__).resolve().parent))
from roundtable_youtube import SCHEMA, normalize_timestamps, validation_errors, canonical_url
from roundtable_youtube_prompt import OPINION_PROMPT, PROMPT_VERSION

OUT = Path(os.environ["BENCH_OUTPUT"])
OUT.mkdir(parents=True, exist_ok=True)
PACKET = json.loads(Path("data/roundtable/latest_input_packet.json").read_text())
EXPECTED = {"OLvgebpTlkg":4623, "jKmCifU1kVA":4620}
VIDEOS = [v for v in PACKET["videos"] if v["videoId"] in EXPECTED]
assert PACKET["date"] == "2026-12-18" and len(VIDEOS) == 2
assert all(v["durationSeconds"] == EXPECTED[v["videoId"]] for v in VIDEOS)
KEY = os.environ["GEMINI_API_KEY"]
def dump(name, value):
    (OUT/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n")
report = {
    "schemaVersion":1, "sourceDate":"2026-12-18", "startedAt":datetime.now(timezone.utc).isoformat(),
    "githubRunId":os.getenv("GITHUB_RUN_ID"), "githubSha":os.getenv("GITHUB_SHA"),
    "sdkVersion":importlib.metadata.version("google-genai"), "promptVersion":PROMPT_VERSION,
    "promptSha256":hashlib.sha256(OPINION_PROMPT.encode()).hexdigest(),
    "settings":{"thinkingLevel":"LOW","mediaProcessing":"STATIC","mode":"transcript",
                "requestedServiceTier":"standard","maxOutputTokens":16384,"sdkAttempts":1},
    "generationRequestLimit":4,"attempts":[],
    "pricing":{"currency":"USD","inputPerMillion":1.5,"cachedInputPerMillion":0.075,
               "outputIncludingThoughtsPerMillion":7.5,"usdToHkd":7.8,
               "basis":"reported_usage_estimate_before_credits_not_billing_invoice"},
}
http = types.HttpOptions(timeout=600_000, retry_options=types.HttpRetryOptions(attempts=1))
config = types.GenerateContentConfig(
    response_mime_type="application/json", response_json_schema=SCHEMA,
    max_output_tokens=16384,candidate_count=1,automatic_continuation=False,
    service_tier="standard",thinking_config=types.ThinkingConfig(thinking_level="LOW"),
    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
# 验证两个模型完全共用相同 SDK 参数；禁止 AUTO 或后台连续请求。
config.model_dump(mode="json")
dump("baseline.json", {"date":PACKET["date"],"videos":VIDEOS})
for index,v in enumerate(VIDEOS):
    order = ["gemini-4-hydrogen","gemini-helium"] if index == 0 else ["gemini-helium","gemini-4-hydrogen"]
    for model in order:
        duration=v["durationSeconds"]
        scope=f"\n范围 00:00 至 {duration//60:02d}:{duration%60:02d}，时间戳必须是原视频绝对时间；覆盖开头、中段和结尾。"
        part=types.Part(file_data=types.FileData(file_uri=canonical_url(v["url"]),mime_type="video/mp4"),
                        video_metadata=types.VideoMetadata(content_layers=["TRANSCRIPT"]),
                        media_processing="STATIC")
        rec={"videoId":v["videoId"],"title":v["title"],"url":v["url"],"durationSeconds":duration,
             "modelRequested":model,"startedAt":datetime.now(timezone.utc).isoformat(),
             "requestIssued":False,"usageMetadata":None,"status":"pending"}
        report["attempts"].append(rec)
        dump("report.json",report)
        tick=time.perf_counter()
        try:
            with genai.Client(api_key=KEY,http_options=http) as client:
                rec["requestIssued"]=True
                dump("report.json",report)
                response=client.models.generate_content(model=model,
                    contents=[types.Content(role="user",parts=[part,types.Part.from_text(text=OPINION_PROMPT+scope)])],
                    config=config)
            rec["elapsedSeconds"]=round(time.perf_counter()-tick,3)
            usage=response.usage_metadata.model_dump(mode="json") if response.usage_metadata else {}
            rec.update(usageMetadata=usage,modelVersion=response.model_version,responseId=response.response_id,
                       finishReasons=[str(getattr(c.finish_reason,"value",c.finish_reason)) for c in response.candidates or []])
            dump(v["videoId"]+"-"+model+"-response.json",response.model_dump(mode="json",exclude_none=True))
            raw=json.loads(response.text or "")
            normalized,warnings=normalize_timestamps(raw,0,duration)
            errors=validation_errors(normalized,0,duration)
            rec.update(validationErrors=errors,timestampWarnings=warnings,extraction=normalized)
            rec["status"]="ok" if not errors and normalized["extractStatus"]=="ok" and rec["finishReasons"]==["STOP"] else "extraction_failed"
            rows=normalized.get("items",[])
            rec["itemCount"]=len(rows)
            rec["contentChars"]=sum(len(x.get("facts_and_details",""))+len(x.get("creator_take","")) for x in rows)
            rec["timestampRange"]=[rows[0].get("ts"),rows[-1].get("ts")] if rows else []
            if usage.get("prompt_token_count") is not None:
                prompt=usage["prompt_token_count"]
                cached=min(prompt,usage.get("cached_content_token_count") or 0)
                output=(usage.get("candidates_token_count") or 0)+(usage.get("thoughts_token_count") or 0)
                cost=((prompt-cached)*1.5+cached*0.075+output*7.5)/1000000
                rec["estimatedUsd"]=round(cost,8)
                rec["estimatedHkd"]=round(cost*7.8,6)
            dump(v["videoId"]+"-"+model+"-extraction.json",normalized)
        except Exception as exc:
            safe_message = str(getattr(exc,"message","")).replace(KEY,"[REDACTED]")
            import re
            safe_message = re.sub(r"https?://\S+","[URL]",safe_message)
            rec.update(status="request_failed",errorType=type(exc).__name__,httpStatus=getattr(exc,"code",None),errorMessage=safe_message[:1200])
            # 只存安全的错误类型，不写密钥、原始请求 URL 或异常正文。
        finally:
            rec.setdefault("elapsedSeconds",round(time.perf_counter()-tick,3))
            rec["completedAt"]=datetime.now(timezone.utc).isoformat()
            dump("report.json",report)
            print("BENCH_RESULT "+json.dumps(rec,ensure_ascii=False),flush=True)
        if rec.get("httpStatus") in (400,401,403,404):
            print("BENCH_CONFIG_BLOCKED "+json.dumps(rec,ensure_ascii=False),flush=True)
            sys.exit(2)
        time.sleep(4)
report["completedAt"]=datetime.now(timezone.utc).isoformat()
report["status"]="completed" if len(report["attempts"])==4 and all(x["status"]=="ok" for x in report["attempts"]) else "incomplete"
dump("report.json",report)
print("BENCH_SUMMARY "+json.dumps({**{k:v for k,v in report.items() if k!="attempts"},
       "attempts":[{k:v for k,v in x.items() if k!="extraction"} for x in report["attempts"]]},ensure_ascii=False),flush=True)

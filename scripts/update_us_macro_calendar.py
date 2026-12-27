# 用途：抓取 Forex Factory 本周美国重点宏观日历，生成静态快照 data/us-macro-calendar.json（仅保留日程、预期与前值）。
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "data" / "us-macro-calendar.json"
FF_UPSTREAM = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FF_SOURCE_URL = "https://www.forexfactory.com/calendar"
USER_AGENT = "Mozilla/5.0 (compatible; PersonalMacroCalendar/4.0)"

ET_TZ = ZoneInfo("America/New_York")
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
ISO_TZ_RE = re.compile(r"(Z|[+-]\d{2}:\d{2})$")

SERIES: dict[str, tuple[str, str, int, dict[str, str]]] = {
    "CPI": ("美国CPI / 核心CPI", "inflation", 5, {
        "CPI m/m": "CPI环比",
        "CPI y/y": "CPI同比",
        "Core CPI m/m": "核心CPI环比",
        "Core CPI y/y": "核心CPI同比",
    }),
    "PPI": ("美国PPI", "inflation", 3, {
        "PPI m/m": "PPI环比",
        "PPI y/y": "PPI同比",
        "Core PPI m/m": "核心PPI环比",
        "Core PPI y/y": "核心PPI同比",
    }),
    "PCE": ("美国PCE / 个人消费与收入", "inflation", 4, {
        "Core PCE Price Index m/m": "核心PCE环比",
        "Core PCE Price Index y/y": "核心PCE同比",
        "PCE Price Index m/m": "总体PCE环比",
        "PCE Price Index y/y": "总体PCE同比",
        "Personal Spending m/m": "个人消费支出(PCE)环比",
        "Personal Income m/m": "个人收入环比",
    }),
    "NFP": ("美国非农 / 失业率 / 平均时薪", "jobs", 5, {
        "Non-Farm Employment Change": "非农新增",
        "Unemployment Rate": "失业率",
        "Labor Force Participation Rate": "劳动参与率",
        "Average Hourly Earnings m/m": "时薪环比",
        "Average Hourly Earnings y/y": "时薪同比",
    }),
    "Retail": ("美国零售销售", "growth", 4, {
        "Retail Sales m/m": "零售环比",
        "Core Retail Sales m/m": "核心零售环比",
    }),
    "GDP": ("美国GDP", "growth", 4, {
        "Advance GDP q/q": "GDP年化环比",
        "Prelim GDP q/q": "GDP年化环比",
        "Final GDP q/q": "GDP年化环比",
    }),
    "ISM Manufacturing": ("美国ISM制造业PMI", "growth", 3, {
        "ISM Manufacturing PMI": "ISM制造业PMI",
    }),
    "ISM Services": ("美国ISM服务业PMI", "growth", 3, {
        "ISM Services PMI": "ISM服务业PMI",
    }),
    "JOLTS": ("美国JOLTS职位空缺", "jobs", 3, {
        "JOLTS Job Openings": "JOLTS职位空缺",
    }),
    "Industrial Production": ("美国工业产出", "growth", 3, {
        "Industrial Production m/m": "工业产出环比",
    }),
    "Michigan": ("密歇根大学消费者信心 / 通胀预期", "consumption", 3, {
        "Prelim UoM Consumer Sentiment": "消费者信心初值",
        "Revised UoM Consumer Sentiment": "消费者信心终值",
        "Prelim UoM Inflation Expectations": "通胀预期初值",
        "Revised UoM Inflation Expectations": "通胀预期终值",
    }),
    "Jobless Claims": ("美国每周初请失业金", "jobs", 3, {
        "Unemployment Claims": "初请失业金人数",
    }),
    "Philly Fed": ("美国费城联储制造业指数", "growth", 3, {
        "Philly Fed Manufacturing Index": "费城联储制造业指数",
    }),
    "FOMC": ("FOMC 利率决议 / 经济预测", "fed", 5, {
        "Federal Funds Rate": "联邦基金利率",
        "FOMC Economic Projections": "经济预测",
        "FOMC Statement": "FOMC声明",
    }),
    "FOMC Press Conference": ("FOMC 主席新闻发布会", "fed", 5, {
        "FOMC Press Conference": "新闻发布会",
    }),
    "FOMC Minutes": ("FOMC 会议纪要", "fed", 4, {
        "FOMC Meeting Minutes": "会议纪要",
    }),
    "Treasury Secretary Speaks": ("美国财政部长贝森特讲话", "macro", 3, {
        "Treasury Sec Bessent Speaks": "讲话",
    }),
}

FF_IMPACT: dict[str, tuple[str, int]] = {
    "High": ("high", 5),
    "Medium": ("medium", 3),
}

DASHBOARD_SERIES = {
    "CPI",
    "PPI",
    "PCE",
    "NFP",
    "JOLTS",
    "Jobless Claims",
    "Retail",
    "ISM Services",
    "GDP",
}

TITLE_MAP: dict[str, tuple[str, str]] = {
    title: (series, label)
    for series, (_, _, _, titles) in SERIES.items()
    for title, label in titles.items()
}


def metric_value(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def stable_id(date_str: str, time_str: str, series: str) -> str:
    digest = hashlib.sha256(f"{date_str}|{time_str}|{series}".encode("utf-8")).hexdigest()
    return f"us-{digest[:12]}"


def format_local(moment: datetime, tz: ZoneInfo) -> tuple[str, str, str]:
    local_dt = moment.astimezone(tz)
    return (
        local_dt.strftime("%Y-%m-%d"),
        local_dt.strftime("%H:%M"),
        local_dt.isoformat(timespec="seconds"),
    )


def build_calendar_payload(rows: Any, now: datetime | None = None) -> dict[str, Any]:
    if not isinstance(rows, list):
        raise ValueError("Calendar feed must be a JSON array")

    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = now_utc.isoformat(timespec="seconds").replace("+00:00", "Z")
    grouped: dict[str, dict[str, Any]] = {}

    for row in rows:
        if not isinstance(row, dict) or row.get("country") != "USD":
            continue
        title = str(row.get("title") or "").strip()
        mapping = TITLE_MAP.get(title)
        series_name = mapping[0] if mapping else None
        is_dashboard_metric = bool(series_name and series_name in DASHBOARD_SERIES)
        impact = str(row.get("impact") or "")
        if impact not in FF_IMPACT and not is_dashboard_metric:
            continue

        raw_date = row.get("date")
        if not title or not isinstance(raw_date, str) or not ISO_TZ_RE.search(raw_date):
            raise ValueError(f"Invalid USD event date: {raw_date!r}")
        moment = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))

        et_date, et_time, et_iso = format_local(moment, ET_TZ)
        cn_date, cn_time, cn_iso = format_local(moment, SHANGHAI_TZ)
        series = series_name or f"FF::{title}"
        title_cn, category = (SERIES[series][0], SERIES[series][1]) if series_name else (title, "macro")
        importance, stars = FF_IMPACT.get(impact, ("low", 2))
        key = f"{et_date}|{series}|{'' if series_name else et_time}"

        if key not in grouped:
            grouped[key] = {
                "id": stable_id(cn_date, cn_time, series),
                "eventType": "data",
                "country": "US",
                "period": None,
                "scheduledAt": cn_iso,
                "scheduledAtEt": et_iso,
                "dateStatus": "confirmed",
                "title": title_cn,
                "category": category,
                "importance": importance,
                "stars": stars,
                "source": "Forex Factory",
                "sourceUrl": FF_SOURCE_URL,
                "metrics": [],
                "retrievedAt": now_iso,
            }

        event = grouped[key]
        if stars > event["stars"]:
            event["importance"] = importance
            event["stars"] = stars
        event["metrics"].append({
            "id": f"metric-{len(event['metrics']) + 1}",
            "label": mapping[1] if mapping else "公布值",
            "forecast": metric_value(row.get("forecast")),
            "previous": metric_value(row.get("previous")),
            "unit": None,
            "sourceUrl": FF_SOURCE_URL,
        })

    events = sorted(grouped.values(), key=lambda e: (e["scheduledAt"], e["id"]))
    return {
        "schemaVersion": 2,
        "generatedAt": now_iso,
        "timezone": "Asia/Shanghai",
        "status": "healthy",
        "events": events,
    }


def fetch_upstream_rows(url: str = FF_UPSTREAM, attempts: int = 3) -> list[dict[str, Any]]:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urlopen(req, timeout=20) as resp:
                data = json.load(resp)
            if not isinstance(data, list):
                raise ValueError("Unexpected Forex Factory payload type")
            return data
        except HTTPError as err:
            last_error = err
            retryable = err.code == 429 or 500 <= err.code < 600
            if not retryable or attempt == attempts:
                raise
        except (URLError, TimeoutError, json.JSONDecodeError) as err:
            last_error = err
            if attempt == attempts:
                raise
        time.sleep(attempt * 3)
    raise RuntimeError(f"Failed to fetch Forex Factory feed: {last_error}")


def semantic_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {k: v for k, v in event.items() if k != "retrievedAt"}
        for event in payload.get("events", [])
        if isinstance(event, dict)
    ]


def write_snapshot_if_changed(payload: dict[str, Any], output_path: Path = OUTPUT_PATH) -> bool:
    if output_path.exists():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
            if (
                existing.get("schemaVersion") == payload.get("schemaVersion")
                and existing.get("status") == payload.get("status")
                and semantic_events(existing) == semantic_events(payload)
            ):
                return False
        except (OSError, json.JSONDecodeError):
            pass

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def main() -> int:
    rows = fetch_upstream_rows()
    payload = build_calendar_payload(rows)
    changed = write_snapshot_if_changed(payload)
    state = "updated" if changed else "unchanged"
    print(f"US macro calendar snapshot {state}: {len(payload['events'])} USD events.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

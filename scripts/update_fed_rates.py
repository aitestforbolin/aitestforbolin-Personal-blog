#!/usr/bin/env python3
# 用途：采集美联储最新 SEP（经济预测摘要 + 点阵图）与 30 天联邦基金利率期货（ZQ），
# 按 CME FedWatch 官方公开方法论计算未来 FOMC 会议加息/降息概率，输出 data/fed-rates-snapshot.json。
"""Collect Federal Reserve SEP/Dot Plot and compute CME FedWatch probabilities into data/fed-rates-snapshot.json."""

from __future__ import annotations

import calendar
import datetime as dt
import json
import math
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "data" / "fed-rates-snapshot.json"

FED_CALENDAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
FED_BASE_URL = "https://www.federalreserve.gov"
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=10d&interval=1d"

RETRY_DELAYS = (0, 1.5, 4.0)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MONTH_NAME_TO_NUM = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

ZQ_MONTH_CODES = {
    1: "F", 2: "G", 3: "H", 4: "J", 5: "K", 6: "M",
    7: "N", 8: "Q", 9: "U", 10: "V", 11: "X", 12: "Z",
}

# 兜底官方日程（当美联储官网日历页面结构变化时使用；正常情况会与官网实时解析结果合并）
FALLBACK_FOMC_MEETINGS: list[tuple[str, bool]] = [
    ("2026-01-28", False), ("2026-03-18", True), ("2026-04-29", False), ("2026-06-17", True),
    ("2026-07-29", False), ("2026-09-16", True), ("2026-10-28", False), ("2026-12-09", True),
    ("2027-01-27", False), ("2027-03-17", True), ("2027-04-28", False), ("2027-06-09", True),
    ("2027-07-28", False), ("2027-09-15", True), ("2027-10-27", False), ("2027-11-17", True),
]

SEP_VARIABLE_MAP = {
    "change in real gdp": ("gdp", "实际 GDP 增速"),
    "unemployment rate": ("unemployment", "失业率"),
    "pce inflation": ("pce", "PCE 通胀"),
    "core pce inflation": ("core-pce", "核心 PCE 通胀"),
    "federal funds rate": ("fed-funds", "联邦基金利率"),
}


class SimpleTableParser(HTMLParser):
    """Lightweight HTML table extractor using Python stdlib."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_table = False
        self._in_cell = False
        self._cur_table: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "table":
            self._in_table = True
            self._cur_table = []
        elif t == "tr" and self._in_table:
            self._cur_row = []
        elif t in ("td", "th") and self._in_table:
            self._in_cell = True
            self._cur_cell = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._cur_row.append(" ".join("".join(self._cur_cell).split()))
        elif t == "tr" and self._in_table and self._cur_row:
            self._cur_table.append(self._cur_row)
        elif t == "table" and self._in_table:
            self._in_table = False
            if self._cur_table:
                self.tables.append(self._cur_table)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_cell.append(data)


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def fetch_text(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> str:
    last_err: Exception | None = None
    req_headers = headers or {"User-Agent": "Mozilla/5.0"}
    for delay in RETRY_DELAYS:
        if delay:
            time.sleep(delay)
        try:
            req = Request(url, headers=req_headers)
            with urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_err = exc
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def fetch_fred_latest(series_id: str) -> tuple[str, float]:
    url = f"{FRED_CSV_URL}?{urlencode({'id': series_id})}"
    text = fetch_text(url, headers={"Accept": "text/csv,text/plain,*/*"})
    for line in reversed(text.strip().splitlines()):
        parts = line.split(",")
        if len(parts) < 2:
            continue
        d_str, v_str = parts[0].strip(), parts[1].strip()
        if DATE_RE.match(d_str) and v_str and v_str != ".":
            val = float(v_str)
            if math.isfinite(val):
                return d_str, val
    raise ValueError(f"No valid FRED observation for {series_id}")


def fetch_fomc_calendar_and_sep_urls() -> tuple[list[tuple[dt.date, bool]], list[str]]:
    html = fetch_text(FED_CALENDAR_URL)
    sep_dates = sorted(set(re.findall(r"/monetarypolicy/fomcprojtabl(\d{8})\.htm", html)))

    meetings_map: dict[dt.date, bool] = {
        dt.date.fromisoformat(d): has_sep for d, has_sep in FALLBACK_FOMC_MEETINGS
    }

    for match in re.finditer(
        r"(\d{4})\s+FOMC Meetings(.*?)(?=\d{4}\s+FOMC Meetings|id=\"footer\"|$)", html, re.S
    ):
        year = int(match.group(1))
        if year < 2025:
            continue
        block = match.group(2)
        rows = re.findall(
            r'fomc-meeting__month[^>]*>\s*<strong>(.*?)</strong>.*?fomc-meeting__date[^>]*>(.*?)</div>',
            block,
            re.S,
        )
        for mon_raw, day_raw in rows:
            mon_clean = " ".join(re.sub(r"<[^>]+>", "", mon_raw).split())
            day_clean = " ".join(re.sub(r"<[^>]+>", "", day_raw).split())
            has_sep = "*" in day_clean
            # Handle cross-month meetings like "January/February" + "31-1" or "April/May" + "30-1"
            mon_parts = [p.strip().lower() for p in re.split(r"[/\-]", mon_clean) if p.strip()]
            nums = [int(n) for n in re.findall(r"\d+", day_clean)]
            if not mon_parts or not nums:
                continue
            end_day = nums[-1]
            # If cross-month (e.g. Apr 30 - May 1), decision day is in the second month
            month_name = mon_parts[-1] if (len(mon_parts) > 1 and len(nums) >= 2 and nums[-1] < nums[0]) else mon_parts[0]
            month_num = MONTH_NAME_TO_NUM.get(month_name)
            if not month_num:
                continue
            try:
                mdate = dt.date(year, month_num, end_day)
                meetings_map[mdate] = has_sep
            except ValueError:
                continue

    meetings = sorted(meetings_map.items(), key=lambda x: x[0])
    return meetings, sep_dates


def clean_var_key(raw: str) -> str:
    s = re.sub(r"\d+$", "", raw.strip()).strip().lower()
    return s


def parse_float(val: str) -> float | None:
    if not val:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", val)
    return float(m.group(0)) if m else None


def format_month_zh(date_str: str) -> str:
    d = dt.date.fromisoformat(date_str)
    return f"{d.year}年{d.month}月"


def format_date_zh(d: dt.date) -> str:
    return f"{d.year}年{d.month}月{d.day}日"


def format_short_date_zh(d: dt.date) -> str:
    return f"{d.month}月{d.day}日"


def parse_sep_html(sep_yyyymmdd: str, target_midpoint: float) -> dict[str, Any]:
    release_date = f"{sep_yyyymmdd[:4]}-{sep_yyyymmdd[4:6]}-{sep_yyyymmdd[6:8]}"
    source_url = f"{FED_BASE_URL}/monetarypolicy/fomcprojtabl{sep_yyyymmdd}.htm"
    html = fetch_text(source_url)

    parser = SimpleTableParser()
    parser.feed(html)

    # Locate Table 1 (Summary of Economic Projections)
    summary_table = None
    dot_table = None
    for tbl in parser.tables:
        if not tbl or not tbl[0]:
            continue
        header_join = " ".join(tbl[0]).lower()
        if "variable" in header_join and "median" in header_join and "central tendency" in header_join:
            summary_table = tbl
        elif "midpoint of target range" in header_join:
            dot_table = tbl

    if not summary_table:
        raise ValueError("Unable to locate SEP Table 1 in Federal Reserve HTML")
    if not dot_table:
        raise ValueError("Unable to locate SEP Dot Plot table in Federal Reserve HTML")

    # Parse horizons from row 1 of Table 1 (repeated 3 times: Median, Central Tendency, Range)
    col_row = summary_table[1]
    if len(col_row) % 3 != 0:
        raise ValueError(f"Unexpected SEP Table 1 column count: {len(col_row)}")
    n_cols = len(col_row) // 3
    horizons = col_row[:n_cols]

    previous_label = "上期预测"
    table_rows: list[dict[str, Any]] = []
    i = 2
    while i < len(summary_table):
        row = summary_table[i]
        if len(row) < 1 + 3 * n_cols:
            i += 1
            continue
        key = clean_var_key(row[0])
        if key not in SEP_VARIABLE_MAP:
            i += 1
            continue
        var_id, zh_label = SEP_VARIABLE_MAP[key]
        med = {horizons[j]: row[1 + j] for j in range(n_cols)}
        ct = {horizons[j]: row[1 + n_cols + j] for j in range(n_cols)}
        rng = {horizons[j]: row[1 + 2 * n_cols + j] for j in range(n_cols)}

        prev_med: dict[str, str] = {}
        prev_ct: dict[str, str] = {}
        prev_rng: dict[str, str] = {}
        if i + 1 < len(summary_table) and "projection" in summary_table[i + 1][0].lower():
            prow = summary_table[i + 1]
            # Extract previous month label (e.g. "September projection")
            m_prev = re.match(r"([A-Za-z]+)\s+projection", prow[0].strip(), re.I)
            if m_prev:
                pmon = MONTH_NAME_TO_NUM.get(m_prev.group(1).lower())
                if pmon:
                    rel_d = dt.date.fromisoformat(release_date)
                    pyear = rel_d.year - 1 if pmon > rel_d.month else rel_d.year
                    previous_label = f"{pyear}年{pmon}月"
            if len(prow) >= 1 + 3 * n_cols:
                prev_med = {horizons[j]: prow[1 + j] for j in range(n_cols)}
                prev_ct = {horizons[j]: prow[1 + n_cols + j] for j in range(n_cols)}
                prev_rng = {horizons[j]: prow[1 + 2 * n_cols + j] for j in range(n_cols)}
            i += 2
        else:
            i += 1

        table_rows.append(
            {
                "id": var_id,
                "label": zh_label,
                "englishLabel": re.sub(r"\d+$", "", row[0].strip()),
                "median": med,
                "previousMedian": prev_med,
                "centralTendency": ct,
                "previousCentralTendency": prev_ct,
                "range": rng,
                "previousRange": prev_rng,
            }
        )

    # Parse Dot Plot table
    dot_horizons = dot_table[0][1:]
    points: list[dict[str, Any]] = []
    all_rates: list[float] = []
    participants_by_horizon: dict[str, int] = {h: 0 for h in dot_horizons}
    for row in dot_table[1:]:
        rate = parse_float(row[0])
        if rate is None:
            continue
        all_rates.append(rate)
        for idx, h in enumerate(dot_horizons):
            if idx + 1 >= len(row):
                continue
            cnt_str = row[idx + 1].strip()
            if cnt_str.isdigit() and int(cnt_str) > 0:
                cnt = int(cnt_str)
                points.append({"horizon": h, "rate": round(rate, 3), "count": cnt})
                participants_by_horizon[h] += cnt

    # Build auto-distilled takeaways
    by_id = {r["id"]: r for r in table_rows}
    ff = by_id["fed-funds"]
    rel_d = dt.date.fromisoformat(release_date)
    # In Dec SEP, focus on next year; otherwise focus on current year (or first numeric horizon)
    numeric_years = [h for h in horizons if h.isdigit()]
    if rel_d.month >= 11 and len(numeric_years) >= 2:
        focus_year = numeric_years[1]
    else:
        focus_year = numeric_years[0]

    focus_med = parse_float(ff["median"].get(focus_year, "")) or 0.0
    focus_prev_med = parse_float(ff["previousMedian"].get(focus_year, ""))
    focus_delta_bps = round((focus_med - focus_prev_med) * 100) if focus_prev_med is not None else 0
    focus_implied_moves = round((focus_med - target_midpoint) / 0.25)
    focus_ct = ff["centralTendency"].get(focus_year, "")
    focus_range = ff["range"].get(focus_year, "")

    lr_key = next((h for h in horizons if "longer" in h.lower()), "Longer run")
    lr_med = parse_float(ff["median"].get(lr_key, "")) or 0.0
    lr_prev_med = parse_float(ff["previousMedian"].get(lr_key, ""))
    lr_ct = ff["centralTendency"].get(lr_key, "")
    lr_delta_bps = round((lr_med - lr_prev_med) * 100) if lr_prev_med is not None else 0

    if focus_implied_moves > 0:
        move_phrase = f"预计加息 {focus_implied_moves} 次"
        stance = "hawkish"
        stance_label = f"偏鹰 · {focus_year}年{move_phrase}"
    elif focus_implied_moves < 0:
        move_phrase = f"预计降息 {abs(focus_implied_moves)} 次"
        stance = "dovish"
        stance_label = f"偏鸽 · {focus_year}年{move_phrase}"
    else:
        move_phrase = "预计维持不变"
        stance = "neutral"
        stance_label = f"中性 · {focus_year}年{move_phrase}"

    delta_phrase = ""
    if focus_delta_bps > 0:
        delta_phrase = f"，较{previous_label}上调 +{focus_delta_bps}bp"
    elif focus_delta_bps < 0:
        delta_phrase = f"，较{previous_label}下调 {focus_delta_bps}bp"
    else:
        delta_phrase = f"，与{previous_label}持平"

    headline = (
        f"{format_month_zh(release_date)} SEP 显示，美联储对 {focus_year} 年底联邦基金利率中位数预期为 "
        f"{focus_med:.1f}%（{move_phrase}{delta_phrase}），中央趋势集中在 {focus_ct}%，长期中性利率（Long Run）为 {lr_med:.1f}%。"
    )

    # Summarize focus-year dot concentration
    focus_dots = sorted(
        [p for p in points if p["horizon"] == focus_year], key=lambda x: x["count"], reverse=True
    )
    focus_total = participants_by_horizon.get(focus_year, 0)
    dot_desc_parts = []
    for p in focus_dots[:2]:
        steps = round((p["rate"] - target_midpoint) / 0.25)
        low_pct = p["rate"] - 0.125
        high_pct = p["rate"] + 0.125
        act = f"加息{steps}次" if steps > 0 else (f"降息{abs(steps)}次" if steps < 0 else "按兵不动")
        dot_desc_parts.append(f"{p['count']}人看{act}（{low_pct:.2f}%–{high_pct:.2f}%）")
    dot_summary = (
        f"{focus_year} 年点阵图共 {focus_total} 位官员投票，共识高度集中：{'、'.join(dot_desc_parts)}；"
        f"剔除最高/最低各 3 人后的中央趋势为 {focus_ct}%（全区间 {focus_range}%）。"
        if dot_desc_parts
        else f"{focus_year} 年中央趋势为 {focus_ct}%。"
    )

    # Path summary across years
    path_items = [f"{y}年 {ff['median'].get(y, '—')}%" for y in numeric_years]
    path_summary = f"完整利率中位数路径：{' → '.join(path_items)} → 长期 {lr_med:.1f}%。"

    # Long run summary
    lr_delta_str = (
        f"（较{previous_label}上调 +{lr_delta_bps}bp）"
        if lr_delta_bps > 0
        else (f"（较{previous_label}下调 {lr_delta_bps}bp）" if lr_delta_bps < 0 else f"（与{previous_label}持平）")
    )
    lr_summary = f"Long Run 长期中性利率中位数为 {lr_med:.1f}%{lr_delta_str}，中央趋势 {lr_ct}%，代表无冲击下的政策终点锚。"

    # Macro backdrop summary (GDP, Unemployment, Core PCE)
    macro_bits = []
    for vid, vname in (("gdp", "实际GDP"), ("unemployment", "失业率"), ("core-pce", "核心PCE")):
        if vid in by_id:
            cur_v = by_id[vid]["median"].get(focus_year, "")
            prv_v = by_id[vid]["previousMedian"].get(focus_year, "")
            if cur_v and prv_v and cur_v != prv_v:
                macro_bits.append(f"{vname} {cur_v}%（前值 {prv_v}%）")
            elif cur_v:
                macro_bits.append(f"{vname} {cur_v}%")
    macro_summary = f"{focus_year} 年宏观配套预期：{'，'.join(macro_bits)}。" if macro_bits else ""

    takeaways = [t for t in (path_summary, dot_summary, lr_summary, macro_summary) if t]

    moves_tag = (
        f"加息{focus_implied_moves}次"
        if focus_implied_moves > 0
        else (f"降息{abs(focus_implied_moves)}次" if focus_implied_moves < 0 else "维持不变")
    )
    compact_brief = f"{focus_year}中位数 {focus_med:.1f}%（{moves_tag}）· 长期 {lr_med:.1f}%"

    medians_map = {h: parse_float(ff["median"].get(h, "")) for h in dot_horizons}

    return {
        "releaseDate": release_date,
        "releaseLabel": format_month_zh(release_date),
        "previousLabel": previous_label,
        "sourceUrl": source_url,
        "horizons": horizons,
        "focusYear": focus_year,
        "summary": {
            "headline": headline,
            "stance": stance,
            "stanceLabel": stance_label,
            "focusYear": focus_year,
            "focusMedian": focus_med,
            "focusPreviousMedian": focus_prev_med,
            "focusDeltaBps": focus_delta_bps,
            "focusImpliedMoves": focus_implied_moves,
            "focusCentralTendency": focus_ct,
            "focusRange": focus_range,
            "longerRunMedian": lr_med,
            "longerRunPreviousMedian": lr_prev_med,
            "longerRunDeltaBps": lr_delta_bps,
            "longerRunCentralTendency": lr_ct,
            "participants": focus_total,
            "takeaways": takeaways,
            "compactBrief": compact_brief,
        },
        "table": table_rows,
        "dotPlot": {
            "horizons": dot_horizons,
            "medians": medians_map,
            "points": points,
            "minRate": round(min(all_rates), 3) if all_rates else 2.5,
            "maxRate": round(max(all_rates), 3) if all_rates else 5.5,
        },
    }


def fetch_zq_contract(year: int, month: int) -> tuple[str, str, float, str | None]:
    short_code = f"ZQ{ZQ_MONTH_CODES[month]}{str(year)[-2:]}"
    yahoo_sym = f"{short_code}.CBT"
    url = YAHOO_CHART_URL.format(symbol=yahoo_sym)
    data = json.loads(fetch_text(url))
    result = data["chart"]["result"][0]
    meta = result["meta"]
    price = meta.get("regularMarketPrice")
    if price is None:
        closes = [c for c in result["indicators"]["quote"][0].get("close", []) if c is not None]
        if not closes:
            raise ValueError(f"No price available for {yahoo_sym}")
        price = closes[-1]
    ts = meta.get("regularMarketTime")
    as_of = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date().isoformat() if ts else None
    return short_code, yahoo_sym, float(price), as_of


def prev_ym(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def next_ym(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def action_label_zh(steps: int) -> str:
    if steps == 0:
        return "不变"
    if steps > 0:
        return f"加息 {steps} 次"
    return f"降息 {abs(steps)} 次"


def compute_fedwatch(
    all_meetings: list[tuple[dt.date, bool]],
    effr: float,
    target_lower: float,
    target_upper: float,
    today: dt.date,
) -> dict[str, Any]:
    all_meeting_yms = {(m.year, m.month) for m, _ in all_meetings}
    upcoming = [(m, has_sep) for m, has_sep in all_meetings if m > today][:8]
    if not upcoming:
        raise ValueError("No upcoming FOMC meetings found")

    # Collect required ZQ contract months: from month before first upcoming to month after last upcoming
    needed_yms: set[tuple[int, int]] = set()
    for mdate, _ in upcoming:
        ym = (mdate.year, mdate.month)
        needed_yms.add(ym)
        needed_yms.add(prev_ym(*ym))
        needed_yms.add(next_ym(*ym))

    zq_prices: dict[tuple[int, int], tuple[str, str, float]] = {}
    as_of_dates: list[str] = []
    for y, m in sorted(needed_yms):
        try:
            short_code, yahoo_sym, price, as_of = fetch_zq_contract(y, m)
            zq_prices[(y, m)] = (short_code, yahoo_sym, price)
            if as_of:
                as_of_dates.append(as_of)
        except Exception:
            continue

    dist: dict[int, float] = {0: 1.0}
    prev_e = effr
    meeting_results: list[dict[str, Any]] = []

    for mdate, has_sep in upcoming:
        ym = (mdate.year, mdate.month)
        if ym not in zq_prices:
            break
        short_code, yahoo_sym, price = zq_prices[ym]
        avg_rate = 100.0 - price
        p_ym = prev_ym(*ym)
        n_ym = next_ym(*ym)
        days_in_month = calendar.monthrange(mdate.year, mdate.month)[1]
        n_pre = mdate.day
        m_post = days_in_month - n_pre

        # Pre-meeting rate S_t
        if p_ym not in all_meeting_yms and p_ym in zq_prices:
            s_rate = 100.0 - zq_prices[p_ym][2]
        else:
            s_rate = prev_e

        # Post-meeting rate E_t (prefer next non-meeting anchor month per CME methodology)
        if n_ym not in all_meeting_yms and n_ym in zq_prices:
            e_rate = 100.0 - zq_prices[n_ym][2]
        elif m_post > 0:
            e_rate = (days_in_month * avg_rate - n_pre * s_rate) / m_post
        else:
            # Meeting on last day of month without anchor next month
            e_rate = (100.0 - zq_prices[n_ym][2]) if n_ym in zq_prices else avg_rate

        x_moves = (e_rate - s_rate) / 0.25
        k0 = math.floor(x_moves)
        p1 = x_moves - k0
        p0 = 1.0 - p1

        new_dist: dict[int, float] = {}
        for k, prob in dist.items():
            new_dist[k + k0] = new_dist.get(k + k0, 0.0) + prob * p0
            new_dist[k + k0 + 1] = new_dist.get(k + k0 + 1, 0.0) + prob * p1
        dist = {k: v for k, v in new_dist.items() if v >= 1e-6}
        prev_e = e_rate

        buckets = []
        ease_prob = 0.0
        no_change_prob = 0.0
        hike_prob = 0.0
        for steps, prob in sorted(dist.items()):
            pct = round(prob * 100.0, 1)
            if pct <= 0.0:
                continue
            low = target_lower + steps * 0.25
            high = target_upper + steps * 0.25
            buckets.append(
                {
                    "steps": steps,
                    "rangeBps": f"{int(round(low * 100))}-{int(round(high * 100))}",
                    "rangePct": f"{low:.2f}%–{high:.2f}%",
                    "actionLabel": action_label_zh(steps),
                    "prob": pct,
                }
            )
            if steps < 0:
                ease_prob += prob * 100.0
            elif steps == 0:
                no_change_prob += prob * 100.0
            else:
                hike_prob += prob * 100.0

        top_bucket = max(buckets, key=lambda b: b["prob"]) if buckets else None
        meeting_results.append(
            {
                "date": mdate.isoformat(),
                "label": format_date_zh(mdate),
                "shortLabel": format_short_date_zh(mdate),
                "hasSep": has_sep,
                "contract": short_code,
                "yahooSymbol": yahoo_sym,
                "futuresPrice": round(price, 4),
                "impliedAvgRate": round(avg_rate, 4),
                "impliedPostRate": round(e_rate, 4),
                "easeProb": round(ease_prob, 1),
                "noChangeProb": round(no_change_prob, 1),
                "hikeProb": round(hike_prob, 1),
                "topBucket": top_bucket,
                "buckets": buckets,
            }
        )

    if not meeting_results:
        raise ValueError("Unable to compute FedWatch probabilities for any upcoming meeting")

    first = meeting_results[0]
    last = meeting_results[-1]
    first_top = first["topBucket"]
    last_top = last["topBucket"]

    compact_brief = (
        f"{first['shortLabel']}{first_top['actionLabel']} {first_top['prob']:.1f}% · "
        f"{last['shortLabel']}最可能{last_top['actionLabel']}（{last_top['prob']:.1f}%）"
        if (first_top and last_top)
        else ""
    )

    return {
        "asOfDate": max(as_of_dates) if as_of_dates else today.isoformat(),
        "methodology": "基于 CME 30 天联邦基金利率期货（ZQ）最新结算/收盘价与 FRED 有效利率（EFFR），按 CME FedWatch 官方二叉树卷积公式计算。",
        "summary": {
            "nextMeetingDate": first["date"],
            "nextMeetingLabel": first["label"],
            "nextShortLabel": first["shortLabel"],
            "nextTopActionLabel": first_top["actionLabel"] if first_top else "",
            "nextTopRangePct": first_top["rangePct"] if first_top else "",
            "nextTopProb": first_top["prob"] if first_top else 0.0,
            "nextEaseProb": first["easeProb"],
            "nextNoChangeProb": first["noChangeProb"],
            "nextHikeProb": first["hikeProb"],
            "horizonMeetingDate": last["date"],
            "horizonMeetingLabel": last["label"],
            "horizonShortLabel": last["shortLabel"],
            "horizonTopActionLabel": last_top["actionLabel"] if last_top else "",
            "horizonTopRangePct": last_top["rangePct"] if last_top else "",
            "horizonTopProb": last_top["prob"] if last_top else 0.0,
            "compactBrief": compact_brief,
        },
        "meetings": meeting_results,
    }


def main() -> None:
    now = utc_now()
    today = now.date()

    effr_date, effr = fetch_fred_latest("EFFR")
    _, target_lower = fetch_fred_latest("DFEDTARL")
    _, target_upper = fetch_fred_latest("DFEDTARU")
    target_midpoint = round((target_lower + target_upper) / 2.0, 3)

    all_meetings, sep_dates = fetch_fomc_calendar_and_sep_urls()
    if not sep_dates:
        raise RuntimeError("No SEP release links found on federalreserve.gov")
    latest_sep_code = sep_dates[-1]

    sep_data = parse_sep_html(latest_sep_code, target_midpoint)
    fedwatch_data = compute_fedwatch(all_meetings, effr, target_lower, target_upper, today)

    snapshot = {
        "schemaVersion": 1,
        "generatedAt": now.isoformat().replace("+00:00", "Z"),
        "status": "ok",
        "sources": {
            "sep": {
                "name": "Federal Reserve Summary of Economic Projections",
                "url": sep_data["sourceUrl"],
                "releaseDate": sep_data["releaseDate"],
            },
            "fedwatch": {
                "name": "CME 30-Day Fed Funds Futures (ZQ) + FRED EFFR",
                "url": "https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html",
                "asOfDate": fedwatch_data["asOfDate"],
            },
        },
        "policyRate": {
            "effr": round(effr, 2),
            "effrDate": effr_date,
            "targetLower": round(target_lower, 2),
            "targetUpper": round(target_upper, 2),
            "targetMidpoint": target_midpoint,
            "targetLabel": f"{target_lower:.2f}%–{target_upper:.2f}%",
        },
        "sep": sep_data,
        "fedwatch": fedwatch_data,
    }

    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Updated {SNAPSHOT_PATH}: SEP={sep_data['releaseDate']} ({sep_data['summary']['compactBrief']}); "
        f"FedWatch={len(fedwatch_data['meetings'])} meetings ({fedwatch_data['summary']['compactBrief']})"
    )


if __name__ == "__main__":
    main()

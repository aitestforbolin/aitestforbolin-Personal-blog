#!/usr/bin/env python3
# 用途：从 Polymarket Gamma API 获取并筛选全球热点预测市场，生成雷达候选数据。
"""Fetch and filter daily global hotspot candidates from Polymarket Gamma API."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

API_BASE = "https://gamma-api.polymarket.com/events"
USER_AGENT = "BolinBrief-PolymarketRadar/1.0"

# Hard noise tags: sports, esports, short-term crypto price strikes, tweet counts, weather, entertainment
EXCLUDED_TAGS = {
    "Sports",
    "Games",
    "NBA",
    "NFL",
    "Soccer",
    "Tennis",
    "Esports",
    "Basketball",
    "Baseball",
    "Hockey",
    "Football",
    "Cricket",
    "Rugby",
    "Volleyball",
    "Table Tennis",
    "Badminton",
    "Chess",
    "CS2",
    "Dota 2",
    "League of Legends",
    "Valorant",
    "MLB",
    "NHL",
    "UFC",
    "MMA",
    "Boxing",
    "Golf",
    "Formula 1",
    "Motorsport",
    "NCAA",
    "NBA Finals",
    "Super Bowl",
    "Team Futures",
    "Eredivisie",
    "Liga MX",
    "Premier League",
    "Champions League",
    "La Liga",
    "Serie A",
    "Bundesliga",
    "Crypto Prices",
    "Hit Price",
    "Multi Strikes",
    "Tweet Markets",
    "Weather",
    "Entertainment",
    "Movies",
    "Music",
    "Pop Culture",
    "Awards",
    "TV",
    "Celebrities",
    "Box Office",
}

# Title substrings that indicate noise even if tags are sparse
EXCLUDED_TITLE_SUBSTRINGS = (
    " vs. ",
    " vs ",
    " # tweets",
    "bitcoin above ",
    "bitcoin dip",
    "what price will bitcoin",
    "what price will ethereum",
    "what price will solana",
    "ethereum above ",
    "solana above ",
    "temperature in ",
    "nba:",
    "nfl:",
    "nhl:",
    "mlb:",
    "rental price", "average price", "close above", "close below", "above $", "below $",
)

# 24 小时成交额倒序，向 Polymarket Gamma API 分页拉取当前活跃且未关闭的事件（默认 4 页 × 50 条，最多 200 条）。
def fetch_events(pages: int = 4, limit: int = 50) -> list[dict]:
    events: list[dict] = []
    for page in range(pages):
        offset = page * limit
        url = (
            f"{API_BASE}?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit={limit}&offset={offset}"
        )
        req = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    batch = json.loads(resp.read().decode("utf-8"))
                if not isinstance(batch, list):
                    raise ValueError("Gamma API did not return an event list")
                break
            except (urllib.error.URLError, TimeoutError) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code not in {429, 500, 502, 503, 504}:
                    raise
                if attempt == 2:
                    raise
                time.sleep((15, 45)[attempt])
        if not batch:
            break
        events.extend(batch)
    return events

#读取上一期 polymarket-radar.json，计算每个事件 slug 的连续上榜天数（当天重跑保持原值，跨天则加 1）。
def load_previous_streaks(latest_path: Path, today_str: str) -> dict[str, int]:
    if not latest_path.exists():
        return {}
    try:
        data = json.loads(latest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    prev_date = data.get("reportDate")
    if prev_date not in {today_str, (date.fromisoformat(today_str) - timedelta(days=1)).isoformat()}:
        return {}
    streaks: dict[str, int] = {}
    for item in data.get("items") or []:
        slug = item.get("slug")
        if not slug:
            continue
        prev_days = int(item.get("streakDays") or 1)
        # If running again on the same day, keep existing streak count; otherwise increment by 1
        streaks[slug] = prev_days if prev_date == today_str else prev_days + 1
    return streaks

#parse_outcome_prices：将接口返回的赔率字段（兼容 JSON 字符串或列表）安全转换成浮点数列表，遇到异常值兜底为 0.0。
def parse_outcome_prices(raw: object) -> list[float]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return []
    if not isinstance(raw, list):
        return []
    out: list[float] = []
    for val in raw:
        try:
            out.append(float(val))
        except (TypeError, ValueError):
            out.append(0.0)
    return out

#检查事件标签和标题（转小写），只要命中黑名单标签或噪音关键词就直接过滤掉。
def is_excluded(title: str, tags: set[str]) -> bool:
    if tags & EXCLUDED_TAGS:
        return True
    lowered = title.lower()
    return any(sub in lowered for sub in EXCLUDED_TITLE_SUBSTRINGS)

#对原始事件去重、过滤噪音并筛掉 24 小时成交额低于 2 万美元的盘口，整理出每个事件最活跃的前 5 个子盘口与单日最大波幅（maxSwing24h），最后按 24 小时成交额倒序截取前 30 个候选。
def build_candidates(
    events: list[dict],
    prev_streaks: dict[str, int],
    max_candidates: int = 30,
    min_vol24: float = 20000.0,
) -> list[dict]:
    candidates: list[dict] = []
    seen_slugs: set[str] = set()

    for event in events:
        slug = (event.get("slug") or "").strip()
        title = (event.get("title") or "").strip()
        if not slug or not title or slug in seen_slugs:
            continue
        seen_slugs.add(slug)

        tags = {
            (t.get("label") or "").strip()
            for t in (event.get("tags") or [])
            if isinstance(t, dict) and t.get("label")
        }
        if is_excluded(title, tags):
            continue

        vol24 = float(event.get("volume24hr") or 0.0)
        if vol24 < min_vol24:
            continue

        markets_summary = []
        max_abs_swing = 0.0
        for m in event.get("markets") or []:
            if m.get("closed"):
                continue
            prices = parse_outcome_prices(m.get("outcomePrices"))
            yes_prob = round(prices[0] * 100, 1) if prices else 0.0
            change_24h = round(float(m.get("oneDayPriceChange") or 0.0) * 100, 1)
            m_vol24 = round(float(m.get("volume24hr") or 0.0))
            label = (m.get("groupItemTitle") or m.get("question") or "").strip()
            max_abs_swing = max(max_abs_swing, abs(change_24h))
            markets_summary.append(
                {
                    "label": label,
                    "probability": yes_prob,
                    "change24h": change_24h,
                    "volume24hUsd": m_vol24,
                }
            )

        if not markets_summary:
            continue

        # Sort sub-markets by 24h volume descending
        markets_summary.sort(key=lambda x: x["volume24hUsd"], reverse=True)

        candidates.append(
            {
                "slug": slug,
                "title": title,
                "polymarketUrl": f"https://polymarket.com/event/{slug}",
                "volume24hUsd": round(vol24),
                "totalVolumeUsd": round(float(event.get("volume") or 0.0)),
                "maxSwing24h": round(max_abs_swing, 1),
                "streakDays": prev_streaks.get(slug, 1),
                "tags": sorted(tags)[:6],
                "topMarkets": markets_summary[:5],
            }
        )

   # 按 24h 成交额取主力盘口，同时为高波动黑马预留保送名额（最多占 1/4，默认 4 个）
    by_volume = sorted(candidates, key=lambda x: x["volume24hUsd"], reverse=True)
    if len(by_volume) <= max_candidates:
        return by_volume

    swing_quota = min(4, max_candidates // 4)
    volume_quota = max_candidates - swing_quota

    selected = by_volume[:volume_quota]
    remaining = by_volume[volume_quota:]

    # 从剩余候选池中按 24h 绝对波幅保送黑马（排除无波动盘口）
    swing_picks = sorted(
        [c for c in remaining if (c.get("maxSwing24h") or 0) > 0],
        key=lambda x: (x.get("maxSwing24h") or 0, x["volume24hUsd"]),
        reverse=True,
    )[:swing_quota]
    selected.extend(swing_picks)

    # 若有波动的候补不足，按成交额顺延补齐到 max_candidates
    if len(selected) < max_candidates:
        picked_slugs = {c["slug"] for c in selected}
        for c in remaining:
            if c["slug"] not in picked_slugs:
                selected.append(c)
                if len(selected) >= max_candidates:
                    break

    # 最终统一按 24h 成交额倒序输出
    selected.sort(key=lambda x: x["volume24hUsd"], reverse=True)
    return selected


#解析命令行参数并按 Asia/Shanghai 时区取当天日期，串联拉取、算连续天数和筛选流程，把最终的候选 JSON 写入文件或直接打印给终端/AI 读取。
def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch filtered Polymarket radar candidates.")
    parser.add_argument(
        "--latest-json",
        default="data/polymarket-radar.json",
        help="Path to existing latest radar JSON for streak calculation.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Maximum number of filtered candidates to output.",
    )
    parser.add_argument(
        "--output",
        help="Optional file path to write JSON output (defaults to stdout).",
    )
    args = parser.parse_args()

    now_sh = datetime.now(ZoneInfo("Asia/Shanghai"))
    today_str = now_sh.strftime("%Y-%m-%d")

    prev_streaks = load_previous_streaks(Path(args.latest_json), today_str)
    raw_events = fetch_events(pages=4, limit=50)
    candidates = build_candidates(raw_events, prev_streaks, max_candidates=args.limit)

    payload = {
        "fetchedAt": now_sh.isoformat(timespec="seconds"),
        "reportDate": today_str,
        "rawEventCount": len(raw_events),
        "candidateCount": len(candidates),
        "candidates": candidates,
    }

    if len(candidates) < 6:
        raise ValueError(f"Only {len(candidates)} candidates; keep the previous packet untouched")
    # 给整份候选包固定指纹，发布时据此关联 GPT 分析和原始数字。
    payload["packetId"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")
    ).hexdigest()

    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(output)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


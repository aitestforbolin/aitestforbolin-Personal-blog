#!/usr/bin/env python3
"""Fetch and filter daily global hotspot candidates from Polymarket Gamma API."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime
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
)


def fetch_events(pages: int = 2, limit: int = 50) -> list[dict]:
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
        with urllib.request.urlopen(req, timeout=20) as resp:
            batch = json.loads(resp.read().decode("utf-8"))
            if not batch:
                break
            events.extend(batch)
    return events


def load_previous_streaks(latest_path: Path, today_str: str) -> dict[str, int]:
    if not latest_path.exists():
        return {}
    try:
        data = json.loads(latest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    prev_date = data.get("reportDate")
    streaks: dict[str, int] = {}
    for item in data.get("items") or []:
        slug = item.get("slug")
        if not slug:
            continue
        prev_days = int(item.get("streakDays") or 1)
        # If running again on the same day, keep existing streak count; otherwise increment by 1
        streaks[slug] = prev_days if prev_date == today_str else prev_days + 1
    return streaks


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


def is_excluded(title: str, tags: set[str]) -> bool:
    if tags & EXCLUDED_TAGS:
        return True
    lowered = title.lower()
    return any(sub in lowered for sub in EXCLUDED_TITLE_SUBSTRINGS)


def build_candidates(
    events: list[dict],
    prev_streaks: dict[str, int],
    max_candidates: int = 18,
    min_vol24: float = 50000.0,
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

    # Keep top candidates by 24h volume, ensuring high-swing items are preserved
    by_vol = sorted(candidates, key=lambda x: x["volume24hUsd"], reverse=True)
    return by_vol[:max_candidates]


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
        default=18,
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
    raw_events = fetch_events(pages=2, limit=50)
    candidates = build_candidates(raw_events, prev_streaks, max_candidates=args.limit)

    payload = {
        "fetchedAt": now_sh.isoformat(timespec="seconds"),
        "reportDate": today_str,
        "rawEventCount": len(raw_events),
        "candidateCount": len(candidates),
        "candidates": candidates,
    }

    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

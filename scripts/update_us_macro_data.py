#!/usr/bin/env python3
# 用途：在 GitHub Actions（非 Cloudflare 出口）按 us-macro-config.json 采集 FRED 与 ISM 实际值，生成静态快照 data/us-macro-snapshot.json。
"""Collect US macro actuals from official FRED CSV/API and ISM seed/sources into data/us-macro-snapshot.json."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "data" / "us-macro-config.json"
ISM_SEED_PATH = ROOT / "data" / "us-macro-ism-seed.json"
SNAPSHOT_PATH = ROOT / "data" / "us-macro-snapshot.json"
ISM_REPORT_BASE = "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/"

SNAPSHOT_VERSION = 9
HISTORY_LIMIT = 24
HISTORY_LIMIT_WEEKLY = 104
RETRY_DELAYS = (0, 1.5, 4.0)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def next_sync_at(checked_at: dt.datetime, schedule: dict) -> str:
    utc_hours = schedule.get("utcHours") or ([schedule["utcHour"]] if "utcHour" in schedule else [])
    utc_hours = sorted(set(int(h) for h in utc_hours))
    minute = int(schedule["utcMinute"])
    # schedule.utcWeekdays uses JS getUTCDay() convention: 0=Sun, 1=Mon, ..., 6=Sat
    js_weekdays = set(schedule["utcWeekdays"])
    for offset in range(8):
        base_day = (checked_at + dt.timedelta(days=offset)).date()
        js_day = (base_day.weekday() + 1) % 7
        if js_day not in js_weekdays:
            continue
        for hour in utc_hours:
            candidate = dt.datetime(
                base_day.year, base_day.month, base_day.day, hour, minute, tzinfo=dt.timezone.utc
            )
            if candidate > checked_at:
                return candidate.isoformat().replace("+00:00", "Z")
    raise ValueError("invalid_schedule")


def format_value(value: float, reading: dict) -> str:
    precision = int(reading["precision"])
    scale = float(reading.get("scale", 1))
    rounded = round(value * scale, precision)
    if rounded == 0:
        rounded = 0.0
    unit = reading.get("unit", "")
    suffix = "" if not unit else ("%" if unit == "%" else f" {unit}")
    prefix = "+" if reading.get("signed") and rounded > 0 else ""
    return f"{prefix}{rounded:.{precision}f}{suffix}"


def find_previous(snapshot: dict | None, metric_id: str, metric: dict, reading: dict) -> dict | None:
    if not isinstance(snapshot, dict):
        return None
    for group in snapshot.get("groups") or []:
        for m in group.get("metrics") or []:
            if m.get("id") != metric_id:
                continue
            for old in m.get("readings") or []:
                if old.get("id") != reading["id"]:
                    continue
                if (
                    m.get("seriesId") == metric["seriesId"]
                    and (m.get("subtract") or None) == (metric.get("subtract") or None)
                    and old.get("units") == reading["units"]
                    and float(old.get("scale", 1)) == float(reading.get("scale", 1))
                    and (old.get("divideBy") or None) == (reading.get("divideBy") or None)
                ):
                    return old
    return None


def fetch_fred_csv(series_id: str) -> list[tuple[str, float]]:
    """Fetch official FRED chronological observations via fredgraph.csv (no API key required)."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?{urlencode({'id': series_id})}"
    last_err = None
    for delay in RETRY_DELAYS:
        if delay:
            time.sleep(delay)
        try:
            # Do NOT spoof Mozilla/5.0 UA; FRED responds immediately to standard non-browser clients.
            req = Request(url, headers={"Accept": "text/csv,text/plain,*/*"})
            with urlopen(req, timeout=20) as resp:
                text = resp.read().decode("utf-8", errors="replace")
            rows: list[tuple[str, float]] = []
            reader = csv.reader(io.StringIO(text))
            next(reader, None)  # skip header
            for row in reader:
                if len(row) < 2:
                    continue
                d_str, v_str = row[0].strip(), row[1].strip()
                if not DATE_RE.match(d_str) or not v_str or v_str == ".":
                    continue
                try:
                    val = float(v_str)
                except ValueError:
                    continue
                if math.isfinite(val):
                    rows.append((d_str, val))
            if not rows:
                raise ValueError("no_valid_observation")
            rows.sort(key=lambda item: item[0])
            return rows
        except (HTTPError, URLError, OSError, ValueError) as exc:
            last_err = exc
    raise RuntimeError(f"fred_csv_failed:{series_id}:{last_err}")


def fetch_fred_api_lin(series_id: str, api_key: str, limit: int = 200) -> list[tuple[str, float]]:
    """Fallback to official FRED JSON API if FRED_API_KEY is configured."""
    params = urlencode({
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "sort_order": "desc",
        "limit": str(limit),
        "units": "lin",
    })
    url = f"https://api.stlouisfed.org/fred/series/observations?{params}"
    req = Request(url, headers={"Accept": "application/json"})
    with urlopen(req, timeout=20) as resp:
        payload = json.load(resp)
    rows: list[tuple[str, float]] = []
    for item in payload.get("observations") or []:
        d_str = str(item.get("date") or "").strip()
        v_str = str(item.get("value") or "").strip()
        if not DATE_RE.match(d_str) or not v_str or v_str == ".":
            continue
        try:
            val = float(v_str)
        except ValueError:
            continue
        if math.isfinite(val):
            rows.append((d_str, val))
    rows.sort(key=lambda item: item[0])
    if not rows:
        raise ValueError("no_valid_observation")
    return rows


def fetch_fred_series(series_id: str, api_key: str | None) -> list[tuple[str, float]]:
    try:
        return fetch_fred_csv(series_id)
    except Exception:
        if api_key:
            return fetch_fred_api_lin(series_id, api_key)
        raise


def transform_series(chronological: list[tuple[str, float]], units: str) -> list[tuple[str, float]]:
    """Apply FRED-compatible unit transformations and return newest-first list."""
    if units == "lin":
        return list(reversed(chronological))
    if units == "chg":
        out = [
            (chronological[i][0], chronological[i][1] - chronological[i - 1][1])
            for i in range(1, len(chronological))
        ]
        return list(reversed(out))
    if units == "pch":
        out = []
        for i in range(1, len(chronological)):
            prev = chronological[i - 1][1]
            if prev > 0:
                out.append((chronological[i][0], ((chronological[i][1] - prev) / prev) * 100.0))
        return list(reversed(out))
    if units == "pc1":
        by_date = dict(chronological)
        out = []
        for d_str, val in chronological:
            prev_year = f"{int(d_str[:4]) - 1}{d_str[4:]}"
            base = by_date.get(prev_year)
            if base is not None and base > 0:
                out.append((d_str, ((val - base) / base) * 100.0))
        return list(reversed(out))
    raise ValueError(f"unsupported_units:{units}")


def compute_revision(history: list[dict], old: dict | None) -> dict | None:
    if len(history) < 2:
        return None
    prev = history[-2]
    old_history = old.get("history") if isinstance(old, dict) and isinstance(old.get("history"), list) else []
    old_match = next((item for item in old_history if item.get("period") == prev["period"]), None)
    old_rev = old.get("revision") if isinstance(old, dict) else None
    if isinstance(old_rev, dict) and old_rev.get("period") == prev["period"] and old_rev.get("before") is not None:
        delta = round(prev["value"] - float(old_rev["before"]), 4)
        return {"period": prev["period"], "before": old_rev["before"], "after": prev["value"], "delta": delta}
    if old_match and isinstance(old_match.get("value"), (int, float)) and math.isfinite(old_match["value"]):
        delta = round(prev["value"] - float(old_match["value"]), 4)
        return {"period": prev["period"], "before": old_match["value"], "after": prev["value"], "delta": delta}
    return {"period": prev["period"], "before": None, "after": prev["value"], "delta": None}


def load_ism_seed() -> dict[str, dict[str, float]]:
    seed = {"pmi": {}, "new_orders": {}, "prices": {}}
    if not ISM_SEED_PATH.exists():
        return seed
    payload = json.loads(ISM_SEED_PATH.read_text(encoding="utf-8"))
    for key in seed:
        for item in (payload.get("series") or {}).get(key) or []:
            p = item.get("period")
            v = item.get("value")
            if isinstance(p, str) and DATE_RE.match(p) and isinstance(v, (int, float)) and math.isfinite(v):
                seed[key][p] = float(v)
    return seed


def load_ism_meta() -> dict[str, str]:
    if not ISM_SEED_PATH.exists():
        return {}
    payload = json.loads(ISM_SEED_PATH.read_text(encoding="utf-8"))
    meta: dict[str, str] = {}
    for key in ("updatedAt", "nextUpdateAt"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            meta[key] = val.strip()
    return meta


def collect_all_fred_ids(config: dict) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    for group in config["groups"]:
        for metric in group["metrics"]:
            if metric.get("source") == "ISM":
                continue
            for sid in [metric["seriesId"], *(metric.get("subtract") or [])]:
                if sid not in seen:
                    seen.add(sid)
                    ids.append(sid)
            for reading in metric["readings"]:
                div = reading.get("divideBy")
                if div and div not in seen:
                    seen.add(div)
                    ids.append(div)
    return ids


def build_snapshot(
    config: dict,
    previous: dict | None,
    ism_seed: dict[str, dict[str, float]],
    fred_pool: dict[str, list[tuple[str, float]]],
    fred_errors: dict[str, str],
    checked_at: dt.datetime,
    ism_meta: dict[str, str] | None = None,
) -> dict:
    checked_iso = checked_at.isoformat().replace("+00:00", "Z")
    next_sync = next_sync_at(checked_at, config["schedule"])
    results: list[dict] = []
    groups_out: list[dict] = []

    for group in config["groups"]:
        metrics_out = []
        for metric in group["metrics"]:
            history_limit = HISTORY_LIMIT_WEEKLY if metric.get("frequency") == "weekly" else HISTORY_LIMIT
            readings_out = []
            for reading in metric["readings"]:
                old = find_previous(previous, metric["id"], metric, reading)
                try:
                    if metric.get("source") == "ISM":
                        merged = dict(ism_seed.get(metric["ismKey"], {}))
                        for item in (old.get("history") or []) if isinstance(old, dict) else []:
                            p, v = item.get("period"), item.get("value")
                            if isinstance(p, str) and DATE_RE.match(p) and isinstance(v, (int, float)):
                                merged[p] = float(v)
                        valid = sorted(merged.items(), key=lambda kv: kv[0], reverse=True)[:history_limit]
                    elif metric.get("subtract"):
                        all_ids = [metric["seriesId"], *metric["subtract"]]
                        for sid in all_ids:
                            if sid not in fred_pool:
                                raise RuntimeError(fred_errors.get(sid, "fred_unavailable"))
                        base_list = fred_pool[metric["seriesId"]]
                        sub_maps = [dict(fred_pool[sid]) for sid in metric["subtract"]]
                        chronological = [
                            (d, v - sum(sm[d] for sm in sub_maps))
                            for d, v in base_list
                            if all(d in sm for sm in sub_maps)
                        ]
                        valid = transform_series(chronological, reading["units"])[:history_limit]
                    elif reading.get("divideBy"):
                        num_id, den_id = metric["seriesId"], reading["divideBy"]
                        if num_id not in fred_pool:
                            raise RuntimeError(fred_errors.get(num_id, "fred_unavailable"))
                        if den_id not in fred_pool:
                            raise RuntimeError(fred_errors.get(den_id, "fred_unavailable"))
                        num_list = transform_series(fred_pool[num_id], reading["units"])
                        den_map = dict(fred_pool[den_id])
                        valid = [
                            (d, v / den_map[d])
                            for d, v in num_list
                            if d in den_map and den_map[d] > 0
                        ][:history_limit]
                    else:
                        sid = metric["seriesId"]
                        if sid not in fred_pool:
                            raise RuntimeError(fred_errors.get(sid, "fred_unavailable"))
                        valid = transform_series(fred_pool[sid], reading["units"])[:history_limit]

                    if not valid:
                        raise ValueError("no_valid_observation")
                    obs_date, obs_val = valid[0]
                    if isinstance(old, dict) and old.get("period") and obs_date < old["period"]:
                        raise ValueError("older_observation")

                    scale = float(reading.get("scale", 1))
                    precision = int(reading["precision"])
                    history = [
                        {
                            "period": d,
                            "value": round(v * scale, precision + 2),
                            "actual": format_value(v, reading),
                        }
                        for d, v in reversed(valid)
                    ]
                    revision = compute_revision(history, old)
                    item = {
                        **reading,
                        "actual": format_value(obs_val, reading),
                        "value": obs_val * scale,
                        "period": obs_date,
                        "syncedAt": checked_iso,
                        "status": "ok",
                        "error": None,
                        "history": history,
                    }
                    if revision is not None:
                        item["revision"] = revision
                except Exception as exc:
                    old_val = old.get("value") if isinstance(old, dict) else None
                    old_scale = float(old.get("scale", 1)) if isinstance(old, dict) else 1.0
                    item = {
                        **reading,
                        "actual": format_value(old_val / old_scale, reading) if old_val is not None else None,
                        "value": old_val,
                        "period": old.get("period") if isinstance(old, dict) else None,
                        "syncedAt": old.get("syncedAt") if isinstance(old, dict) else None,
                        "status": "stale" if (isinstance(old, dict) and old.get("actual") is not None) else "unavailable",
                        "error": str(exc),
                        "history": old.get("history") if isinstance(old, dict) and isinstance(old.get("history"), list) else [],
                    }
                    if isinstance(old, dict) and old.get("revision"):
                        item["revision"] = old["revision"]

                readings_out.append(item)
                results.append(item)

            m_out = {
                "id": metric["id"],
                "title": metric["title"],
                "seriesId": metric["seriesId"],
                "frequency": metric.get("frequency", "monthly"),
                "dimension": metric.get("dimension"),
                "source": metric.get("source", "FRED"),
                "sourceUrl": ISM_REPORT_BASE if metric.get("source") == "ISM" else f"https://fred.stlouisfed.org/series/{metric['seriesId']}",
                "readings": readings_out,
            }
            if metric.get("subtract"):
                m_out["subtract"] = metric["subtract"]
            if metric.get("source") == "ISM" and ism_meta:
                m_out["manualMeta"] = dict(ism_meta)
            metrics_out.append(m_out)
        groups_out.append({"id": group["id"], "title": group["title"], "metrics": metrics_out})

    successful = sum(1 for r in results if r["status"] == "ok")
    available = sum(1 for r in results if r["actual"] is not None)

    # Anti-overwrite protection: if 0 readings succeeded and previous snapshot has usable data, keep previous data.
    prev_has_data = isinstance(previous, dict) and any(
        r.get("actual") is not None
        for g in (previous.get("groups") or [])
        for m in (g.get("metrics") or [])
        for r in (m.get("readings") or [])
    )
    if successful == 0 and prev_has_data:
        preserved = dict(previous)
        preserved["checkedAt"] = checked_iso
        preserved["nextSyncAt"] = next_sync
        preserved["status"] = "stale"
        preserved["error"] = "all_sources_failed"
        return preserved

    status = "healthy" if successful == len(results) else ("partial" if successful else ("stale" if available else "unavailable"))
    return {
        "schemaVersion": 3,
        "snapshotVersion": SNAPSHOT_VERSION,
        "source": "FRED",
        "schedule": config["schedule"],
        "checkedAt": checked_iso,
        "nextSyncAt": next_sync,
        "lastSuccessAt": checked_iso if successful else (previous.get("lastSuccessAt") if isinstance(previous, dict) else None),
        "lastCompleteSuccessAt": checked_iso if successful == len(results) else (previous.get("lastCompleteSuccessAt") if isinstance(previous, dict) else None),
        "status": status,
        "successfulReadings": successful,
        "totalReadings": len(results),
        "groups": groups_out,
    }


def main() -> int:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    previous = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8")) if SNAPSHOT_PATH.exists() else None
    ism_seed = load_ism_seed()
    ism_meta = load_ism_meta()
    api_key = os.getenv("FRED_API_KEY") or None
    series_ids = collect_all_fred_ids(config)

    fred_pool: dict[str, list[tuple[str, float]]] = {}
    fred_errors: dict[str, str] = {}

    def _fetch(sid: str):
        try:
            return sid, fetch_fred_series(sid, api_key), None
        except Exception as exc:
            return sid, None, str(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        for sid, data, err in pool.map(_fetch, series_ids):
            if err:
                fred_errors[sid] = err
            else:
                fred_pool[sid] = data

    snapshot = build_snapshot(config, previous, ism_seed, fred_pool, fred_errors, utc_now(), ism_meta=ism_meta)
    tmp = SNAPSHOT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(SNAPSHOT_PATH)

    print(
        f"US macro snapshot updated: status={snapshot['status']} "
        f"({snapshot['successfulReadings']}/{snapshot['totalReadings']}) "
        f"fred_ok={len(fred_pool)}/{len(series_ids)}"
    )
    if fred_errors:
        for sid, err in fred_errors.items():
            print(f"  FRED error {sid}: {err}")
    return 0 if snapshot["successfulReadings"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

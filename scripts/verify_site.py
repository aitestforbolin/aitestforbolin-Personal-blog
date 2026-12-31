#!/usr/bin/env python3
"""Deterministic full-site verifier for Bolin Brief (pure Python stdlib).

Read-only verification contract used by Antigravity's site-verify-healer skill.
Checks:
  1. Cloudflare sentinel `/health` snapshot (live mode)
  2. Live GitHub Pages routes & edge Workers (live mode)
  3. Local data/*.json integrity & freshness
  4. HTML local asset references & runbooks bundle build
  5. Existing Python & Node test suites
"""

from __future__ import annotations

import argparse
import concurrent.futures
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
SITE_BASE = "https://aitestforbolin.github.io/aitestforbolin-Personal-blog/"
SENTINEL_HEALTH_URL = "https://trigger-pm-rader.sth9z8wwrp.workers.dev/health"
USER_AGENT = "bolin-brief-site-verifier/1.0"

TIMESTAMP_KEYS = (
    "publishedAt",
    "generatedAt",
    "updatedAt",
    "updated_at",
    "lastSuccessAt",
    "checkedAt",
    "reportDate",
)

# Aligned with site/pipeline-map/pipeline-map.js and actual workflow cadences.
# max_warn_h / max_fail_h are None for manual quarterly snapshots (validity checked only).
DATA_SPECS: list[dict] = [
    {
        "id": "daily-market-status",
        "path": "data/daily-market-status.json",
        "cadence": "trading",
        "max_warn_h": 96,
        "max_fail_h": 168,
        "required_keys": ["markets", "verdict"],
    },
    {
        "id": "world-notes",
        "path": "data/world-notes.json",
        "cadence": "daily",
        "max_warn_h": 36,
        "max_fail_h": 72,
        "required_keys": ["items"],
    },
    {
        "id": "new-findings",
        "path": "data/new-findings.json",
        "cadence": "daily",
        "max_warn_h": 36,
        "max_fail_h": 72,
        "required_keys": ["editions"],
    },
    {
        "id": "x-intelligence",
        "path": "data/x-intelligence.json",
        "cadence": "daily",
        "max_warn_h": 36,
        "max_fail_h": 72,
        "required_keys": ["reportDate"],
    },
    {
        "id": "roundtable",
        "path": "data/roundtable.json",
        "cadence": "trading",
        "max_warn_h": 96,
        "max_fail_h": 168,
        "required_keys": ["episodes"],
    },
    {
        "id": "youtube-discovery",
        "path": "data/youtube-discovery.json",
        "cadence": "weekly",
        "max_warn_h": 216,
        "max_fail_h": 336,
        "required_keys": ["videos"],
    },
    {
        "id": "btc-etf-flow",
        "path": "data/btc-etf-flow.json",
        "cadence": "trading",
        "max_warn_h": 96,
        "max_fail_h": 168,
        "required_keys": ["rows"],
    },
    {
        "id": "us-macro-calendar",
        "path": "data/us-macro-calendar.json",
        "cadence": "weekly",
        "max_warn_h": 216,
        "max_fail_h": 336,
        "required_keys": ["events"],
    },
    {
        "id": "us-macro-snapshot",
        "path": "data/us-macro-snapshot.json",
        "cadence": "periodic",
        "max_warn_h": 720,
        "max_fail_h": 1080,
        "required_keys": ["checkedAt"],
    },
    {
        "id": "fed-rates-snapshot",
        "path": "data/fed-rates-snapshot.json",
        "cadence": "manual",
        "max_warn_h": None,
        "max_fail_h": None,
        "required_keys": ["policyRate", "sep"],
    },
]

LOCAL_PAGES: list[str] = [
    "site/index.html",
    "site/daily-market-status/index.html",
    "site/world-notes/index.html",
    "site/new-findings/index.html",
    "site/x-intelligence/index.html",
    "site/roundtable/index.html",
    "site/discover/index.html",
    "site/us-macro/index.html",
    "site/fed-rates/index.html",
    "site/pipeline-map/index.html",
]

LIVE_PAGES: list[str] = [
    "",
    "daily-market-status/",
    "world-notes/",
    "new-findings/",
    "x-intelligence/",
    "roundtable/",
    "discover/",
    "us-macro/",
    "fed-rates/",
    "pipeline-map/",
]

EDGE_WORKERS: list[dict] = [
    {
        "id": "update-home-yahoo-quotes",
        "url": "https://update-home-yahoo-quotes.sth9z8wwrp.workers.dev/",
        "expect_json": True,
    },
    {
        "id": "fedwatch",
        "url": "https://fedwatch.sth9z8wwrp.workers.dev/fedwatch",
        "expect_json": True,
    },
]

ASSET_REF_RE = re.compile(
    r"""<(?:script[^>]+src|link[^>]+rel=["']stylesheet["'][^>]+href|link[^>]+href=["'][^"']+["'][^>]+rel=["']stylesheet["'])\s*=?\s*["']?""",
    re.IGNORECASE,
)
SCRIPT_SRC_RE = re.compile(r"""<script\b[^>]*\bsrc=["']([^"']+)["']""", re.IGNORECASE)
STYLE_HREF_RE = re.compile(
    r"""<link\b[^>]*\brel=["']stylesheet["'][^>]*\bhref=["']([^"']+)["']|<link\b[^>]*\bhref=["']([^"']+)["'][^>]*\brel=["']stylesheet["']""",
    re.IGNORECASE,
)
MISSING_MODULE_RE = re.compile(r"ModuleNotFoundError: No module named '([^']+)'")


def extract_timestamp(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    for key in TIMESTAMP_KEYS:
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    editions = payload.get("editions")
    if isinstance(editions, list) and editions:
        first = editions[0]
        if isinstance(first, dict) and isinstance(first.get("date"), str) and first["date"].strip():
            return first["date"].strip()
    return None


def parse_timestamp(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        text = f"{text}T07:00:00+08:00"
    elif text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def check_data_files(root: Path, now: datetime) -> list[dict]:
    results = []
    for spec in DATA_SPECS:
        file_path = root / spec["path"]
        item = {
            "id": spec["id"],
            "path": spec["path"],
            "cadence": spec["cadence"],
            "status": "ok",
            "timestamp": None,
            "age_hours": None,
            "detail": "",
        }
        if not file_path.exists():
            item["status"] = "fail"
            item["detail"] = "missing file"
            results.append(item)
            continue
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except Exception as exc:
            item["status"] = "fail"
            item["detail"] = f"invalid json: {exc}"
            results.append(item)
            continue
        if not isinstance(payload, dict) or not payload:
            item["status"] = "fail"
            item["detail"] = "empty or non-object json"
            results.append(item)
            continue
        missing_keys = [k for k in spec["required_keys"] if k not in payload]
        if missing_keys:
            item["status"] = "fail"
            item["detail"] = f"missing required keys: {', '.join(missing_keys)}"
            results.append(item)
            continue

        raw_ts = extract_timestamp(payload)
        parsed = parse_timestamp(raw_ts)
        item["timestamp"] = raw_ts
        if parsed is None:
            item["status"] = "fail"
            item["detail"] = "unparseable or missing timestamp"
            results.append(item)
            continue
        age_h = round((now - parsed).total_seconds() / 3600.0, 1)
        item["age_hours"] = age_h
        max_fail = spec["max_fail_h"]
        max_warn = spec["max_warn_h"]
        if max_fail is not None and age_h > max_fail:
            item["status"] = "fail"
            item["detail"] = f"stale ({age_h}h > {max_fail}h)"
        elif max_warn is not None and age_h > max_warn:
            item["status"] = "warn"
            item["detail"] = f"aging ({age_h}h > {max_warn}h)"
        else:
            item["detail"] = f"fresh ({age_h}h)"
        results.append(item)
    return results


def check_html_assets(root: Path) -> list[dict]:
    results = []
    for rel_page in LOCAL_PAGES:
        page_path = root / rel_page
        item = {"page": rel_page, "status": "ok", "missing_assets": []}
        if not page_path.exists():
            item["status"] = "fail"
            item["missing_assets"] = [rel_page]
            results.append(item)
            continue
        html_text = page_path.read_text(encoding="utf-8", errors="replace")
        refs: list[str] = []
        refs.extend(SCRIPT_SRC_RE.findall(html_text))
        for m1, m2 in STYLE_HREF_RE.findall(html_text):
            refs.append(m1 or m2)
        for ref in refs:
            clean = ref.split("?", 1)[0].split("#", 1)[0].strip()
            if not clean or clean.startswith(("http://", "https://", "//", "data:", "{{")):
                continue
            site_root = root / "site"
            target = (site_root / clean.lstrip("/")) if clean.startswith("/") else (page_path.parent / clean)
            if not target.resolve().exists():
                item["missing_assets"].append(ref)
        if item["missing_assets"]:
            item["status"] = "fail"
        results.append(item)
    return results


def check_runbooks_bundle(root: Path) -> dict:
    script = root / "scripts/build_runbooks_bundle.py"
    if not script.exists():
        return {"status": "fail", "detail": "scripts/build_runbooks_bundle.py missing"}
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        tmp_out = Path(tf.name)
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--output", str(tmp_out)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            return {"status": "fail", "detail": err[:300]}
        bundle = json.loads(tmp_out.read_text(encoding="utf-8"))
        count = len(bundle.get("runbooks") or [])
        if count == 0:
            return {"status": "fail", "detail": "runbooks bundle empty"}
        return {"status": "ok", "count": count, "detail": f"{count} runbooks built cleanly"}
    except Exception as exc:
        return {"status": "fail", "detail": str(exc)}
    finally:
        tmp_out.unlink(missing_ok=True)


def http_fetch(url: str, timeout: int = 15) -> tuple[int | None, str, str | None]:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, body, None
    except HTTPError as err:
        return err.code, "", f"HTTP {err.code}"
    except (URLError, TimeoutError, OSError) as err:
        return None, "", str(err)


def check_sentinel(sentinel_url: str) -> dict:
    status, body, err = http_fetch(sentinel_url, timeout=20)
    if err or status != 200:
        return {
            "status": "warn",
            "url": sentinel_url,
            "detail": err or f"HTTP {status}",
            "payload": None,
        }
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        return {"status": "fail", "url": sentinel_url, "detail": f"invalid json: {exc}", "payload": None}
    overall = payload.get("overall") or payload.get("status") or "unknown"
    mapped = "ok" if overall in {"ok", "ready"} else ("warn" if overall == "warn" else "fail")
    return {"status": mapped, "url": sentinel_url, "detail": overall, "payload": payload}


def check_live_endpoints(site_base: str) -> dict:
    page_targets = [(p or "/", f"{site_base.rstrip('/')}/{p}") for p in LIVE_PAGES]

    def probe_page(entry: tuple[str, str]) -> dict:
        label, url = entry
        code, body, err = http_fetch(url, timeout=15)
        if err or code != 200:
            return {"page": label, "url": url, "status": "fail", "http_status": code, "detail": err or f"HTTP {code}"}
        if len(body.strip()) < 200 or "<html" not in body.lower():
            return {"page": label, "url": url, "status": "fail", "http_status": code, "detail": "unexpected short/non-html body"}
        return {"page": label, "url": url, "status": "ok", "http_status": code, "detail": "ok"}

    def probe_worker(spec: dict) -> dict:
        code, body, err = http_fetch(spec["url"], timeout=15)
        if err or code != 200:
            return {"id": spec["id"], "url": spec["url"], "status": "fail", "http_status": code, "detail": err or f"HTTP {code}"}
        if spec.get("expect_json"):
            try:
                parsed = json.loads(body)
                if not parsed:
                    return {"id": spec["id"], "url": spec["url"], "status": "fail", "http_status": code, "detail": "empty json"}
            except json.JSONDecodeError as exc:
                return {"id": spec["id"], "url": spec["url"], "status": "fail", "http_status": code, "detail": f"invalid json: {exc}"}
        return {"id": spec["id"], "url": spec["url"], "status": "ok", "http_status": code, "detail": "ok"}

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        pages = list(pool.map(probe_page, page_targets))
        workers = list(pool.map(probe_worker, EDGE_WORKERS))
    return {"pages": pages, "workers": workers}


def run_repo_tests(root: Path) -> dict:
    tests_dir = root / "tests"
    py_files = sorted(p for p in tests_dir.glob("test_*.py") if p.name != "test_verify_site.py")
    mjs_files = sorted(tests_dir.glob("*.mjs"))

    py_results = []
    for pf in py_files:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", str(pf)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0:
            py_results.append({"file": pf.name, "status": "ok", "detail": "passed"})
        else:
            combined = f"{proc.stdout}\n{proc.stderr}"
            mod_match = MISSING_MODULE_RE.search(combined)
            if mod_match:
                py_results.append(
                    {
                        "file": pf.name,
                        "status": "skipped_env_dep",
                        "detail": f"missing optional python module: {mod_match.group(1)}",
                    }
                )
            else:
                tail = combined.strip().splitlines()[-8:]
                py_results.append({"file": pf.name, "status": "fail", "detail": " | ".join(tail)[:400]})

    mjs_results = []
    for mf in mjs_files:
        proc = subprocess.run(
            ["node", "--test", str(mf)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0:
            mjs_results.append({"file": mf.name, "status": "ok", "detail": "passed"})
        else:
            tail = f"{proc.stdout}\n{proc.stderr}".strip().splitlines()[-8:]
            mjs_results.append({"file": mf.name, "status": "fail", "detail": " | ".join(tail)[:400]})

    return {"python": py_results, "node": mjs_results}


def build_report(
    root: Path = ROOT,
    *,
    offline: bool = False,
    skip_tests: bool = False,
    site_base: str = SITE_BASE,
    sentinel_url: str = SENTINEL_HEALTH_URL,
    now: datetime | None = None,
) -> dict:
    now_utc = now or datetime.now(timezone.utc)
    issues: list[dict] = []

    data_checks = check_data_files(root, now_utc)
    for item in data_checks:
        if item["status"] in {"fail", "warn"}:
            issues.append(
                {
                    "severity": item["status"],
                    "category": "data",
                    "target": item["path"],
                    "message": item["detail"],
                    "suggested_level": "L0" if "stale" in item["detail"] or "aging" in item["detail"] else "L1",
                }
            )

    asset_checks = check_html_assets(root)
    for item in asset_checks:
        if item["status"] == "fail":
            issues.append(
                {
                    "severity": "fail",
                    "category": "html_assets",
                    "target": item["page"],
                    "message": f"missing local assets: {', '.join(item['missing_assets'])}",
                    "suggested_level": "L1",
                }
            )

    runbooks_check = check_runbooks_bundle(root)
    if runbooks_check["status"] == "fail":
        issues.append(
            {
                "severity": "fail",
                "category": "runbooks",
                "target": "工作流说明书/",
                "message": runbooks_check["detail"],
                "suggested_level": "L1",
            }
        )

    sentinel_check = None
    live_checks = None
    if not offline:
        sentinel_check = check_sentinel(sentinel_url)
        if sentinel_check["status"] == "fail":
            issues.append(
                {
                    "severity": "fail",
                    "category": "sentinel",
                    "target": sentinel_url,
                    "message": f"Cloudflare sentinel reported fail: {sentinel_check['detail']}",
                    "suggested_level": "L1",
                }
            )
        elif sentinel_check["status"] == "warn":
            issues.append(
                {
                    "severity": "warn",
                    "category": "sentinel",
                    "target": sentinel_url,
                    "message": sentinel_check["detail"],
                    "suggested_level": "L0",
                }
            )

        live_checks = check_live_endpoints(site_base)
        for p in live_checks["pages"]:
            if p["status"] == "fail":
                issues.append(
                    {
                        "severity": "fail",
                        "category": "live_page",
                        "target": p["url"],
                        "message": p["detail"],
                        "suggested_level": "L1",
                    }
                )
        for w in live_checks["workers"]:
            if w["status"] == "fail":
                issues.append(
                    {
                        "severity": "fail",
                        "category": "edge_worker",
                        "target": w["id"],
                        "message": w["detail"],
                        "suggested_level": "L2",
                    }
                )

    test_checks = None
    if not skip_tests:
        test_checks = run_repo_tests(root)
        for group_name, entries in test_checks.items():
            for entry in entries:
                if entry["status"] == "fail":
                    issues.append(
                        {
                            "severity": "fail",
                            "category": f"test_{group_name}",
                            "target": entry["file"],
                            "message": entry["detail"],
                            "suggested_level": "L1",
                        }
                    )

    has_fail = any(i["severity"] == "fail" for i in issues)
    has_warn = any(i["severity"] == "warn" for i in issues)
    overall = "fail" if has_fail else ("warn" if has_warn else "ok")

    return {
        "checkedAt": now_utc.isoformat(),
        "overall": overall,
        "failCount": sum(1 for i in issues if i["severity"] == "fail"),
        "warnCount": sum(1 for i in issues if i["severity"] == "warn"),
        "issues": issues,
        "sentinel": sentinel_check,
        "data": data_checks,
        "htmlAssets": asset_checks,
        "runbooks": runbooks_check,
        "live": live_checks,
        "tests": test_checks,
    }


def print_human_summary(report: dict) -> None:
    print(f"[verify_site] overall={report['overall'].upper()} fails={report['failCount']} warns={report['warnCount']} at={report['checkedAt']}")
    if report["sentinel"] is not None:
        print(f"  - Cloudflare sentinel: {report['sentinel']['status']} ({report['sentinel']['detail']})")
    data_ok = sum(1 for d in report["data"] if d["status"] == "ok")
    print(f"  - Local data files: {data_ok}/{len(report['data'])} ok")
    assets_ok = sum(1 for a in report["htmlAssets"] if a["status"] == "ok")
    print(f"  - HTML local assets: {assets_ok}/{len(report['htmlAssets'])} ok")
    print(f"  - Runbooks bundle: {report['runbooks']['status']} ({report['runbooks'].get('detail', '')})")
    if report["live"] is not None:
        p_ok = sum(1 for p in report["live"]["pages"] if p["status"] == "ok")
        w_ok = sum(1 for w in report["live"]["workers"] if w["status"] == "ok")
        print(f"  - Live pages: {p_ok}/{len(report['live']['pages'])} ok | Edge workers: {w_ok}/{len(report['live']['workers'])} ok")
    if report["tests"] is not None:
        py = report["tests"]["python"]
        nd = report["tests"]["node"]
        py_ok = sum(1 for x in py if x["status"] == "ok")
        py_skip = sum(1 for x in py if x["status"] == "skipped_env_dep")
        nd_ok = sum(1 for x in nd if x["status"] == "ok")
        print(f"  - Tests: python {py_ok}/{len(py)} ok (env-skipped {py_skip}) | node {nd_ok}/{len(nd)} ok")
    if report["issues"]:
        print("Issues:")
        for issue in report["issues"]:
            print(f"  [{issue['severity'].upper()}][{issue['suggested_level']}] {issue['category']} {issue['target']}: {issue['message']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Bolin Brief site health and contracts.")
    parser.add_argument("--offline", action="store_true", help="Skip live HTTP, Cloudflare sentinel, and edge Worker probes.")
    parser.add_argument("--skip-tests", action="store_true", help="Skip running tests/*.py and tests/*.mjs.")
    parser.add_argument("--json", action="store_true", help="Print full structured JSON report.")
    parser.add_argument("--sentinel-url", default=SENTINEL_HEALTH_URL, help="Cloudflare sentinel /health URL.")
    parser.add_argument("--site-base", default=SITE_BASE, help="Live GitHub Pages base URL.")
    args = parser.parse_args(argv)

    report = build_report(
        ROOT,
        offline=args.offline,
        skip_tests=args.skip_tests,
        site_base=args.site_base,
        sentinel_url=args.sentinel_url,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human_summary(report)
    return 1 if report["overall"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())

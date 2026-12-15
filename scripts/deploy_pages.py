#!/usr/bin/env python3
# 用途：只调用一次统一 Pages 工作流，并按唯一请求与运行 ID 等待该次部署结果。
"""Dispatch the single Pages publisher and wait for this request, never /latest."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

WORKFLOW = "deploy-pages.yml"
SHA = re.compile(r"[0-9a-f]{40}")
REQUEST_ID = re.compile(r"[A-Za-z0-9_.-]{1,120}")


def api(url, token, method="GET", payload=None):
    """GET 遇到短暂网络故障可重试；POST 不自动重发，防止重复部署。"""
    for attempt in range(3 if method == "GET" else 1):
        request = Request(
            url, method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": f"Bearer {token}",
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28",
                     "User-Agent": "Unified-Pages-Publisher",
                     "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=30) as response:
                body = response.read()
                return json.loads(body) if body else {}
        except (HTTPError, URLError, TimeoutError) as error:
            retryable = not isinstance(error, HTTPError) or error.code in {429, 500, 502, 503, 504}
            if method == "GET" and retryable and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            code = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
            raise RuntimeError(f"GitHub Actions API failed: {code}") from error


def find_run(base, token, request_id):
    """用 run-name 中的唯一请求号查找，排除同一时间其他栏目及旧部署。"""
    title = f"Pages / {request_id}"
    for page in range(1, 4):
        query = urlencode({"event": "workflow_dispatch", "branch": "main", "per_page": 100, "page": page})
        runs = api(f"{base}/actions/workflows/{WORKFLOW}/runs?{query}", token).get("workflow_runs", [])
        matches = [run for run in runs if run.get("display_title") == title]
        if matches:
            return min(matches, key=lambda run: run["id"])
        if len(runs) < 100:
            break
    return None


def deploy(repository, token, commit, request_id, timeout=1800):
    """所有成品提交后调用；重试同一请求会复用已有 run，不重复 dispatch。"""
    if not SHA.fullmatch(commit):
        raise ValueError("Pages requires a full 40-character target commit")
    if not REQUEST_ID.fullmatch(request_id):
        raise ValueError("Invalid Pages request ID")
    base = f"https://api.github.com/repos/{repository}"
    deadline = time.monotonic() + timeout
    run = find_run(base, token, request_id)
    dispatch_error = None
    if run is None:
        try:
            api(f"{base}/actions/workflows/{WORKFLOW}/dispatches", token, "POST",
                {"ref": "main", "inputs": {"request_id": request_id, "commit": commit}})
        except RuntimeError as error:
            # 响应丢失不代表未启动；继续查找同一请求，绝不盲目再 POST。
            dispatch_error = error
    discovery_deadline = min(deadline, time.monotonic() + 120)
    while run is None and time.monotonic() < discovery_deadline:
        run = find_run(base, token, request_id)
        if run is None:
            time.sleep(5)
    if run is None:
        raise RuntimeError(f"Pages request {request_id} has no run; {dispatch_error or 'dispatch registration timed out'}")
    run_id = run["id"]
    run_url = f"https://github.com/{repository}/actions/runs/{run_id}"
    print(f"Pages request {request_id}: {run_url}", flush=True)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"run_id={run_id}\nrun_url={run_url}\n")
    while time.monotonic() < deadline:
        result = api(f"{base}/actions/runs/{run_id}", token)
        if result.get("display_title") != f"Pages / {request_id}" or result.get("head_branch") != "main":
            raise RuntimeError(f"Pages run identity mismatch: {run_url}")
        if result.get("status") == "completed":
            if result.get("conclusion") != "success":
                raise RuntimeError(f"Pages deployment {result.get('conclusion')}: {run_url}")
            comparison = api(f"{base}/compare/{commit}...{result['head_sha']}", token)
            if comparison.get("status") not in {"ahead", "identical"}:
                raise RuntimeError(f"Pages run does not contain target commit {commit}: {run_url}")
            print(f"Pages deployment confirmed for target {commit}: {run_url}", flush=True)
            return run_id
        time.sleep(10)
    raise RuntimeError(f"Timed out waiting for Pages deployment (including queue): {run_url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default=None)
    parser.add_argument("--request-id", default=None)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    commit = args.commit or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    request_id = args.request_id or (
        f"run-{os.environ['GITHUB_RUN_ID']}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
        if os.environ.get("GITHUB_RUN_ID") else f"manual-{uuid.uuid4().hex}"
    )
    token = os.environ.get("GH_TOKEN") or os.environ["GITHUB_TOKEN"]
    deploy(os.environ["GITHUB_REPOSITORY"], token, commit, request_id, args.timeout)


if __name__ == "__main__":
    main()

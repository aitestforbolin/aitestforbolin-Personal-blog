#!/usr/bin/env python3
"""Explicitly rebuild the existing branch-published Pages site after a bot commit."""
import json
import os
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

def api(url, token, method="GET"):
    request = Request(url, method=method, data=b"{}" if method == "POST" else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Market-Briefing-Publisher",
                 "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Pages API returned HTTP {error.code}") from error

def deploy(repository, token, commit, timeout=600):
    base = f"https://api.github.com/repos/{repository}"
    result = api(base + "/pages/builds", token, "POST")
    build_url = result.get("url") or base + "/pages/builds/latest"
    if not build_url.startswith(base + "/pages/builds/"):
        raise RuntimeError("Unexpected Pages build URL")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        build = api(build_url, token)
        built_commit = build.get("commit")
        matching = built_commit == commit
        if built_commit and not matching and build.get("status") == "built":
            # Other website jobs may advance main while the build is queued.
            comparison = api(base + f"/compare/{commit}...{built_commit}", token)
            matching = comparison.get("status") in {"ahead", "identical"}
        if build.get("status") == "built" and matching:
            print(f"Pages deployment completed for {built_commit}")
            return built_commit
        if build.get("status") == "errored" and matching:
            raise RuntimeError("Pages deployment failed: " + str((build.get("error") or {}).get("message", "unknown")))
        time.sleep(10)
    raise RuntimeError("Timed out waiting for the requested Pages deployment")

def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GITHUB_TOKEN"]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    deploy(repository, token, commit)

if __name__ == "__main__":
    main()

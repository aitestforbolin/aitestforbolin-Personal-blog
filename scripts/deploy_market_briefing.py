#!/usr/bin/env python3
"""在机器人（bot）提交代码后，显式触发基于分支发布的 GitHub Pages 站点重新构建。"""

import json
import os
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def api(url, token, method="GET"):
    """封装 GitHub REST API 请求（纯标准库实现，不依赖 requests）"""
    request = Request(
        url,
        method=method,
        # POST 请求时附带一个空 JSON 对象 {}，GET 请求不带 body
        data=b"{}" if method == "POST" else None,
        headers={
            "Authorization": f"Bearer {token}",          # 使用 Token 进行身份认证
            "Accept": "application/vnd.github+json",     # 指定返回 GitHub JSON 格式
            "X-GitHub-Api-Version": "2022-11-28",        # 锁定 API 版本
            "User-Agent": "Market-Briefing-Publisher",   # GitHub API 强制要求携带 User-Agent
            "Content-Type": "application/json",
        },
    )
    try:
        # 发起请求，单次请求超时时间设为 30 秒，并把返回的 JSON 解析成字典
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        # 如果返回 4xx/5xx 状态码，直接抛出异常中断流程
        raise RuntimeError(f"Pages API returned HTTP {error.code}") from error


def deploy(repository, token, commit, timeout=600):
    """触发 Pages 构建并轮询状态，默认最多等待 600 秒（10 分钟）"""
    base = f"https://api.github.com/repos/{repository}"

    # 1. 发送 POST 请求，手动触发一次新的 Pages 构建
    result = api(base + "/pages/builds", token, "POST")

    # GitHub 返回的构建 URL 可能是带仓库 ID 的格式，这里固定轮询官方标准的 latest 接口
    build_url = base + "/pages/builds/latest"
    deadline = time.monotonic() + timeout  # 计算截止时间戳（使用单调时钟，不受系统时间跳变影响）

    # 2. 在超时前循环检查最新一次构建的状态
    while time.monotonic() < deadline:
        build = api(build_url, token)
        built_commit = build.get("commit")  # 获取当前最新构建对应的 commit 哈希
        matching = built_commit == commit   # 判断它是不是我们刚才提交的那个 commit

        # 情况处理：排队构建期间，可能有其他自动化任务又往 main 分支推了新提交
        # 如果最新构建已经完成（built），但 commit 哈希对不上，就调 compare 接口对比新旧关系
        if built_commit and not matching and build.get("status") == "built":
            comparison = api(base + f"/compare/{commit}...{built_commit}", token)
            # 只要已上线的 commit 比我们更新（ahead）或完全一致（identical），就说明我们的改动已经包含在内
            matching = comparison.get("status") in {"ahead", "identical"}

        # 构建成功且确认包含本次提交：打印日志并结束函数
        if build.get("status") == "built" and matching:
            print(f"Pages deployment completed for {built_commit}")
            return built_commit

        # 构建失败且对应的就是本次提交：提取错误信息并抛出异常
        if build.get("status") == "errored" and matching:
            raise RuntimeError(
                "Pages deployment failed: "
                + str((build.get("error") or {}).get("message", "unknown"))
            )

        # 还没构建完，休眠 10 秒后再查一次
        time.sleep(10)

    # 超过 10 分钟还没看到成功的构建，抛出超时错误
    raise RuntimeError("Timed out waiting for the requested Pages deployment")


def main():
    # 从 GitHub Actions 环境变量中读取仓库名（如 user/repo）和访问令牌
    repository = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GITHUB_TOKEN"]
    # 执行 git 命令，获取当前本地最新提交（HEAD）的完整 commit 哈希
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    # 执行触发与轮询部署
    deploy(repository, token, commit)


if __name__ == "__main__":
    main()

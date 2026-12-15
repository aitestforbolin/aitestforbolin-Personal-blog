// 用途：每天北京时间08:00启动 GitHub PM 采集，不承担分析与内容发布。
const ENDPOINT = "https://api.github.com/repos/aitestforbolin/aitestforbolin-Personal-blog/actions/workflows/collect-polymarket-radar.yml/dispatches";

export default {
  async scheduled(event, env) {
    if (!env.GITHUB_TOKEN) throw new Error("Missing GITHUB_TOKEN secret");
    const response = await fetch(ENDPOINT, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "polymarket-cloudflare-cron"
      },
      body: JSON.stringify({ref: "main"})
    });
    if (response.status !== 204) {
      throw new Error(`PM collection dispatch failed: HTTP ${response.status}`);
    }
    console.log("PM collection dispatched", new Date(event.scheduledTime).toISOString());
  }
};

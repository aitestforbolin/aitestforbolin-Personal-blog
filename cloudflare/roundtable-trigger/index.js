// 用途：由Cloudflare工作日16:00（北京时间）触发GitHub圆桌素材采集，不承担内容生成。
const ENDPOINT = "https://api.github.com/repos/aitestforbolin/aitestforbolin-Personal-blog/actions/workflows/build-roundtable-packet.yml/dispatches";

export default {
  async scheduled(event, env, ctx) {
    const date = new Date(event.scheduledTime);
    const weekday = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Shanghai", weekday: "short"
    }).format(date);
    if (weekday === "Sat" || weekday === "Sun") return;
    if (!env.GITHUB_TOKEN) throw new Error("Missing GITHUB_TOKEN secret");

    const response = await fetch(ENDPOINT, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "roundtable-cloudflare-cron"
      },
      body: JSON.stringify({
        ref: "main",
        inputs: { max_yt_gemini: "6", retry_failed: "false", commit_results: "true" }
      })
    });
    if (response.status !== 204) {
      const body = (await response.text()).slice(0, 250);
      throw new Error(`Roundtable workflow dispatch failed (${response.status}): ${body}`);
    }
    console.log("Roundtable packet workflow dispatched");
  }
};

// 用途：用一条 Cron 分时触发 PM 与圆桌采集，释放一个 Cloudflare 定时名额。
const REPOSITORY = "aitestforbolin/aitestforbolin-Personal-blog";
const JOBS = [
  { id: "polymarket", workflow: "collect-polymarket-radar.yml", utcHour: 0, inputs: {}, schedule: "每天北京时间08:00" },
  { id: "roundtable", workflow: "build-roundtable-packet.yml", utcHour: 8, weekdays: [1, 2, 3, 4, 5], inputs: { max_yt_gemini: "6" }, schedule: "周一至周五北京时间16:00" },
];

// 使用计划触发时间分发；平台稍晚执行时，不会因为当前时间改变而选错任务。
export function dueJobs(scheduledTime) {
  const date = new Date(scheduledTime);
  if (!Number.isFinite(date.getTime()) || date.getUTCMinutes() !== 0) return [];
  return JOBS.filter(job => job.utcHour === date.getUTCHours()
    && (!job.weekdays || job.weekdays.includes(date.getUTCDay())));
}

export default {
  async scheduled(event, env) {
    const jobs = dueJobs(event.scheduledTime);
    if (!jobs.length) return;
    if (!env.GITHUB_TOKEN) throw new Error("Missing GITHUB_TOKEN secret");
    for (const job of jobs) {
      const endpoint = `https://api.github.com/repos/${REPOSITORY}/actions/workflows/${job.workflow}/dispatches`;
      const response = await fetch(endpoint, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "Content-Type": "application/json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "pm-roundtable-cloudflare-cron",
        },
        body: JSON.stringify({ ref: "main", inputs: job.inputs }),
      });
      if (response.status !== 204) {
        if (response.body) await response.body.cancel();
        throw new Error(`${job.id} dispatch failed: HTTP ${response.status}`);
      }
      console.log(JSON.stringify({ event: "collection_dispatched", job: job.id, scheduledAt: new Date(event.scheduledTime).toISOString() }));
    }
  },
  async fetch(request) {
    if (!["GET", "HEAD"].includes(request.method)) return new Response("Method not allowed", { status: 405 });
    // 访问地址只查看计划，不触发真实生产任务。
    return new Response(request.method === "HEAD" ? null : JSON.stringify({
      status: "ready", cron: "0 0,8 * * *", timeZone: "UTC", jobs: JOBS.map(({ id, workflow, schedule }) => ({ id, workflow, schedule })),
    }), { headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" } });
  },
};

# 新发现

《新发现》显示在 Bolin Brief 首页底部，正文与全部往期归档位于 `new-findings/`。主数据文件为 `data/new-findings.json`，同时自动生成索引 `data/new-findings/index.json` 与每期独立归档 `data/new-findings/archive/<期号>.json`。首页自动渲染最新一期的完整文章并提供「进入往期归档」按钮，归档页支持按分类筛选、关键词搜索与上下期翻阅。

## 每日自动发布

- **排程**：每日北京时间 `07:00` 由云端 Agent 按 [`.agents/skills/new-findings-publisher/SKILL.md`](../.agents/skills/new-findings-publisher/SKILL.md) 执行。
- **核心边界**：
  1. 避开求职、赚钱等高频焦虑重力井，轮换探索语言与阅读、运动与身体、思维与棋艺、创作与表达、日常工具、存量权益、研究信源与生活认知等维度；
  2. 严禁推荐需要写代码或折腾运维的方案，只选非程序员 10–15 分钟内低门槛可试的内容；
  3. 严格公开脱敏：公开发布的正文不泄露任何私人笔记、个人信息或私密账号细节；
  4. 每次提交前须通过 `python3 new-findings/check.py data/new-findings.json --previous /tmp/nf-previous.json --sync-archive` 校验并同步归档；云端 Agent 将结果推送至专用中继分支 `nf-publish`，由 `.github/workflows/publish-new-findings.yml` 在最新 `main` 上二次校验合入，并调用 `scripts/deploy_pages.py` 触发统一 `.github/workflows/deploy-pages.yml` 自动建站发布。

## 数据结构

每期包含 1 篇完整短文（同时兼容旧版多条 `details` 结构）：

```json
{
  "editions": [
    {
      "id": "2026-12-17-01",
      "date": "2026-12-17",
      "items": [
        {
          "id": "topic-slug",
          "category": "语言与阅读",
          "reading_minutes": 3,
          "title": "文章标题",
          "summary": "60–110 字导语",
          "evidence": "多人独立实测",
          "sections": [
            {
              "heading": "小节标题",
              "paragraphs": ["正文段落一", "正文段落二"]
            }
          ],
          "caveats": ["适用边界与泼冷水提醒"],
          "next_step": ["10 分钟内可做的最小验证步骤"],
          "sources": [{ "title": "一手来源标题", "url": "https://example.com" }]
        }
      ]
    }
  ]
}
```

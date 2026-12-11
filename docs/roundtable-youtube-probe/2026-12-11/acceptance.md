# 三频道采集与缓存验收（2026-12-11）

新配置的 YOUTUBE_API_KEY 已验证可用，旧的元数据鉴权阻塞解除。当前仍只在测试分支运行，未合并 main。

| 指标 | 首轮 | 重跑 |
| --- | ---: | ---: |
| 发现视频 | 16 | 17 |
| 排除≤180秒视频 | 12 | 12 |
| 本次新提炼视频 | 4 | 0 |
| 本次 Gemini 调用 | 12 | 0 |
| 缓存命中 | 0 | 3 |
| 本次输入 Token | 1,049,181 | 0 |
| 本次输出 Token | 10,875 | 0 |
| 当日累计使用视频额度 | 4 / 6 | 4 / 6 |

首轮：https://github.com/aitestforbolin/aitestforbolin-Personal-blog/actions/runs/48691801381

重跑：https://github.com/aitestforbolin/aitestforbolin-Personal-blog/actions/runs/48694383695

## 提炼结果与限制

首轮四条长视频：一条完整、两条部分完成、一条失败。六个切片可用、六个切片因返回校验未通过而弃用。旧记录只保存了 ValueError 和实际用量，没有保存不合规内容，所以不能确定具体是 JSON、字段、结束原因还是时间戳问题。此次没有据此猜原因、改提示词或追加旧切片模型调用。

已补充今后逐段的 validationErrors、finishReasons、JSON错误类别及不合规原始返回，仅写入提炼缓存，不进入可用候选观点。23项本地与Actions测试通过，覆盖新诊断记录的保存及隔离。

重跑复用三条 ok/partial 缓存，其 outline/evidence/timestamps 与首轮逐条一致。首轮失败视频当天不自动重试，状态转为 skipped；新出现一条三個水槍手视频无法获取有限时长，明确 failed，未调用 Gemini。当天额度、调用累计和Token累计完全保留。

本轮通过的是元数据读取、短视频过滤、缓存复用、每日额度保留和输出提交。不能据此声称所有视频完整提炼通过，也不能把 YouTube 论据视为已核实事实。

## 当前配置

王剑、五岳散人、三個水槍手三个频道；严格过去24小时；≤180秒不进入写稿候选；每日默认六条新视频；Flash-Lite每段最长20分钟、完成后间隔65秒；30分钟Actions超时、1440秒软预算；十天缓存。

下游发布器目前只接受 morning/evening/pilot，仍待完成 daily兼容、永久Markdown文稿、音频滚动清理、RSS与前端改造，之后再接入Worker调度。

结构化结果与工件摘要：[acceptance.json](acceptance.json)。

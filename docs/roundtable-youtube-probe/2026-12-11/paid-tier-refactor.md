# 圆桌采集付费层精简重构（2026-12-11）

本轮以 main 的 `.github/workflows/test-single-youtube.yml` 为调用参考，修改现有测试分支的采集器。用户已确认 Tier 1 与84分钟整条方案验证通过；本轮仅离线检查，没有启动 Actions、模型调用、账号或计费设置变更。

## 文件与关键行为

- `.github/workflows/build-roundtable-packet.yml`：增加 UTC `0 8 * * 1-5`，北京时间工作日16:00；周末手动触发也跳过。新增布尔 `retry_failed=false`，保留可选定向视频ID。定时触发默认提交结果，手动仍可关闭提交。删除24分钟软预算，硬超时由30扩大为180分钟，容纳600秒HTTP与串行重试。每日上限默认6、最高8，0保留为仅发现诊断。
- `scripts/roundtable_youtube.py`：锁定 `gemini-4-hydrogen` 的 `models.generate_content`，Flex、MEDIUM、600000ms超时。SDK隐式重试关闭；只对429/503退避15/30秒，最多两次重试，序列 Flex → Flex → Standard。401/403停止后续调用；其他错误记录失败，不盲目重复。
- 音频优先：`content_layers=["AUDIO"]`，输入不足1000 Token视为未读取；SDK能力检查或明确的音频层不支持错误触发低帧率降级。降级使用 `fps=0.1` 与 `MEDIA_RESOLUTION_LOW`。视频不可访问等400错误不会被误判为音频层不支持。
- 时长≤150分钟一次整条，不设置剪裁起止；仅>150分钟均分两段并使用原视频绝对时间。两段必须全部成功才返回ok；任一失败则failed、公开数组为空。删除旧20分钟切片复用/拼接与partial输出；超长两段仅做必要顺序串联。视频间等待4秒。
- URL统一转为 `https://www.youtube.com/watch?v={video_id}`，去除定位、列表及分享参数。
- `scripts/build_roundtable_packet.py`：每次通过独立的YouTube Data API密钥重查全部候选状态，防止旧时长缓存绕过直播检查；过滤≤900秒视频，live/upcoming暂缓，刚下播时长未就绪可后续补录。元数据最多查3次、只补查缺失项，不调用Gemini、不占视频额度、不写failed禁重试缓存。取消HTML时长推测回退。统计videosWithDuration累计所有批次；incompleteReason覆盖各失败/暂缓视频原因。
- `scripts/roundtable_youtube_prompt.py`：保留只取作者观点、硬事实交新闻正文的边界；取消partial契约并提升缓存版本。
- `tests/test_roundtable_packet.py` 和 `tests/test_roundtable_paid_workflow.py`：离线模拟SDK、HTTP状态、统计、缓存、素材包集成及工作流Shell。

## 缓存与统计

保留十天缓存、北京时间每日唯一视频额度、请求前持久化占位。已发出的失败请求仍计数；手动retry_failed只解除当天失败禁重试，不清零已用额度，成功缓存优先复用。旧模型或旧partial缓存不能直接充当新版完整提炼结果，历史用量不清零。

每次请求日志和缓存记录requested_service_tier、service_tier、service_tier_source、mode_used、total_token_count。服务端未返回tier时明确标为“request (response omitted tier)”，不声称已经确认计费层级。Token使用服务端total_token_count，包含thinking；音频探测后降级的两次返回用量都累计。错误请求未返回usage时以unknownUsageCalls单独计数，不能把已知Token合计当成最终账单。

下游候选继续提供publishedAt、extractStatus、extractError、outline、evidence、timestamps；仅新增执行统计。RSS解析、正文直摘、回退与去重逻辑未更改；发布器、文稿留档、音频、前端均未修改。

## 验证与上线状态

30项离线测试通过；SDK 3.9.0实际类型构造验证通过（AUDIO、Flex、MEDIUM、低分辨率、600秒HTTP）；YAML解析、所有嵌入Bash语法、Python编译与pip依赖检查通过。测试未发出真实API请求，不构成本轮付费模型在线验收。

改动继续保留在PR #59测试分支，未合并main。GitHub schedule只在默认分支生效，因此此时尚未开启正式定时采集。本轮未修改Cloudflare或新增第二个定时触发器。

官方参数参考：
- https://ai.google.dev/gemini-api/docs/flex-inference
- https://docs.cloud.google.com/gemini/platform/models/capabilities/video-understanding

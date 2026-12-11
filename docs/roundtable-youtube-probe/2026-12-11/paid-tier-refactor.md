# 圆桌采集最终方案（2026-12-11）

本文件替代上一版“三频道 / MEDIUM / AUDIO优先”说明。调用参考仍为 main 的 `.github/workflows/test-single-youtube.yml`。本轮只改代码并做离线验收，没有启动工作流或真实Gemini提炼。

## 文件与关键差异

| 文件 | 最终行为 |
| --- | --- |
| data/roundtable/sources.json | 仅王剑每日观察（Kim's Observation）、三個水槍手；移除五岳散人；主页入口改为streams。RSS及三人角色配置保留。 |
| scripts/build_roundtable_packet.py | 官方Atom发现过去24小时候选后，videos.list读取snippet、contentDetails、liveStreamingDetails。必须有liveStreamingDetails.actualEndTime且不是当前live，才可送模型；没有直播详情的普通上传排除。正在直播、待actualEndTime或待有限时长的节目暂缓，后续运行重查；不写模型失败缓存、不占每日模型额度。 |
| scripts/roundtable_youtube.py | 锁定gemini-4-hydrogen、models.generate_content、Flex、ThinkingConfig(LOW)、HTTP 600000ms。TRANSCRIPT优先，随后AUDIO，最后fps=0.1 + MEDIA_RESOLUTION_LOW。 |
| scripts/roundtable_youtube_prompt.py | 保留只取作者观点、硬事实交新闻正文的边界；版本更新以避免复用旧MEDIUM/AUDIO流程的缓存。 |
| .github/workflows/build-roundtable-packet.yml | 延续上一提交的UTC 0 8 * * 1-5、retry_failed=false、周末手动跳过、定时默认提交。无24分钟软预算，硬超时180分钟。 |
| tests/test_roundtable_packet.py、tests/test_roundtable_paid_workflow.py | 当前36项离线检查，包含完整素材包、直播回放资格、字幕降级、重试、缓存、统计与工作日Shell。 |

## 媒体读取与重试

1. SDK本地先检查TRANSCRIPT能力，不支持时无需发探测HTTP即可转AUDIO；AUDIO也不支持才走低帧率。
2. TRANSCRIPT和AUDIO均检查prompt_token_count≥1000；不足则降级。无字幕的明确API错误或结构化failed返回也会转AUDIO。无字幕只影响当前视频，下一个视频仍优先尝试TRANSCRIPT。
3. 认证、429/503或视频链接不可访问不冒充“字幕不支持”。只有429/503退避15秒、30秒，最多两次重试，调用层级Flex → Flex → Standard。媒体层回退是额外且有界的读取尝试，不重新增加瞬态错误的重试次数；SDK隐式重试关闭。
4. ≤150分钟一次整条且不传剪裁起止；>150分钟仅均分两段，使用原视频绝对时间。两段全部成功才输出ok；任一失败则failed、公开数组为空，不输出partial。视频之间等待4秒。
5. URL统一为https://www.youtube.com/watch?v={video_id}，去除时间、播放列表和分享参数。

## 缓存、额度与统计

保留十天缓存、北京时间每日唯一视频额度，默认6、最高8，0为仅发现诊断。已发出的失败请求仍计数；retry_failed只解除当天模型失败禁重试，不清零额度，成功新版缓存优先复用。新资格检查先于缓存读取，旧成功缓存不能让普通上传或直播中节目通过。

videosWithDuration统计所有元数据批次获得有限时长的唯一视频数，包含随后因非直播回放被过滤的视频，不等于最终提炼数。短视频与非直播视频分别统计；所有暂缓/失败候选补齐incompleteReason。

逐HTTP记录requested_service_tier、service_tier、service_tier_source、requested_mode、mode_used与total_token_count。mode_used只记实际通过读取检查的模式；未读入的探测保留在requested_mode/modes_attempted中。服务端未返回tier时注明来源为请求参数，不冒充服务端确认。Token累计所有返回（含字幕/音频探测、降级与thinking），无usage的错误请求单独计入unknownUsageCalls，不把已知合计当成最终账单。

核心输入字段publishedAt、extractStatus、extractError、outline、evidence、timestamps继续兼容；RSS解析、1500字正文直摘、失败保留summary和去重逻辑未更改。发布器、前端、音频、Worker均未修改。历史生成的素材包不伪装为新方案产物，本轮不刷新它。

## 验证与上线状态

36项离线测试通过；SDK3.9.0对TRANSCRIPT/AUDIO/LOW/Flex/600秒超时的实际类型构造、YAML解析、内嵌Bash语法、Python编译与依赖检查通过。配置校验输出feeds=10、channels=2。没有真实API调用或在线费用验证。

变更保留在PR #59测试分支，未合并main，定时尚未生效。

官方参数参考：
- https://developers.google.com/youtube/data/reference/rest/v3/videos
- https://docs.cloud.google.com/gemini/platform/models/capabilities/video-understanding
- https://ai.google.dev/gemini-api/docs/flex-inference

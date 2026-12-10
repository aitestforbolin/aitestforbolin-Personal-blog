# 圆桌播客：单条 YouTube 提炼验证

用途：先验证一条视频的提炼质量与实际用量，再决定正式采集架构和预算限制。

## 已核对的测试输入

- 频道：Initium Media 端傳媒。
- 视频：[宏福苑大火一週年：失去家園之後，何處是家？](https://www.youtube.com/watch?v=MInF4rMe9Ig)
- 时长：31:32（2026-12-10 浏览器视频播放器核对）。
- 模型：`gemini-3.5-flash-lite`，以真实 API 响应的 `modelVersion` 为准；本阶段尚未验证账号能否调用。
- 接口：官方 `google-genai` SDK，Gemini Developer API 的 `generate_content`，URL 作为视频输入。

## 后续切片与模型对比（2026-12-10 12:29）

16分钟切片实测成功，两段单次输入分别87782/85237 Token；标准Flash已对比同一首段。新提示词和模型替换仍未消除专名及时间线错误，事实准确性尚未验收通过。完整逐段原始结果及结论见 [切片对比记录](roundtable-youtube-probe/2026-12-10/slice-comparison.md)。免费层与正式链路保持原状，main临时入口已移除。

## 初次全片验证（2026-12-10 12:10）

用户已配置 GEMINI_API_KEY。Roundtable Podcast 项目在 AI Studio 显示免费层级，已完成一次真实视频请求：输入 172,534 Token，输出 603 Token，用时 12.718 秒；控制台与 Actions 用量一致。

接口与 JSON 校验通过，提炼质量尚未通过独立验收。未充值、未升级试用、未验证月度赠金抵扣；每日条数上限仍待定。

原始报告、提炼 JSON 和质量检查见 [本次实测记录](roundtable-youtube-probe/2026-12-10/review.md)。main 临时注册入口已在运行后删除，独立工作流仍保留在测试分支。

## 手动工作流

`.github/workflows/diagnose-roundtable-youtube.yml` 仅支持 `workflow_dispatch`，无定时、push 或正式发布触发。

默认 `preflight_only=true`、`billing_reviewed=false`，仅校验本地 SDK 配置，发送 0 次 API 请求。
代码通过独立测试分支交付。GitHub 要求手动工作流先存在于默认分支才能注册入口；真实测试前再将此独立入口注册到默认分支，并选择测试分支运行，不修改现有采集/发布工作流。

真实测试前必须完成实际密钥所属项目的结算核对。可先使用已确认的免费层级项目密钥验证质量和 Token，不绑定结算、不预付、不升级；这条路径不能验证月度赠金抵扣。若要验证月度赠金路径，须先由用户决定是否接受控制台要求的预付条件。
已有密钥仅通过仓库 Secret 传入，不写入代码、报告或日志。需要新建密钥时先由用户完成授权配置。
完成后手动选择 `preflight_only=false`、`billing_reviewed=true`，才会尝试一次生成请求。

脚本不自动探测账单，也不通过 API Key 推断项目或抵扣来源；`billing_reviewed` 是运行者确认项，不能替代控制台证据。

## 一次请求的边界

- SDK `attempts=1`（包括首次请求，无重试）。
- `automatic_continuation=false`，防止新版 SDK 隐式续写产生额外请求。
- 关闭自动函数调用，不提供搜索工具，不调用模型回退。
- 最多 4096 输出 Token；超时 10 分钟；遇到无效 JSON、拒答或失败只保留结果，不再次请求。
- 输出目录有已有报告时拒绝覆盖；人工重跑工作流仍是一次新的请求，不能当作免费重试。
- 仅绑定本页已核对的视频，避免未经核查换成长视频。
- 不写正式素材包、缓存、去重台账、节目索引、音频或 RSS。

## 测试输出与验收

Actions 附件保留 14 天，包含：

- `report.json`：请求模型、实际模型版本、耗时、结束原因、完整可用用量字段、运行标识、失败状态。
- `response.json`：SDK 完整响应（有响应时）；不保存请求头或密钥。
- `extraction.json`：通过契约校验的提炼，含 `outline`、`evidence`、`timestamps`、状态与错误说明。

结构校验不代表事实正确。成功返回后，分别核对开头、中段、结尾至少一处原视频/字幕，确认观点归属、数字和时间点；partial 只验收已提取部分。
读取用量只证明 Token 使用，不能证明账单已扣费。实际收费和赠金抵扣须另查控制台，未出账时保留 `actualCharge=null` 与 `creditApplied=null`。账单页面提示数据可能延迟超过 24 小时。

## 离线检查

```sh
python -m pip install -r scripts/roundtable_youtube_probe_requirements.txt
python -m unittest discover -s tests -p 'test_roundtable_youtube_probe.py' -v
python scripts/diagnose_roundtable_youtube.py --preflight-only --output-dir /tmp/roundtable-youtube-probe
```

测试用例使用模拟响应，覆盖凭据/结算拦截、时间戳边界、失败数据、单次请求、禁用重试/自动续写、用量保存与异常脱敏；不会向 Google 发送请求。

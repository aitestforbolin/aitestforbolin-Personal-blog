# 阶段2：三个频道的每日采集

> 2026-12-11更新：YOUTUBE_API_KEY鉴权已验证可用，已完成真实提炼与缓存重跑；23项检查通过。首轮4条长视频中1条完整、2条部分完成、1条失败，重跑命中3条缓存且新增Gemini调用/Token均为0，当日额度保持4/6。完整验收及限制见[2026-12-11记录](../2026-12-11/acceptance.md)。下文为12月10日阶段记录。


## 当前配置（2026-12-10）

- YouTube仅王剑、五岳散人、三個水槍手，RSS新闻源保留。
- 官方Atom `<published>`严格过去24小时，先读取时长，≤180秒直接排除并写入 `excludedYoutubeVideos` 审计列表，不进入写稿候选，也不占Gemini额度；时长未知保留失败原因，不冒充Shorts。
- 按频道轮询分配提炼机会，不按重要性排序、不做跨条语义合并。
- `--max-yt-gemini`默认6，按北京时间当日累计；0仅发现。额度和逐段用量存入 `youtube_cache.json.dailyUsage`，正常提交后的重跑不会清零。请求前先落盘占位，失败也计入当天唯一视频数；当天已失败的视频不自动重复请求。
- `timeout-minutes: 30`；脚本默认且最大软预算1440秒（24分钟），预留6分钟保存、上传和提交。触及软预算时保留已完成切片，明确标partial/failed/skipped。
- 继续使用Gemini 3.5 Flash-Lite，均匀分段每段最长20分钟；跨视频及正常重跑间也保留65秒请求间隔。没有自动重试、付费模型回退或结算设置变更。
- 10天提炼缓存；ok/partial直接复用，不占新视频额度。RSS正文前1500字直摘，9秒网络超时，失败保留原summary。
- 推送重试恢复同一批采集结果，结合远端最新seen_ledger去重，不重新发起Gemini调用。工件保留10天；若远端提交最终失败，重跑前须恢复工件中的缓存与dailyUsage，避免丢失额度记录。

## 验收状态

用户已接受普通话样本的少量人名及timestamps格式瑕疵，阶段1按观点素材用途收口，不再优化听写提示词。这不把YouTube中的数字、年份、制度名称认证为事实，写稿阶段仍以新闻正文及必要原始来源核对。

21项离线测试通过，覆盖北京时间跨日、跨进程六条额度、缓存复用、180/181秒边界、请求前持久化、失败不重试、频道轮询、SDK真实类型配置及原有RSS/24小时/台账校验。

本次采集配置、Atom/RSS发现、21项离线测试及输出提交已验证；真实视频提炼及缓存重跑因时长元数据凭据缺失而未完成。

## 时长读取的实际问题

运行48513515428发现15条视频，仅2条公开watch页面可取时长；运行48514099975补充HTML meta及embed页面读取后，仍有14条缺失时长、仅1条短视频被排除。两轮Gemini调用均为0，不能据Actions绿色认定采集成功。

已增加官方videos.list批量读取contentDetails.duration：优先使用YOUTUBE_API_KEY，未设置时测试现有GEMINI_API_KEY是否获准读取；密钥按官方文档通过HTTPS的key参数传递；程序不输出请求地址或异常原文，仅输出状态码与过滤后的错误原因。Atom继续负责发现。未启用任何Google服务、未扩展密钥权限、未绑定结算。无时长时明确失败，不猜时长或凭标题补写。官方元数据API结果写入stats.youtubeMetadataApi；首次官方接口试验48514779861返回401 CREDENTIALS_MISSING，已修正为官方文档中的key参数，最终结果以48515212674为准。正式发布器daily兼容、Markdown文稿、音频清理、前端与Worker尚属后续阶段，当前不启用正式daily发布。

## 历史：七频道发现测试（调整前）

## Actions真实发现验收结果

运行：https://github.com/aitestforbolin/aitestforbolin-Personal-blog/actions/runs/48475732346

- 源码：4211b8dcea08ccbbe7789d973b18300f4ff1434a；12项离线测试在Actions再次通过。
- `max_yt_gemini=0`，`commit_results=false`，只上传工件，正式素材包与缓存未改动。
- 七个YouTube feed均可读取，无feed错误；24小时发现19条视频（其中含Shorts），按配置顺序保留，没有选题过滤。
- 新闻原始160条，物理去重后156条；98条有正文直摘，58条正文为空并保留原RSS摘要，没有调用摘要模型。
- 最终175个候选，19条视频明确skipped（此次手动指定发现模式），没有用标题编造观点。
- 实际API调用0，输入/输出Token均0。`collectionIncomplete=true`忠实标识本次未提炼视频。
- 工件ID16366109847，ZIP SHA256：25c1de877c369fc3ff3fa5e311771559a62fb5fd2645d4bf3b4f6d45d6e3fb1c。已下载检查素材包、缓存与台账。
- 提交输出步骤此次关闭，推送重试逻辑未做线上竞争测试；Gemini主采集器路径依靠离线模拟与前述单视频实测验证，尚未对19条视频整批调用。

状态：阶段2代码草稿与真实发现验收完成。普通话原意人工复核、全批Gemini调用及发布器daily兼容尚未完成，不视为正式生产链路已上线。

## 当前验收与明确阻塞

- 最新测试运行：https://github.com/aitestforbolin/aitestforbolin-Personal-blog/actions/runs/48515663630 。21项离线测试在Actions通过，输出提交成功。
- 过去24小时发现15条视频；两条短视频取得时长并排除，其余13条因无可靠时长标failed。新闻原始172条，最终候选179条。
- 官方元数据接口返回401 CREDENTIALS_MISSING。已在Chrome实际读取Roundtable Podcast项目的YouTube Data API v3产品页，确认仍显示“启用此API”；该服务尚未启用，仓库也未提供YOUTUBE_API_KEY。
- 此轮所有新采集测试的Gemini调用均为0，没有新增提炼Token或更改结算。不能把Actions绿色视为YouTube采集完整通过。
- 用户选择自行启用服务、创建独立且仅限YouTube Data API v3的密钥，并保存到仓库Actions Secret YOUTUBE_API_KEY。代理没有接受服务条款、没有启用API、没有创建或查看新密钥。
- 配置后下一步：先确认时长与≤180秒过滤覆盖，再按每日6条跑真实提炼，重跑验证cacheHits和dailyUsage不清零、没有重复模型调用。之后才进入发布器daily兼容、文本留档、音频保留与前端改造。
- 当前改动仅在草稿PR59；main上的正式采集器未切换。

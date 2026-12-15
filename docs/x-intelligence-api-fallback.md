# X 采集主备 API

SocialData 是首选，TwitterAPI.io 是备用。采集同一个列表，保持现有素材包、GPT 写稿及发布格式。

## 配置

仓库 Settings → Secrets and variables → Actions：

- `SOCIALDATA_API_KEY`：现有主源密钥。
- `TWITTERAPI_IO_API_KEY`：TwitterAPI.io 控制台的 API Key。

备用密钥留空时主源正常照常运行；主源失败后，回执会同时记录主源错误和备用未配置，不会生成成功空包。

## 切换与重试

- 主源网络错误、429、500、502、503、504 最多请求 5 次，等待 5/10/20/40 秒。
- 401、402、403、404 等永久 HTTP 错误直接切换；HTTP 200 中的业务错误、无效 JSON 或无效推文结构也属于失败。
- 备用对临时错误最多请求 3 次，等待 5/10 秒。
- 每个列表在切换时从第一页重采，丢弃本列表主源的部分数据，但保留其已产生费用。两家的 cursor 不通用。
- 真实空列表属于有效结果，不调用备用。两家都失败则保留上次有效素材，写失败回执并让工作流失败。
- 重复 cursor 或达到页数上限但尚未结束，按采集不完整处理，不发布部分素材。

## 成本与回执

`X_INTELLIGENCE_MAX_COST_USD` 延续每次执行 0.50 美元的累计估算预算，两家合计，不各给一份预算；到达预算后终止，不因预算失败切换。预算按返回页面估算，单页返回后才知道条数，不能作为支付平台硬限额。

- SocialData：每条返回推文 0.0002 美元。
- TwitterAPI.io：每条返回推文 0.00015 美元；成功空页至少 0.00015 美元。
- 成本包含切换前已返回但被舍弃的主源页面。HTTP 200 返回推文后校验失败的页面也计入估算。
- 素材包的 `providerUsage` 按服务统计返回帖子数、页数和估算费用；`perList.provider` 记录最终来源。
- 素材包与采集回执的 `providerAttempts` 保留每家成功、失败或未配置状态以及错误码。

接口与字段依据：[列表时间线](https://docs.twitterapi.io/api-reference/endpoint/list_timeline)、[TwitterAPI.io 定价](https://twitterapi.io/pricing/details)、[SocialData 定价](https://docs.socialdata.tools/getting-started/pricing/)。

## 验证

`python -m unittest discover -s tests -p 'test_x_intelligence*.py' -v`

测试模拟服务响应，覆盖切换、分页、引用转推、时间解析、费用、预算、失败回执与旧素材保留；真实备用请求仍需配置密钥后运行采集任务验证。

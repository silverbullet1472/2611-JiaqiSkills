# 免依赖组件速查

适合 T3 或支持完整 HTML 的环境。用 Node 18.12+ 在技能目录执行，例如 `node scripts/build.mjs trend "C:/临时目录/trend.html" "C:/临时目录/data.json"`。路径换成可用的会话临时路径，输出需为新文件。脚本打印可交给宿主的绝对路径。只生成文档，仍须按宿主要求预览和展示。

省略最后一项可看示例。回答实际问题时传入自己的 UTF-8 JSON。只需看下表对应行，不必读模板。数据文件须符合下述约定。

| 名称 | 输入示例 | 用途与限制 |
| --- | --- | --- |
| [compare](../assets/compare.html) | `{"options":[["逐次解析",0,4],["预编译",30,1]],"initial":8,"limit":25}` | 两方案各填名称、一次性准备时间、每次耗时（整数毫秒，0–1000000，每次耗时须为正）。串行次数 1 ≤ initial ≤ limit ≤ 10000。 |
| `flow` | `[["client","前端","发请求"],["service","接口","查订单"],["store","数据库","返回记录"]]` | 2–4 个顺序节点，可用 client、service、store、queue、worker。每项是图形、名称、短说明。分支或反向边另画。 |
| `sequence` | `{"actors":["用户","服务"],"events":[[1,2,"提交"],[2,1,"已受理","reply"]]}` | 2–4 方，1–10 条消息。编号从 1 开始，发送方、接收方、消息、可选返回标记。等距表示顺序。 |
| `trend` | `{"title":"每小时请求","unit":"次","points":[["9时",10],["10时",null],["11时",0]]}` | 单系列、等间隔、2–1000 期，至少一个有限数，null 断线。可逐期检查。数值太长先换合适单位。 |
| `parallel` | `{"tasks":12,"ms":50,"workers":3}` | 等长独立任务 1–24 个，单个 1–60000 毫秒，初始并发不超过任务数或 8，均为正整数。结果为理论耗时。 |

图示与问题不匹配时直接写 HTML/SVG。可单独借鉴 [flow](../assets/flow.html) 的响应式连接、[sequence](../assets/sequence.html) 的泳道、[trend](../assets/trend.html) 的缺失处理、[parallel](../assets/parallel.html) 的同尺度调参。它们是依赖 [base.css](../assets/base.css) 和 `#source` 数据的片段。Antigravity 应用需按内置技能用原生工具写最终 Artifact。

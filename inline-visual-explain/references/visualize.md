# 本机 Visualize 索引

OpenAI Visualize 1.1.0（Proprietary），仅供个人使用。下列原版资料相对技能目录的 `local/visualize/`。先确认 `modules.json` 存在。缺少资源、对外发布、宿主不支持 import map 或 data 模块时，用[通用方案](components.md)。Codex Desktop 直接交给官方技能。

## 只取需要的片段

| 问题 | 读取内容 |
| --- | --- |
| 有内部结构的技术图、屏幕旅程、投影或连线 | `technical-illustrations.md`，末两节可直接取 SVG，中文标签移至图外。 |
| 关联信号、分组反转、贡献分解、约束或不确定性 | `advanced-charts.md` 对应章节，配合 `chart-examples.md` 末尾分析案例。 |
| 直方图、热图、堆叠、双轨联动、柱线组合 | 按 `chart-examples.md` 的二级标题选段。分组柱、箱线和瀑布见 `comparisons.md`，地理投影见 `maps.md`。 |
| 可交互的专用图表 | `components/` 中的 `box.md`、`funnel.md`、`pie.md`、`sankey.md` 或 `waterfall.md`。用 `Plot.mount`，按原例提供字段。 |
| 筛选、拆分、时间范围 | `controls.md` 或 `components/` 的 `filters.md`、`tabs.md`、`date_range.md`、`labeled_select.md`。控制区放在绘图区外。 |
| 请求时间线、CPU 采样、错误堆栈、日程 | `widgets/` 下的 `waterfall.md`、`flamechart.md`、`stacktrace.md`、`calendar.md`，可直接采用第一个 HTML 块，替换真实数据。 |
| 配色、排版、紧凑模拟 | `guide.md` 的相应小节。宿主展示规则以[通道说明](host-channels.md)为准。 |

## T3 和支持完整 HTML 的个人环境

写一个可信 HTML **片段**，再从技能目录执行 `node scripts/visualize.mjs 片段.html 新文档.html`。使用会话临时路径。脚本调用官方检查器，内嵌样式和实际导入的模块，输出新文件绝对路径。将路径直接传给宿主，避免回读整份成品。T3 必须预览再渲染。示意数据仅用于示例。

```html
<div id="chart"></div>
<script type="module">
import * as Plot from "visualize:plot"
const host = document.getElementById("chart")
Plot.mount(host, {title:"处理阶段 · 示例", marks:[
  Plot.funnel({"提交":90,"受理":74,"办结":56})
]})
</script>
```

- 原例固定版本的静态 import 地址可直接保留，打包时会映射到本机模块。简写可用 `visualize:plot`、`visualize:controls`、`visualize:waterfall`、`visualize:flame-chart`、`visualize:stack-trace`、`visualize:calendar`。同一模块只选一种写法。仅用静态导入。不要另加 import map、在线资源或模型回调。
- 多视图按需用 `const view=Plot.mount(host,options())`，在控件变化后调用 `view.update(options())`。可参考[三阶段筛选示例](../assets/route-filter.fragment.html)。关键标签使用中文，某些工具栏保留原版英文。检查首屏、最窄宽度和实际联动，预览失败或拥挤就换轻量图。
- 只打包自己编写或审阅过的代码。数据经 JSON 序列化并转义 `<`，避免插入可执行内容。勿将内部数据发给外部服务。
- Antigravity 应用可直接借用原版设计和 SVG 范例，按 `generative_ui` 创建 Artifact，保留其资源限制和尺寸规则。不要把整份模块文本塞入上下文。

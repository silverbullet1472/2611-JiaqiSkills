# 宿主通道

先看当前工具清单和宿主指令。T3 通过 Codex 或 Antigravity 调模型时，仍走 T3。没有某种工具就换可用表达，不输出无法解析的专用标记。

## T3 Code / L4 Code

- 使用当前会话暴露的 `html_preview` 和 `html_render`，包括带 MCP 前缀的同名工具。传 `html` 或 `path` 其一。后者是执行端完整文档的绝对路径，不能传 HTML 片段、网址或项目服务器。CSS、脚本直接内嵌。普通对话可用临时文件。
- 先预览。常规宽度 728，复杂图再测约 360–390 和另一主题。看 PNG、`contentHeight` 和控制台。修正后重新预览最终版本。示例参数 `{"path":"C:/…/flow.html","width":728,"appearance":"light"}`。若首次预览失败，先看错误，排除缺少浏览器或资源受限。
- 同一份文档提交一次，例如 `{"path":"C:/…/flow.html","title":"请求返回时机","height":224}`，将 224 换成预览实测高度。当前入参范围 80–2000，过短取下限，超长先精简。手机超高会滚动，留意换行增高。只有成功调用 render 才算展示。
- 根、body 和最外层透明，无整页外框、横幅或左右内边距。保留宿主 html 默认 8px 边距。禁止顶层 vh 或 100% 高度。图表绘图区可用固定像素高度，宽度流动，表格必要时局部横滚。内部有底色的面板用 16px 内边距和 `var(--radius)`。
- 读取 `--foreground`、`--background`、`--muted-foreground`、`--border`、`--chart-1` 至 `--chart-6` 等主题变量。公开 CDN 也可能受网络限制，预览不能访问本地网络。只在允许时引用本地图片，否则内嵌必要的 data URI。不要写入敏感原始数据。
- [官方说明](https://t3.codes/docs/html-renders)区分 HTML 回复与 MCP Apps。无需启动服务器、发布站点或调用浏览器面板。

## Antigravity 应用

以当前内置 `generative_ui` 为准。单一目的、一行紧凑控件，按手机宽度把总高控制在 450px 内（窄屏上限 450、宽屏 800）。更大或多视图交给独立侧栏 Artifact，给链接，省去 embed。

- 用原生文件工具在会话 Artifact 目录创建完整 HTML，`ArtifactMetadata` 中设置 `UserFacing: true` 和 `RequestFeedback: false`。不要用脚本代写最终文件。按官方模板使用白名单 gstatic Tailwind，其余样式与脚本内嵌，无外部 CDN。
- 透明零边距，无外框、嵌套滚动、视口高度或顶层百分比高度。文字含 SVG 至少 12px。沿用宿主语义色与 `--chart-*`，不在 `:root` 声明回退色，不引用编辑器内部变量。Canvas 在 `themechange` 时重新取色重绘，保留选择。
- 正文插入 `<agent-embed src="file:///C:/…/flow.html"></agent-embed>`，替换为实际文件 URI，省略 height。本地位图用适当分辨率的 data URI 内嵌，另附高清原图链接。

## 其他宿主

有官方内联组件先用它。Codex Desktop 的 Visualize 由官方技能处理片段、主题、引用和状态。其他宿主只有在[本机打包](visualize.md)且支持内嵌 ES 模块时才直接用 `Plot.mount` 和 `viz-*`。通用 HTML 不依赖 `window.openai`、专用 CDN 或宿主自动绑定事件。

- 支持图片时可直接内联独立 SVG 或 PNG。DSH 已知版本按约 640×360 缩略，优先扁宽 SVG 加 Markdown 图片路径，复杂图拆开，默认不依赖 Mermaid。
- 确认渲染 Mermaid 才用它表达简单关系。纯文本端用短表、箭头或一句话直接给结论，不倾倒源码。
- 交互有实质帮助且宿主可访问文件时，用离线单文件 HTML 并附可打开的链接。优先会话输出目录，避免污染项目。只给链接时明确它是文件。

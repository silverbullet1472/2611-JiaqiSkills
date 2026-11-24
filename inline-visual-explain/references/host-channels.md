# 宿主渲染通道适配（Host Channels）

按当前运行的桌面端宿主选择正确的交付通道。**通用底线：绝对不要在纯文本聊天界面直接输出大段 `<svg>...</svg>` XML 源码；除 Antigravity 白名单外，离线 HTML 不得依赖外部 CDN。**

---

## 1. Antigravity Desktop（第一优先：原生内联）

Antigravity 支持通过 Artifact + `<agent-embed>` 在对话流中直接渲染交互式 HTML/SVG。

### 场景 A：紧凑单图或轻量交互图（总高度 ≤ 450px，默认首选）
1. 使用原生文件写入工具（不要用 shell/Python，以免丢失 `ArtifactMetadata`）将完整 HTML 写入当前会话的 Artifact 目录（例如 `<Artifact Directory Path>/<slug>.html`），不要写入用户工作区。
2. `ArtifactMetadata` 设置为：`UserFacing: true`、`RequestFeedback: false`、简要中文 `Summary`。
3. HTML 约束：
   - **默认优先使用极简纯内联 CSS + SVG（零外部脚本）**，以获得最快生成与毫秒级渲染；仅在需要复杂交互排版时，才在 `<head>` 按需引入白名单 Tailwind：`<script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>`；
   - 保持无外层大卡片（`margin:0;padding:4px 0;background:transparent;` 或 `<body class="bg-transparent text-[var(--foreground)] antialiased p-0 m-0">`），自然融入聊天流；
   - 严禁在顶层容器使用 `h-screen`、`min-h-screen`、`100vh` 或 `height: 100%`（会导致 iframe 高度塌陷）；
   - HTML 控件文字与边框优先使用语义变量：`--foreground`、`--muted-foreground`、`--card`、`--card-border`、`--primary`，不要声明 `:root` 颜色回退；
   - 控制总高度在 `450px` 以内，避免嵌入框内出现滚动条。
4. 在聊天回复正文中插入内联标签（**不要设置 `height` 属性**）：
   ```html
   <agent-embed src="file:///<artifact_abs_path>/<slug>.html"></agent-embed>
   ```

### 场景 B：超大图或多图长篇图解（总高度 > 450px）
- 改走**独立侧边栏 Artifact**：不插入 `<agent-embed>`，在 `<body>` 使用 `bg-[var(--background)]` 实底页面布局，在回复中提供文件链接让用户在侧边栏查看。

---

## 2. Claude Desktop / claude.ai / Claude Code

- **桌面端 / 网页端（具备内联 Widget / Artifact 通道）**：
  - 优先调用宿主原生的可视化交付工具（如 `show_widget` / Artifacts），输出符合 [design-guide.md](design-guide.md) 的 SVG 或 HTML 片段，直接内联呈现在对话中。
- **Claude Code（无内联 Widget 渲染的 CLI 环境）**：
  - 按下方「通用离线 HTML 预览方案」落盘并用默认方式打开，或极轻量场景降级为 Mermaid。

---

## 3. Codex Desktop

Codex Desktop 当前没有类似 `<agent-embed>` 的通用 HTML 内联嵌入标签，不要假设 `<agent-embed>` 或裸 `<svg>` 会在聊天流中渲染。

1. **首选方案（零依赖自包含 HTML + 浏览器预览）**：
   - 生成完整的离线 `.html` 文件（`<!DOCTYPE html>` + 内联 `<style>` + `@media (prefers-color-scheme: dark)` 自适应 + 内联 `<svg>` + 可选原生 JS 交互，**零外部 CDN**，确保 `file://` 断网可开）；
   - 默认写入系统临时目录（Windows：`%TEMP%\inline-visual-explain\<slug>.html`；macOS/Linux：`/tmp/inline-visual-explain/<slug>.html`），避免污染用户的 Git 工作区（仅当用户明确指定路径时写入工作区）；
   - 通过宿主内置浏览器打开该文件进行预览，聊天回复中用 1–2 句话给出核心结论并附上可点击的文件链接。
2. **轻量降级方案**：
   - 若用户只需要快速扫一眼简单线性流程且当前不便打开浏览器，可降级输出简洁 `mermaid` 代码块（并注意控制节点字数）。

---

## 4. DSH Desktop

DSH 桌面端已实测确认两项前端限制：**无内置 Mermaid 渲染器**；聊天流内的 Markdown 图片受 `max-width: min(100%, 640px); max-height: 360px` 限制（点击图片可进内置大图预览，上限 `1600px`）。

1. **首选方案（扁宽横图直接内联 + 点击放大）**：
   - **优先直接生成单个 `.svg` 文件**（不要先写 HTML 再调无头浏览器截 PNG，省去截图延迟且放大不失真）；
   - 画布采用**扁宽比例**（宽高比 ≥ `16:9`，如 `viewBox="0 0 680 260"`～`"0 0 680 340"`），确保在聊天区 `640×360` 框内吃满 640px 宽度，避免正方形/竖长图被 `max-height: 360px` 过度缩小；复杂主题拆成 2 张扁宽横图而非拼成一张高图；
   - 文件优先写入系统临时目录（若被 DSH `api/file` 鉴权拦截，再写入工作区未跟踪临时目录并提醒不要提交），在聊天中直接用 Markdown 图片语法 `![标题](绝对路径)` 展示，用户需要看细节时直接点击放大。
2. **补充手段**：
   - 纯多维度对比或状态表场景，可使用 ≥ 4 列 Markdown 表格（触发 `.md-table-wide` 越界铺满会话区，且零磁盘文件）；
   - 仅当用户明确需要带点击交互的大页面时，才改写离线 `.html` 走右侧栏预览；
   - **禁止**在 DSH 聊天框输出 Mermaid 代码块（前端不渲染）或裸 `<svg>` XML 源码。

---

## 5. 其他桌面端 Agent

先判别当前宿主是否原生支持内联 HTML/SVG 渲染：支持则走原生内联通道；不确定或仅支持纯文本/Markdown 时，默认写入系统临时目录的零外部依赖离线 `.html` 并用浏览器预览，或在宿主支持 Mermaid 时做轻量降级，**绝不裸吐 `<svg>` XML**。

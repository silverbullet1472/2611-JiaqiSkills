---
name: inline-visual-explain
description: Proactively generate clean, restrained SVG or lightweight interactive HTML diagrams whenever a visual is more intuitive than plain text or numeric tables—covering structural relationships, flows/transitions, multi-way comparisons, and spatial/proportional layouts where readers would otherwise have to picture it in their head (even if the user's prompt is short). Renders inline in chat where supported (e.g. Antigravity `<agent-embed>`, Claude artifacts/widgets) and falls back cleanly to local self-contained HTML browser previews or Mermaid on Codex/DSH/CLI hosts without dumping raw SVG XML into plain text. Skip for purely linear text lookups, routine code edits, or when the user asks for text only.
---

# Inline Visual Explain

用结构化的 SVG 图解或轻量 HTML 卡片解释复杂概念。相比大段纯文字，清晰的空间结构、流向与对比能大幅降低理解成本。

## 触发边界（偏主动）

**核心判别原则**：不管提问长短，只要内容涉及**结构关系、演化流向、多维对比或空间比例**，且**图示比纯文字/数字表更直观、能省去读者自行“脑补画面”**，就主动调用本技能。

**典型适用场景：**
- **结构关系**：系统架构、模块分层、依赖/包含关系、边界划分；
- **演化流向**：工作原理、多步链路、状态流转、生命周期或数据流；
- **多维对比**：方案/技术选型、优劣拆解、前后对照；
- **空间比例**：画幅比例、网格拼图、排版布局、尺寸/占比对照（**此类图示须按真实等比缩放绘制，避免示意失真**）；
- 用户明确要求“画图”“图示”“可视化”“结构图”“流程图”“怎么运作的”。

**不要使用本技能：**
- 纯线性文本即可直达结论的单一事实查询或词典式定义；
- 常规改代码、修小 bug、跑命令等不需要图解的任务；
- 用户明确要求“只用文字说明”或指定其他交付格式（如 PPT、纯 Markdown 表格）。

## 快速执行路径（低延迟优先）

1. **常规概念图（Antigravity 内的流程、分层架构、左右对比）**：
   - **直接依据下方「速查规范」一步出图，不要额外读取 `references/`**，省去多余文件读取轮次。
2. **复杂场景再按需加载**：
   - 需要完整 8 色板、暗色专题色、时序泳道或步进器模板时，读取 [design-guide.md](references/design-guide.md)；
   - 运行在非 Antigravity 宿主（Codex / DSH / Claude）或总高度超过 `450px` 需走独立侧边栏/浏览器预览时，读取 [host-channels.md](references/host-channels.md)。
3. **默认零脚本极简交付（Antigravity）**：
   - 用原生文件工具将极简自包含 HTML 写入会话 Artifact 目录（`UserFacing: true`、`RequestFeedback: false`，不写入用户工作区）；
   - **默认不引入外部 Tailwind 脚本、不写多余交互 JS**（仅当节点较多、确实需要点击展开详情时，才加轻量原生 JS）；
   - 回复正文插入 `<agent-embed src="file:///<artifact_abs_path>/<slug>.html"></agent-embed>`（**不设 `height` 属性**）。

---

## 核心速查规范（常规出图直接照用）

### 1. 画布与 SVG 硬约束
- `viewBox="0 0 680 H"`（`680` 固定，`H` = 最底部元素底边 y + `20`），`width="100%"`，背景透明；
- 根 `<svg>` 带 `role="img"`，前两个子元素为 `<title>` 与 `<desc>`，紧接着 `<defs>`；
- 每个图形显式写 `fill` / `stroke`（禁止依赖未定义 class），连线 `<path>` / `<line>` 显式写 `fill="none"`；
- 默认扁平纯色（禁止渐变、阴影、模糊、发光），边框 `stroke-width="0.5"`～`"0.75"`，圆角 `rx="8"`～`"10"`；
- 框内文字统一 `text-anchor="middle" dominant-baseline="central"`，字号 ≥ `11px`（主标题 `13–14px / weight 500`，副标题 `11–12px / weight 400`）；
- **中英文防溢出框宽**：中文按 `14px/字`（14px 字号）或 `12px/字`（12px 字号），英文/数字按 `7.5px/字符` 或 `6.5px/字符` 估算，框宽 ≥ 估算字宽 + `28px` 留白；横向最多 4 节点，超出改纵向。

### 2. 标准箭头 `<defs>` 样板
```xml
<defs>
  <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
    <path d="M2 1L8 5L2 9" fill="none" stroke="context-stroke" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
  </marker>
</defs>
```

### 3. 高频 4 组语义色板（单图最多 2 主色系 + 灰）
| 色系 | 用途 | 填充底色 | 边框与副字 | 主标题文字 |
|---|---|---|---|---|
| `teal` | 主流程、核心链路、正常节点 | `#E1F5EE` | `#0F6E56` | `#085041` |
| `amber` | 关键落点、状态切换、注意点 | `#FAEEDA` | `#854F0B` | `#633806` |
| `blue` | 外部系统、输入输出、存储 | `#E6F1FB` | `#185FA5` | `#0C447C` |
| `gray` | 外层容器、中性分组、背景框 | `#F1EFE8` | `#5F5E5A` | `#444441` |

### 4. Antigravity 极简内联 HTML 壳子（零外部依赖，总高 ≤ 450px）
```html
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8" /></head>
<body style="margin:0;padding:4px 0;background:transparent;">
  <svg viewBox="0 0 680 220" width="100%" style="display:block;height:auto;" role="img" xmlns="http://www.w3.org/2000/svg">
    <title>图示标题</title>
    <desc>一句话描述图示内容</desc>
    <!-- defs 与图形 -->
  </svg>
</body>
</html>
```
> 严禁在顶层容器使用 `h-screen`、`min-h-screen`、`100vh` 或 `height: 100%`；绝不向纯文本聊天框直接吐原始 `<svg>` XML 源码。

## 图与文的配合节奏

- **图前一句话**：点明这张图展示什么、重点看哪里。
- **图内重结构**：节点标题 2–6 字，副标题简短，不把长段落塞进框里。
- **图后抓结论**：用 2–4 句简短中文提炼核心洞察，不重复复述图上已有的字。

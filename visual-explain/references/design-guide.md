# 图示设计规范

按需加载：SKILL.md 触发后读取本文件一次，供当前会话内所有图示复用。

## 主题与配色

跟随宿主主题。当前用户环境为 **light**，因此：

- 浅色填充 + 600 级描边 + 800 级标题 / 600 级副标题
- 所有背景、面板、卡片、节点、图表区域均为浅色，文字为深色
- 每个图形都要显式写 `fill`，不要依赖 class（颜色 class 未实现，未设置的形状会退回黑色）

色板（每个 ramp 提供 50/100/200/400/600/800/900 七级；50 最浅，600 强调，800/900 浅底上的文字）：

| ramp | 50 | 100 | 200 | 400 | 600 | 800 | 900 |
|---|---|---|---|---|---|---|---|
| purple | #EEEDFE | #CECBF6 | #AFA9EC | #7F77DD | #534AB7 | #3C3489 | #26215C |
| teal | #E1F5EE | #9FE1CB | #5DCAA5 | #1D9E75 | #0F6E56 | #085041 | #04342C |
| coral | #FAECE7 | #F5C4B3 | #F0997B | #D85A30 | #993C1D | #712B13 | #4A1B0C |
| pink | #FBEAF0 | #F4C0D1 | #ED93B1 | #D4537E | #993556 | #72243E | #4B1528 |
| gray | #F1EFE8 | #D3D1C7 | #B4B2A9 | #888780 | #5F5E5A | #444441 | #2C2C2A |
| blue | #E6F1FB | #B5D4F4 | #85B7EB | #378ADD | #185FA5 | #0C447C | #042C53 |
| green | #EAF3DE | #C0DD97 | #97C459 | #639922 | #3B6D11 | #27500A | #173404 |
| amber | #FAEEDA | #FAC775 | #EF9F27 | #BA7517 | #854F0B | #633806 | #412402 |
| red | #FCEBEB | #F7C1C1 | #F09595 | #E24B4A | #A32D2D | #791F1F | #501313 |

**金融语境例外**：涨用红色、跌用绿色（中国习惯），货币符号默认 ¥。

暗色主题时反过来：800 填充 + 200 描边 + 100 标题 / 200 副标题。

## 排版

- h1=15px / h2=14px / h3=13px，全部 weight 500；正文 13px weight 400，line-height 1.6
- 只用 400 和 500 两种字重，禁止 600/700
- 字号下限 11px
- 句首大写式（sentence case），不要 Title Case，不要全大写
- 字体族用宿主变量：`--font-sans` / `--font-serif` / `--font-mono`

## 复杂度预算（硬限制）

- 卡片副标题 ≤ 5 个词
- 每张图最多 2 个色系
- 横向一排最多 4 个盒子（每个约 140px）

## SVG 结构规则

```
viewBox = "0 0 680 H"   # 680 固定不变，H = 最底部元素 + 20
安全区：x=40..640, y=40..(H-40)
根 <svg> 带 width="100%"，背景透明
```

流式渲染友好：`<defs>` 先写 → 视觉元素紧随 → 脚本最后。优先 inline `style="..."` 而非 `<style>` 块，因为控件在流式输出中途就要正确显示；`<style>` 块控制在 15 行内。渐变/阴影/模糊会在 DOM diff 时闪烁，一律用纯色。

箭头 marker（每个 SVG 的 `<defs>` 都要包含）：

```svg
<marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5"
  markerWidth="6" markerHeight="6" orient="auto-start-reverse">
  <path d="M2 1L8 5L2 9" fill="none" stroke="context-stroke"
    stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
</marker>
```

预置 class（若宿主提供）：`t`=sans 14px primary、`ts`=sans 12px secondary、`th`=sans 14px medium、`box`=中性矩形、`node`=可点击组、`arr`=箭头线、`leader`=虚线引线、`c-{ramp}`=着色节点。

字宽标定：14px/500 标题每字符约 7px，12px/400 副标题每字符约 6px。盒子宽度 = `max(标题字符数×7, 副标题字符数×6) + 24`。

## 按类型选布局

**流程图（flowchart）** — 顺序过程、因果、决策树
- 盒间距至少 60px，盒内边距 24px，文字与边缘 12px
- 单向流动，最多 4–5 个节点
- 同类型内容盒子等高：单行 44px，双行 56px
- 盒内每个 `<text>` 都要 `dominant-baseline="central"`
- 循环不要画成环，改用 HTML stepper；只有单入单出时才用带回弯箭头的线性 SVG

双行节点示例：
```svg
<g class="node c-blue">
  <rect x="100" y="20" width="200" height="56" rx="8" stroke-width="0.5"/>
  <text class="th" x="200" y="38" text-anchor="middle" dominant-baseline="central">Dendritic cells</text>
  <text class="ts" x="200" y="56" text-anchor="middle" dominant-baseline="central">Detect foreign antigens</text>
</g>
```

**结构图（structural）** — 物理或逻辑包含关系
- 最外层大圆角矩形 rx=20–24，最浅填充（50），0.5px 描边
- 内部区域 rx=8–12，下一级填充（100–200）
- 每个容器至少 20px 内边距，最多嵌套 2–3 层

**示意/直觉图（illustrative）** — 建立心智模型
- 用简化剖面/截面画物理对象；抽象概念发明空间隐喻
- 颜色编码强度而非类别：暖色=热/能量/活跃，冷色=冷/平静/休眠
- 标签放在图形外部，用细引线连接
- 每张图最多一个 `<linearGradient>`（仅连续物理量）；可加 `@keyframes`（只动 transform/opacity，循环 <2s，包在 `prefers-reduced-motion: no-preference` 内）

**状态机 / 事件循环** — 用 HTML stepper 逐步点击，绝不画成环

**数据库 schema / ERD** — 用 mermaid.js 的 `erDiagram`，不用 SVG

## HTML widget 规则

- 以带视觉隐藏 `<h2 class="sr-only">` 的一句话摘要开头（无障碍）
- 不允许 DOCTYPE、html、head、body 标签，只写内容片段
- CDN 白名单（CSP 强制）：脚本、字体等外部资源只能来自 cdnjs.cloudflare.com / esm.sh / cdn.jsdelivr.net / unpkg.com
- 本地图片用绝对路径引用（`<img src="/abs/path.png">`），宿主会自动改写；不要手写 `data:` base64

## 叙事节奏

复杂话题拆成多张小图，每张图之间必须有文字过渡。第一张图前给一句话说明"接下来这张图展示什么"，把用户的注意力引到正确的位置；图后用一段话解释并衔接到下一张。不要让 widget 连续堆叠。

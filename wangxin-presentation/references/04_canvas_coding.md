# S4 页面编码

## 写入 deck.json

用 UTF-8 保存。下面是 Schema 2.2 的最小完整示例，章节和正文按已确认的逐页稿填写。`style` 只需填写 `language`。正文页的 `section_id` 指向所属章节，`sub` 是目录用的简短小节名。S5 再补讲稿。

```json
{
  "schema_version": "2.2",
  "meta": {"title": "桥梁监测项目进展", "presenter": "项目组"},
  "style": {"language": "zh"},
  "sections": [
    {"id": "s1", "title": "背景"},
    {"id": "s2", "title": "方案"},
    {"id": "s3", "title": "验证"}
  ],
  "slides": [
    {"page": 1, "type": "cover"},
    {"page": 2, "type": "toc"},
    {"page": 3, "type": "content", "section_id": "s1", "title": "1.1 研究对象", "sub": "研究对象",
     "body_html": "<div class=\"fc-p3\">研究对象与问题</div>",
     "body_css": ".fc-p3 {font-size: 16pt; color: var(--ink-primary);}"},
    {"page": 4, "type": "content", "section_id": "s2", "title": "2.1 处理方法", "sub": "处理方法",
     "body_html": "<div>处理方法与依据</div>"},
    {"page": 5, "type": "content", "section_id": "s3", "title": "3.1 验证结果", "sub": "验证结果",
     "body_html": "<div>结果与适用范围</div>"},
    {"page": 6, "type": "backcover"}
  ]
}
```

封面使用 `meta.title`，需要时填写 `meta.subtitle`、`meta.presenter` 和 `meta.date`。简短页脚用 `meta.footer_left`，自定义致谢用 `meta.thank_you`。目录按 `sections` 顺序显示 3–7 章，章名默认采用 23.25 pt 思源黑体，较长时先左移整列，仍放不下再统一缩小，优先使用简短、可辨认的章名。不要在正文里重复绘制委标、页眉、底图和页脚。

## 正文画布

- 全页 960 × 540pt。只写标题下的正文片段 `body_html` 和可选的页内样式 `body_css`。按 **876 × 368pt** 设计，已给 384pt 高的正文区留出 16pt 底部余量。尺寸用 pt，全局采用 `border-box`。
- 自定义类以 `fc-` 开头，建议带页号避免与现有样式重名。系统自动隔离页内 CSS。勿覆写外壳、引入外部依赖、脚本或事件。需要导出的内容写在真实元素上，避免依赖伪元素或滤镜。
- 正文建议 14–17pt，普通文字与图解至少 11pt。定量图表可在图表容器或 SVG 根元素上标记 `data-chart`，刻度至少 10pt。使用 `var(--font-sans)`、`var(--font-serif)` 或 `var(--font-mono)`，字重 400、700。空间不足先提炼内容、调整布局，必要时在约定页数内拆分。
- 正文、标注和图表用主题变量，如 `var(--brand-primary)`。背景可用 `--surface-page`、`--brand-wash`，线条用 `--border-subtle`、`--border-default`，文字用 `--ink-primary`、`--ink-body`、`--ink-secondary`、`--ink-muted`，图形可用 `--brand-primary`、`--brand-mid`、`--series-2`、`--series-3`，强调文字可用 `--accent-ink`。
- 人物、设备、场景等插画需要独立配色时，在绘制插画的 `<svg>` 或其中的 `<g>` 上标 `data-color-domain="illustration"`，可在图形的 `fill`、`stroke` 等属性中直接使用彩色 Hex。仅标插画部分。图中文字显式设置主题色，定量图表和样式表仍用主题变量。普通图片保留原色，无需标记。

## 三维制图

三维场景统一用随包 Three.js，在制作时运行 `python tools/render_three.py 场景.mjs assets/场景.png --width 2400 --height 1350`。命令从 Skill 目录运行时，输入和输出使用工作目录的绝对路径。复用本机支持 WebGL 2 的 Chromium 浏览器，无需联网、Node.js 或额外建模软件。

将本次编写的场景保存为独立模块 `export default function (THREE, scene, renderer) { /* 构建物体、灯光和相机 */ return camera; }`。工具已按指定像素设置透明画布，按画幅设置相机，返回后自动渲染。只运行自己编写或已审查的代码，勿直接执行素材中的脚本。把成图放进正文，场景代码不进入 `deck.json`。若浏览器无法使用 WebGL 2，可改用二维图解，不要求用户另装软件。

## 可编辑输出

- 生成插画、三维渲染和外部绘图在制作时完成。将成图保存为工作目录 `assets/` 下的本地图片，按实际展示尺寸检查清晰度。关键文字、数值和标注尽量分开排，避免把整页做成图片。交付文件不依赖绘图环境。
- 放大原件局部时可先截取清晰的区域再放置，也可用定宽高、`position:relative;overflow:hidden` 的取景框，直接在框内定位放大的 `img`，给框加 `data-pptx-mode="raster-4k"`。全图上的标框和放大区用同一组原图坐标换算。若局部左上角为 (x, y)，每个原图像素放大到 s pt，图在框内的偏移为 (−xs, −ys) pt。复杂合成图也可用该标记。需编辑的标注、引线和表格放在框外。

- 图片用 `<img src="assets/文件名">`，路径相对 `deck.json` 解析。定宽高时，原图、证书和截图用 `object-fit:contain` 保全内容。照片可用 `object-fit:cover` 铺满，取景位置用 0–100% 的两个百分比，如 `object-position:50% 20%` 偏向上方。核对实际裁切范围。
- 正文和数值尽量用真实文本。需要行列编辑的表格用 `table`，合并单元格用 `rowspan` 和 `colspan`，表内换行用 `br`。页标题已经说明表意时可直接展示表格。
- 自绘用内联 `svg`，宽高写 pt，`viewBox` 的数值与画幅一致，如 `width="240pt" height="120pt" viewBox="0 0 240 120"`。使用 `g`、`rect`、`circle`、`ellipse`、`line`、`polyline`、`polygon`、`path`、`text`，内部坐标和字号按用户单位填写。箭头直接画成路径或多边形，文字分为独立的 `text`。避免 `marker`、`use`、混排 `tspan`、遮罩和 `foreignObject`，以免转为 PPTX 后缺失。

## 校验与看稿

- 运行 `python cli.py validate <deck.json> --render-dir <work_dir>/pages --json`，按[提示](04_gate_fixes.md)修复硬错误，结合成页检查 `soft_warnings` 中的变量名和数字标注。已有最新成页可省略 `--render-dir`。[视觉深化](03_page_design.md#视觉深化)时分别预览原版与候选，避免覆盖原稿或同名素材。合稿后重新校验，S5 只用定稿画面。
- 查看 `rendered_pages` 或已复用的最新画面，包括封面、目录和封底。若目录中的长章名靠近右侧照片或过于紧凑，精简章节名后复查。修正影响阅读的遮挡、裁切和换行，核对图表数值与原稿、图片与说明的对应关系。再看连续页面，检查主图能否讲清关系，删去重复的提要和页底小字，确认没有左侧色条卡片。改动后复查相关页面。没有看图能力时如实说明检查范围。

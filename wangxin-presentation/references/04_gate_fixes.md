# S4 / S5 校验与修复

运行 `python cli.py validate <deck.json> --json`。按 `page` 定位页面，结合 `message`、`detail` 和 `fix_hint` 修复后复查。硬错误会阻止导出，软提示按实际内容判断。

## 正文与外壳

| 错误码 | 如何处理 |
|---|---|
| `EMPTY_SLIDES` / `INVALID_SLIDE_TYPE` / `EMPTY_CONTENT_BODY` | 对照[编码示例](04_canvas_coding.md)，补齐页面、类型和正文。 |
| `MISSING_SLIDE_TITLE` / `INVALID_SLIDE_TITLE_FORMAT` / `INVALID_SLIDE_TITLE_NUMBER` / `SLIDE_TITLE_TOO_LONG` | 用 `X.Y 小节标题`，章号与章节一致，节号从 1 递增，同节跨页沿用标题。含编号最多 20 个等效字，ASCII 计半字，空白不计。 |
| `INVALID_NAV_STYLE` / `INVALID_SHELL_STYLE` / `SHELL_CSS_NAMESPACE_VIOLATION` / `SHELL_HTML_CLASS_VIOLATION` | 移除外壳覆盖项，正文自定义类使用独立的 `fc-` 前缀。 |
| `RAW_COLORED_HEX` | 正文、标注、定量图表和样式表改用主题变量。仅需保留固有色的 SVG 插画按[页面编码](04_canvas_coding.md#正文画布)标记局部色域。 |
| `UNRESOLVED_PAINT_VAR` | 软提示。直接引用的颜色变量在该元素上未定义，可能使线条消失、填色变黑。核对变量名和作用域，再看成页的线、点和图例。 |
| `CHART_LABEL_CROSSING` | 软提示。标为 `data-chart` 的 SVG 中，较粗的线条穿过数字标注区域。先看成页，若影响读数就挪开标注或加短引线。不会检查图片内部或所有遮挡。 |
| `FORBIDDEN_BACKDROP_FILTER` / `FORBIDDEN_COLOR_EMOJI` | 移除毛玻璃。需要图标时可自绘。 |
| `INVALID_SECTION_ID` | 按原稿章节修正正文页的 `section_id`，与章节列表中的 ID 对应。 |
| `FONT_SIZE_TOO_SMALL` / `CANVAS_OVERFLOW` | 检查实际尺寸、换行和 SVG 缩放。调整间距、布局或表达，保留原意与可读字号。 |
| `BROKEN_IMAGE` / `SLIDE_RENDER_ERROR` | 离线图片使用本地文件。检查素材、工作目录和页面语法。缺少画布测量结果时，确认浏览器可用后重新完整校验。 |
| `INVALID_TARGET_MINUTES` / `INVALID_SPEECH` | 检查目标分钟数和逐页讲词。每页 `seconds` 使用非负整数，省略时自动估算。 |
| `SPEECH_OVER_TARGET` | 软提示。整场计划超过目标，复核讲词取舍和读图停顿。 |

同一问题反复出现时，换用更简单、可可靠导出的表达。若缺少必要材料或无法满足约束，说明受影响的页码和原因，不以删去必要信息、缩小字号或跳过检查交付。

## 版本不匹配

遇到 `UNSUPPORTED_SCHEMA_VERSION` 时，先确认文件来源。纯自由画布的 2.1 稿可运行 `python tools/migrate_deck_21_to_22.py <deck.json>` 生成同目录副本，再校验和预览。`UNSUPPORTED_PLACEHOLDER` 或 `UNSUPPORTED_TOOLS` 表示稿件使用了已停用的接口，需要根据原材料重写对应内容。

---
name: wangxin-presentation
metadata:
  version: 1.0.2
description: >
  制作或翻新长江水利委员会网络与信息中心风格的 PPT，适用于网信中心项目申报、技术交流、工作汇报等场合。
  按材料策划逐页内容、设计正文和撰写讲稿，交付离线 HTML 演示台、可编辑 PPTX、4K 全图 PPTX 和 Word 逐页演讲稿。
---

# 网信中心 PPT 生成与翻新（`wangxin-presentation` · v1.0.2）

作者：jiaqi ding

本专版派生自 `linping-uni-ppt` v2.9.4，独立版本管理。使用随包的网信中心外壳。封面为三圆实景与蓝色弧带，目录为蓝色编号块与斜切大楼，正文保留单行章节导航、右上角白色委标和淡色流域底图，封底为白底曲线水景。正文在可用画布内自由设计。

让成稿像汇报者本人为这次场合准备的 PPT。先想听众要记住什么。S2 用熟悉的说法给章节和页面命名，选出值得展开的内容。S4 让听众一眼看到主要信息和依据，S5 沿着画面讲清需要解释的地方。各页详略随材料而定，一张表或一幅原图也可以独立成页。

## 一、全程约定

- **展示范围**。按用户提供的材料制作，保留原意、数字、单位和影响判断的限定，不替用户审定结论或逐页追加免责声明。除非另有要求，不开展事实核查。示意图不能冒充现场、实验结果或项目实物。
- **材料边界**。本次业务材料、内部汇报、截图和数据留在任务目录，未经明确授权不收录到 Skill、示例包或公开仓库。
- **与用户确认**。S1 只补问起草所需的客观信息。S2 末一次确认全稿内容和必要素材。遵守用户对素材、工具和呈现的明确要求。其余设计由 S4 自主决定，可按需使用当前环境的 AI 生图能力，无需用户点名或另行确认。
- **制作分工**。环境支持且能提高质量或节省时间时，主动派发子代理，尤其适合 S4 的[专项制图和关键页独立试画](references/03_page_design.md#按需分工)。主代理统筹整稿、核对事实、选稿并交付。无法派发时独立完成，保留同样的设计与验收要求。
- **结构与可读性**。全本通常 3–7 章，按内容和限时调整，不设分章过渡页。正文页标题用 `X.Y 小节标题`，含编号最多 20 个等效字。正文和图解至少 11pt，图表刻度至少 10pt。放不下时调整布局、精简或拆页，禁止缩字硬塞或截断。
- **视觉规范**。正文、标注和数据图表使用主题变量，插画可保留物体固有色，详见[页面编码](references/04_canvas_coding.md)。禁用毛玻璃 `backdrop-filter`、彩色 Emoji 和正文左侧色条卡片。图注紧随图表，不给每页套用固定的总结栏或说明栏。

## 二、S1–S6 标准工作流

每份汇报使用独立工作目录，按需加载当前阶段手册。已有确认稿时从需更新的阶段接续，修改后复查受影响的页面、讲词和成品。

| 阶段与手册 | 操作与检查 |
|---|---|
| [S1 分诊与素材](references/01_intake.md) | `init --no-download` 检查环境。按需 `ingest`，核对原图、数据、标题和汇报日期。 |
| [S2 逐页稿与内容确认](references/02_storyline.md) | 写 `storyline.md`，核对原页、附件和证据。构思值得创造的画面，可在当页简短批注。运行 `lint`，连读目录和页标题。在对话中用 Markdown 完整展示逐页稿，稿末区分公开查找和用户提供的项目，一次确认。 |
| [S3 素材补充](references/03_page_design.md#s3-素材补充) | 确认后仅查找仍需的公开素材，核对来源、清晰度和画幅，记录可用文件和缺项。无公开补图需求可跳过。 |
| [S4 正文设计](references/03_page_design.md#s4-正文设计)与[页面编码](references/04_canvas_coding.md) | 兼顾清晰、专业与视觉丰富性。主动为合适的场景试画 AI 插画，需要三维建模或渲染时统一使用[随包 Three.js](references/04_canvas_coding.md#三维制图)。用 HTML、CSS、SVG 和本地图片写入 `deck.json`（Schema `2.2`）。运行 `validate` 看初稿，默认做一轮[视觉深化](references/03_page_design.md#视觉深化)，实看新旧方案后择优定稿。报错时查[修复手册](references/04_gate_fixes.md)。 |
| [S5 逐页讲稿](references/05_speech.md) | 对照成页、原材料和已有备注写 `speech`。沿图讲清比较依据，翻页时交代容易混淆的变化。连读全稿，校验 `metrics.speech` 和实际限时，未给时长按稿估时。 |
| S6 导出与交付 | 用 `export` 从定稿导出离线 HTML 演示台、可编辑 PPTX、4K 全图防乱版 PPTX 和 Word 逐页演讲稿。 |

**S6 核对成品后直接交付。** 以本次 `export` 的返回结果为准，按 `files` 找到成功生成的文件，避免把上次遗留的同名文件当作新成品。对照要求和告警检查文件能否打开、各页图片与讲稿是否齐全、页序是否一致。

- 离线 HTML 试翻页，从底部工具栏打开演讲者视图，检查双屏同步和总览开合。检查本页完整讲稿、字号调节和翻页过渡语。交付时简短提示演讲者入口。
- 有办公软件时，对照两份 PPTX 的图表、标识、换行和裁切，留意 Word 分页。无法实机查看时，核对文件内的文字、图片和备注，说明未验证的部分。
- 发现问题先改源稿或素材，重新导出并复查受影响的成品。无需逐页确认，仍有影响使用的问题或须由用户决定的取舍时说明。

## 三、CLI 速查

文件版需完整解压并保留 `wangxin-presentation/` 目录，固定外壳素材随包提供。在该目录执行 `python -m pip install -r requirements.txt` 安装依赖。完整排版检查与导出需要 Chromium 系浏览器。当前 Python 缺少核心依赖时，`cli.py` 会尝试切换到已有虚拟环境。

```bash
python cli.py init --no-download --json
python cli.py ingest <paths...> --out <work_dir> --json
python cli.py lint <storyline.md> --base-dir <work_dir> --lang <zh|en|bilingual> --json
python cli.py validate <deck.json> [--render-dir <work_dir>/pages | --no-edge] --json
python cli.py export <deck.json> --out <out_dir> [--image-res 4k|2k] --json
```

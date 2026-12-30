# -*- coding: utf-8 -*-
"""网信中心 HTML 外壳。正文沿用 v2 单层导航、标题及页脚，固定页由 wangxin.py 生成。"""
from __future__ import annotations

from v2_runtime.shell import wangxin as WX

import html as html_mod
import math
import re
from typing import Any, Callable, Dict, List, Optional

from v2_runtime.core import color_engine as CE
from v2_runtime.core import layout_engine as LE
from v2_runtime.shell import shell_spec as SS

MediaResolver = Callable[[str], str]

_DANGEROUS_HTML_RE = re.compile(
    r"<\s*(script|iframe|object|embed|style|link|meta)\b[^>]*>.*?<\s*/\s*\1\s*>|"
    r"<\s*(script|iframe|object|embed|style|link|meta)\b[^>]*/?>|"
    r"\bon[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)|"
    r"javascript\s*:",
    re.IGNORECASE | re.DOTALL,
)


def safe_inline_html(text: Any) -> str:
    """保留安全行内学术排版标签（b/i/sub/sup/br/span/small），剔除危险脚本与事件属性。"""
    s = str(text if text is not None else "")
    if not s:
        return ""
    return _DANGEROUS_HTML_RE.sub("", s)


def esc_attr(val: Any) -> str:
    return html_mod.escape(str(val if val is not None else ""), quote=True)


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = CE.hex_to_rgb(hex_color)
    return f"rgba({r},{g},{b},{alpha:.3f})"


# ══════════════════════════════════════════════════════════════════════
# 一、CSS 变量束与基础幻灯片样式表（严守零滤镜 / 零左竖条 / 纯灰页脚）
# ══════════════════════════════════════════════════════════════════════

def build_theme_css_vars(school_color: str = "blue", color_tone: str = "vibrant") -> Dict[str, str]:
    """生成完整 CSS 自定义属性映射（含 W1 27-Token、三通道色槽、图表明度阶与封面不透明/半透明遮罩色）。"""
    tone = color_tone if color_tone in CE.VALID_TONES else "vibrant"
    bundle = CE.build_css_var_bundle(school_color)[tone]
    out = dict(bundle)

    bp = out["--brand-primary"]
    bd = out["--brand-deep"]
    bm = out["--brand-mid"]
    gold = out.get("--gold", "#CBB68A")
    gold_soft = out.get("--gold-soft", "#E4D3AE")

    out["--c-brand-deep"] = bd
    out["--c-brand-62"] = CE.mix_white(bp, 0.62)
    out["--c-brand-31"] = CE.mix_white(bp, 0.31)

    out["--cov-primary"] = bp
    out["--cov-deep"] = bd
    out["--cov-mid"] = bp
    out["--cov-bright"] = bm
    out["--cov-gold"] = gold
    out["--cover-gold"] = gold
    out["--cover-gold-soft"] = gold_soft
    out["--cov-paper"] = "#FFFFFF"
    out["--cov-ink-dark"] = "#111315"
    out["--cov-ink-mid"] = "#505862"
    out["--cov-ink-muted"] = "#68717D"
    out["--b6-eyebrow-col"] = CE.mix_colors(gold, "#4A3C28", 0.72)

    # 预计算实景渐变罩层色（完全避免 CSS filter 与 color-mix 兼容风险）
    deep_dark = CE.mix_black(bd, 0.92)
    out["--s1-tint-0"] = _rgba(deep_dark, 0.95)
    out["--s1-tint-1"] = _rgba(bp, 0.88)
    out["--s1-tint-2"] = _rgba(bp, 0.58)
    out["--s1-tint-3"] = _rgba(bd, 0.72)
    out["--band-veil-0"] = _rgba(bp, 0.78)
    out["--band-veil-1"] = _rgba(bd, 0.94)
    out["--b1-tint-0"] = _rgba(bd, 0.90)
    out["--b1-tint-1"] = _rgba(bp, 0.84)
    out["--b1-tint-2"] = _rgba(deep_dark, 0.92)
    return out


def build_theme_style_block(style: Dict[str, Any], scope: str = ":root") -> str:
    """将当前样式配置编译为 CSS 变量定义块。"""
    cvars = build_theme_css_vars(
        style.get("school_color", "blue"),
        style.get("color_tone", "vibrant"),
    )
    decls = ";".join(f"{k}:{v}" for k, v in cvars.items())
    return f"{scope}{{{decls};}}"


def build_base_slide_css(font_css: str = "") -> str:
    """生成全套 16:9 幻灯片（960pt × 540pt / 1280px × 720px）固定外壳样式。"""
    return f"""
{font_css}
:root {{
  --band-h: 340px;
  --s3-head: 152px;
  --grad-07: linear-gradient(90deg, var(--brand-deep) 0%, var(--brand-primary) 50%, var(--brand-mid) 78%, var(--brand-deep) 100%);
  --font-serif: "Noto Serif SC", "Source Han Serif SC", "思源宋体 CN", "Source Han Serif CN", "Songti SC", serif;
  --font-sans: "Noto Sans SC", "Source Han Sans SC", "思源黑体 CN", "Source Han Sans CN", "PingFang SC", "Microsoft YaHei", sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}}

/* ── 幻灯片公共画布（严格 16:9 = 960pt × 540pt = 1280px × 720px） ── */
.slide-stage-root {{
  position: relative;
  width: 1280px;
  height: 720px;
  overflow: hidden;
  background: #FFFFFF;
  color: var(--ink-body);
  font-family: var(--font-sans);
  -webkit-font-smoothing: antialiased;
}}
.slide-stage-root *, .slide-stage-root *::before, .slide-stage-root *::after {{
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}}

/* ── 正文页壳子（4 档导航 + 2 档单行标题 + 2 档纯中性灰页脚） ── */
.slide {{
  position: relative;
  width: 960pt;
  height: 540pt;
  background: white url("{WX.image_uri('body.jpg')}") center/100% 100% no-repeat;
  color: var(--ink-body);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}}
.slide .body {{
  position: relative;
  flex: 1;
  min-height: 0;
  padding: 20pt 42pt 12pt;
  display: flex;
  flex-direction: column;
}}
.slide .hd {{ flex-shrink: 0; position: relative; }}
.slide .title {{
  font: 700 25.5pt/1.24 var(--font-serif);
  letter-spacing: -.012em;
  color: var(--ink-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  position: relative;
}}
.slide .hrule {{
  position: relative;
  height: .75pt;
  background: var(--border-subtle);
  margin-top: 9pt;
}}
.slide .hrule-accent {{
  display: none;
  position: absolute;
  left: 0;
  bottom: 0;
  height: 2.75pt;
  width: 132.67pt;
  background: var(--brand-primary);
}}
.slide.t1 .title {{ padding-left: 14pt; }}
.slide.t1 .title::before {{
  content: "";
  position: absolute;
  left: 0;
  top: 3pt;
  width: 5.5pt;
  height: 25.5pt;
  border-radius: 1pt;
  background: var(--brand-primary);
}}
.slide.t3 .hrule {{ height: 1pt; margin-top: 9.5pt; }}
.slide.t3 .hrule-accent {{ display: block; }}

.slide .ct {{
  flex: 1;
  min-height: 0;
  margin-top: 16pt;
  position: relative;
}}
.slide .ct.le-mode {{ display: block; position: relative; }}

/* ── 正文纯中性灰单行页脚（26pt 高，严禁任何品牌彩色） ── */
.slide .ft {{
  position: relative;
  flex-shrink: 0;
  height: 26pt;
  padding: 0 42pt;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font: 400 10pt/1 var(--font-sans);
  color: var(--ink-muted);
}}
.slide .ft .meta {{ display: flex; align-items: center; gap: 6pt; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.slide .ft .meta .bar {{ color: var(--border-strong); }}
.slide .ft .pg {{ font-variant-numeric: tabular-nums; display: flex; align-items: center; gap: 4pt; white-space: nowrap; flex-shrink: 0; }}
.slide .ft .pg em {{ font-style: normal; color: var(--border-strong); }}
.slide.f0 .ft::before {{
  content: "";
  position: absolute;
  left: 42pt;
  right: 42pt;
  top: 0;
  height: .75pt;
  background: var(--border-subtle);
}}
.slide.f1 .ft {{
  background: var(--surface-subtle);
  border-top: .75pt solid var(--border-subtle);
  color: var(--ink-secondary);
}}
.slide.f1 .ft .pg .cur {{ color: var(--ink-primary); font-weight: 700; }}

/* ── 四档顶部导航条（含 6 章紧凑模式与校标联动） ── */
.brand-right {{ display: flex; align-items: center; gap: 6pt; flex-shrink: 0; }}
.brand-right img.school-logo-img {{ height: 19pt; width: auto; max-width: 82pt; object-fit: contain; display: block; }}
.brand-right.compact img.school-logo-img {{ height: 16pt; max-width: 72pt; }}
.brand-right img.school-wordmark-img {{ height: 15.5pt; width: auto; max-width: 98pt; object-fit: contain; display: block; }}
.brand-right.compact img.school-wordmark-img {{ height: 13.5pt; max-width: 82pt; }}
.brand-right .school-zh {{ font: 700 11.5pt/1 var(--font-serif); color: #FFFFFF; letter-spacing: .14em; white-space: nowrap; }}
.brand-right.on-light .school-zh {{ color: var(--brand-primary); }}
.brand-right.compact .school-zh {{ font-size: 10.5pt; }}
.sep-line-dark {{ width: .75pt; height: 18pt; background: rgba(255,255,255,.24); flex-shrink: 0; }}

.nav-s1 {{
  width: 960pt; height: 44pt; padding: 0 11.25pt 0 42pt;
  background: linear-gradient(90deg, {WX.NAV_CSS});
  display: flex; align-items: center; justify-content: space-between; gap: 61.75pt; flex-shrink: 0;
}}
.nav-s1 .nb-list {{ flex:1; justify-content:space-between; display: flex; align-items: center; gap: 16pt; min-width: 0; }}
.nav-s1.dense .nb-list {{ gap: 6pt; }}
.nav-s1 .wx-icon {{ margin-left: 2pt; flex: none; height: 30pt; width: auto; }}
.nav-s1 .nb-sec {{ display: flex; flex-direction: column; align-items: center; gap: 4.5pt; }}
.nav-s1 .nb-title {{
  font: 400 11.5pt/1 var(--font-sans); letter-spacing: .03em; color: rgba(255,255,255,.66);
  white-space: nowrap; display: flex; align-items: center; gap: 4.5pt;
}}
.nav-s1.dense .nb-title {{ font-size: 10.2pt; gap: 3pt; }}
.nav-s1 .nb-sec.done .nb-title {{ color: rgba(255,255,255,.84); }}
.nav-s1 .nb-sec.active .nb-title {{ color: #FFFFFF; font-weight: 700; }}
.nav-s1 .nb-num {{ font-size: 10pt; line-height: 1; padding: 1.5pt 0; border-radius: 2.5pt; font-variant-numeric: tabular-nums; }}
.nav-s1 .nb-sec.active .nb-num {{ padding: 1.5pt 4pt; background: #FFFFFF; color: var(--brand-primary); font-weight: 700; }}
.nav-s1 .nb-dots {{ display: flex; gap: 5pt; }}
.nav-s1.dense .nb-dots {{ gap: 3.5pt; }}
.nav-s1 .nb-dot {{ width: 4.5pt; height: 4.5pt; border-radius: 50%; border: 1pt solid rgba(255,255,255,.44); }}
.nav-s1 .nb-dot.up {{ border-color: rgba(255,255,255,.80); }}
.nav-s1 .nb-dot.filled {{ background: #FFFFFF; border-color: #FFFFFF; }}

.nav-s2 {{
  width: 960pt; height: 40pt; padding: 0 42pt;
  background: var(--surface-subtle); border-bottom: .75pt solid var(--border-subtle);
  display: flex; align-items: center; justify-content: space-between; gap: 16pt; flex-shrink: 0;
}}
.nav-s2 .s2-list {{ display: flex; align-items: center; gap: 6pt; min-width: 0; }}
.nav-s2.dense .s2-list {{ gap: 4pt; }}
.nav-s2 .s2-item {{
  display: flex; align-items: center; gap: 4pt; padding: 4pt 10pt; border-radius: 999px;
  font: 400 11.5pt/1 var(--font-sans); color: var(--ink-muted); white-space: nowrap;
}}
.nav-s2.dense .s2-item {{ padding: 3.5pt 7pt; font-size: 10.2pt; }}
.nav-s2 .s2-item.done {{ color: var(--ink-secondary); }}
.nav-s2 .s2-item.active {{ background: var(--brand-primary); color: #FFFFFF; font-weight: 700; }}
.nav-s2 .s2-num {{ font-size: 10pt; opacity: .85; font-variant-numeric: tabular-nums; }}

.nav-s3 {{
  width: 960pt; height: 38pt; padding: 0 42pt;
  background: transparent; border-bottom: .75pt solid var(--border-subtle);
  display: flex; align-items: stretch; justify-content: space-between; gap: 16pt; flex-shrink: 0;
}}
.nav-s3 .s3-list {{ display: flex; align-items: stretch; gap: 22pt; min-width: 0; }}
.nav-s3.dense .s3-list {{ gap: 13pt; }}
.nav-s3 .s3-item {{
  display: flex; align-items: center; gap: 5pt; position: relative;
  font: 400 11.5pt/1 var(--font-sans); color: var(--ink-muted); white-space: nowrap;
}}
.nav-s3.dense .s3-item {{ font-size: 10.2pt; gap: 3.5pt; }}
.nav-s3 .s3-item.done {{ color: var(--ink-secondary); }}
.nav-s3 .s3-item.active {{ color: var(--brand-primary); font-weight: 700; }}
.nav-s3 .s3-item.active::after {{
  content: ""; position: absolute; left: 0; right: 0; bottom: -.75pt; height: 2pt; background: var(--brand-primary);
}}
.nav-s3 .s3-num {{ font-family: var(--font-serif); font-size: 10.5pt; opacity: .78; }}

.nav-s4 {{ width: 960pt; display: flex; flex-direction: column; flex-shrink: 0; }}
.nav-s4 .s4-top {{
  height: 29pt; padding: 0 42pt; background: var(--grad-07);
  display: flex; align-items: stretch; justify-content: space-between; gap: 16pt;
}}
.nav-s4 .s4-l1-list {{ display: flex; align-items: stretch; gap: 20pt; min-width: 0; }}
.nav-s4.dense .s4-l1-list {{ gap: 12pt; }}
.nav-s4 .s4-l1 {{
  display: flex; align-items: center; font: 400 11pt/1 var(--font-sans);
  color: rgba(255,255,255,.64); white-space: nowrap;
}}
.nav-s4.dense .s4-l1 {{ font-size: 10pt; }}
.nav-s4 .s4-l1.done {{ color: rgba(255,255,255,.82); }}
.nav-s4 .s4-l1.active {{ color: #FFFFFF; font-weight: 700; }}
.nav-s4 .s4-sub {{
  height: 20pt; padding: 0 42pt; background: var(--surface-subtle);
  border-bottom: .75pt solid var(--border-subtle);
  display: flex; align-items: center; gap: 10pt; overflow: hidden;
}}
.nav-s4 .s4-l2 {{ font: 400 10pt/1 var(--font-sans); color: var(--ink-muted); white-space: nowrap; }}
.nav-s4 .s4-l2.done {{ color: var(--ink-secondary); }}
.nav-s4 .s4-l2.active {{ color: var(--brand-primary); font-weight: 700; }}
.nav-s4 .s4-sep-line {{ width: .75pt; height: 9pt; background: var(--border-strong); flex-shrink: 0; }}

/* ── 封面与封底（1280×720px，零 CSS filter） ── */
.tex-svg {{ position: absolute; left: 0; top: 0; width: 100%; height: 100%; display: block; pointer-events: none; }}
.brand-row {{ align-items: center; gap: 14px; display: inline-flex; }}
.brand-col {{ display: flex; flex-direction: column; gap: 2px; }}
.center-col {{ align-items: center; text-align: center; }}
.cover-wordmark-img {{ height: 24px; width: auto; max-width: 175px; object-fit: contain; display: block; }}
.bz-w {{ font: 700 21px/1.15 var(--font-serif); color: #FFFFFF; letter-spacing: .16em; }}
.be-w {{ font: 400 9.5px/1.1 var(--font-serif); color: rgba(242,224,194,.86); letter-spacing: .18em; }}
.bz-c {{ font: 700 22px/1.15 var(--font-serif); color: var(--cov-primary); letter-spacing: .2em; }}
.be-c {{ font: 400 9.5px/1.1 var(--font-serif); color: var(--cov-ink-mid); letter-spacing: .22em; }}
.gold-bar {{ width: 3px; height: 26px; background: var(--cov-gold); flex-shrink: 0; }}
.cov-rule {{ width: 64px; height: 3px; background: var(--cov-gold); }}
.meta-k {{ font-size: 11.5px; color: #DFC295; letter-spacing: .14em; margin-bottom: 4px; }}
.meta-v {{ font: 700 16.5px var(--font-serif); color: #FFFFFF; }}
.cov-frame {{ position: absolute; inset: 30px 36px; border: 1px solid rgba(226,195,148,.24); pointer-events: none; z-index: 2; }}
.bg-photo {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: 62% 46%; }}

.s1 {{ width: 1280px; height: 720px; position: relative; overflow: hidden; background: var(--cov-deep); color: #FFFFFF; }}
.s1-tint {{
  position: absolute; inset: 0;
  background:
    linear-gradient(96deg, var(--s1-tint-0) 0%, var(--s1-tint-1) 44%, var(--s1-tint-2) 72%, var(--s1-tint-3) 100%),
    linear-gradient(180deg, rgba(12,8,10,.34) 0%, rgba(12,8,10,0) 24%, rgba(12,8,10,.16) 74%, rgba(10,6,8,.66) 100%);
}}
.s1-inner {{ position: relative; z-index: 3; height: 100%; padding: 62px 84px 54px; display: flex; flex-direction: column; justify-content: space-between; }}
.s1-top {{ display: flex; align-items: center; justify-content: space-between; gap: 16px; }}
.s1-brand {{ display: flex; align-items: center; gap: 18px; min-width: 0; }}
.s1-brand .seal-img {{ height: 42px; width: auto; max-width: 140px; object-fit: contain; display: block; }}
.s1-vsep {{ width: 1px; height: 24px; background: rgba(226,195,148,.42); flex-shrink: 0; }}
.s1-dept {{ font-size: 14px; color: rgba(248,238,224,.88); letter-spacing: .06em; }}
.s1-badge {{ font-size: 13px; color: var(--cover-gold-soft); letter-spacing: .08em; white-space: nowrap; flex-shrink: 0; }}
.s1-main {{ max-width: 700pt; margin-top: 10px; }}
.s1-title {{ font: 700 44px/1.28 var(--font-serif); letter-spacing: .02em; color: #FFFFFF; }}
.s1-main .cov-rule {{ width: 76px; margin: 24px 0 20px; }}
.s1-sub {{ font: 400 20px/1.4 var(--font-serif); color: #F4E2C6; margin-bottom: 10px; }}
.s1-authors {{ font-size: 13.5px; color: rgba(255,255,255,.78); }}
.s1-foot {{ border-top: 1px solid rgba(226,195,148,.32); padding-top: 18px; display: flex; gap: 84px; flex-wrap: nowrap; }}
.s1-foot:empty {{ border-top: 0; }}

.s3 {{ width: 1280px; height: 720px; position: relative; overflow: hidden; background: var(--cov-paper); color: var(--cov-ink-dark); }}
.s3-wrap {{ width: 100%; height: 100%; display: flex; flex-direction: column; }}
.s3-header {{ height: var(--s3-head); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; flex-shrink: 0; }}
.s3-header .seal-img {{ height: 54px; max-width: 220px; object-fit: contain; display: block; }}
.s3-header .cover-wordmark-img {{ height: 31px; }}
.s3-header .bz-c {{ font-size: 27px; }}
.s3-header .be-c {{ font-size: 10px; }}
.s3-dept {{ font-size: 14px; color: #41424a; letter-spacing: .16em; }}
.s3 .band {{ border: 0; }}
.band {{
  position: relative; height: var(--band-h); flex-shrink: 0; overflow: hidden;
  border-top: 2.5px solid var(--cov-gold); border-bottom: 2.5px solid var(--cov-gold);
  background: var(--cov-deep); display: flex; align-items: center; justify-content: center;
}}
.band-photo {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: 50% 44%; opacity: .30; }}
.band-veil {{ position: absolute; inset: 0; background: radial-gradient(ellipse 62% 85% at 50% 50%, var(--band-veil-0) 0%, var(--band-veil-1) 100%); }}
.band-line {{ position: absolute; inset: 18px 48px; border: 1px solid rgba(226,195,148,.24); pointer-events: none; z-index: 2; }}
.band-content {{ position: relative; z-index: 3; text-align: center; padding: 0 96px; display: flex; flex-direction: column; align-items: center; }}
.s3 .band-content {{ width: 100%; transform: translateY(-1px); overflow-wrap: anywhere; }}
.s3-title {{ font: 700 46px/1.3 var(--font-serif); letter-spacing: .025em; color: #FFFFFF; margin: 0; text-wrap: balance; }}
.s3 .band-content .cov-rule {{ position: relative; width: 150px; height: 1px; margin: 27px auto 24px; background: linear-gradient(to right, transparent, #ffdfaa 45%, transparent 45%, transparent 55%, #ffdfaa 55%, transparent); }}
.s3 .cov-rule::after {{ content:""; position:absolute; top:-2.5px; left:calc(50% - 3px); width:6px; height:6px; background:#ffe0a6; transform:rotate(45deg); }}
.s3-sub {{ font: 400 21px/1.38 "Times New Roman", var(--font-serif); color: #fff1cf; letter-spacing: .022em; margin-bottom: 9px; }}
.s3-authors {{ font-size: 15px; letter-spacing: .035em; color: #fff4ea; opacity: .84; }}
.s3-footer {{ flex: 1; display: flex; align-items: center; justify-content: center; padding: 0 102px 12px; }}
.s3-meta-row {{ width: 100%; display: grid; align-items: center; text-align: center; overflow-wrap: anywhere; }}
.s3 .lt-div {{ height: 44px; background: #e7dad2; }}
.s3 .meta-k {{ font-size: 14px; letter-spacing: .2em; color: #6d6766; margin-bottom: 10px; }}
.s3 .meta-v {{ color: #271c1c; font-size: 20px; letter-spacing: .025em; }}
.lt-div {{ width: 1px; height: 46px; background: #DCE0E7; }}
.b4 .meta-k {{ color: var(--cov-ink-muted); letter-spacing: .16em; }}
.b4 .meta-v {{ color: var(--cov-ink-dark); font-size: 17px; }}

/* 封底（纯白极简 / 全幅深色 / 横幅同构） */
.b1 {{ width: 1280px; height: 720px; position: relative; overflow: hidden; background: var(--cov-deep); color: #FFFFFF; }}
.b1-tint {{ position: absolute; inset: 0; background: radial-gradient(ellipse 58% 66% at 50% 54%, var(--b1-tint-0) 0%, var(--b1-tint-1) 62%, var(--b1-tint-2) 100%); }}
.b1-inner {{ position: absolute; inset: 0; z-index: 3; display: flex; flex-direction: column; align-items: center; padding: 84px 80px 70px; }}
.b1-brand {{ height: 48px; display: flex; align-items: center; justify-content: center; }}
.b1-brand .seal-img {{ height: 42px; width: auto; max-width: 140px; object-fit: contain; display: block; }}
.b1-center {{ flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding-bottom: 8px; }}
.b1-title {{ font: 700 72px/1.22 var(--font-serif); letter-spacing: .12em; color: #FFFFFF; }}
.b1-center .cov-rule {{ margin: 24px 0 20px; }}
.b1-sub {{ font: 400 20px/1.4 var(--font-serif); color: #F4E2C6; letter-spacing: .10em; }}
.inline-meta {{ display: flex; justify-content: center; align-items: center; gap: 18px; font-size: 13.5px; letter-spacing: .08em; }}
.inline-meta i {{ width: 1px; height: 13px; display: inline-block; }}
.b1 .inline-meta {{ color: rgba(255,255,255,.78); }}
.b1 .inline-meta i {{ background: rgba(226,195,148,.5); }}

.b4 {{ width: 1280px; height: 720px; position: relative; overflow: hidden; background: var(--cov-paper); color: var(--cov-ink-dark); }}
.b4-wrap {{ width: 100%; height: 100%; display: flex; flex-direction: column; }}
.b4-header {{ height: var(--s3-head); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 7px; flex-shrink: 0; }}
.b4-header .seal-img {{ height: 42px; width: auto; max-width: 140px; object-fit: contain; display: block; }}
.b4-title {{ font: 700 64px/1.22 var(--font-serif); color: #FFFFFF; letter-spacing: .12em; }}
.b4 .band-content .cov-rule {{ margin: 20px 0 16px; }}
.b4-sub {{ font: 400 20px/1.4 var(--font-serif); color: #F6E6CE; letter-spacing: .10em; }}
.b4-footer {{ flex: 1; display: flex; align-items: center; justify-content: center; }}
.b4-meta {{ display: grid; grid-template-columns: 280px 1px 280px; align-items: center; text-align: center; }}

.b6 {{ width: 1280px; height: 720px; position: relative; overflow: hidden; background: #FFFFFF; color: var(--cov-ink-dark); }}
.b6-watermark {{ position: absolute; left: 50%; top: 50%; width: 380px; height: 380px; margin: -190px 0 0 -190px; opacity: .045; object-fit: contain; pointer-events: none; }}
.b6-brand {{ position: absolute; left: 0; right: 0; top: 88px; display: flex; flex-direction: column; align-items: center; gap: 7px; }}
.b6-brand .seal-img {{ height: 42px; width: auto; max-width: 140px; object-fit: contain; display: block; }}
.b6-center {{ position: absolute; left: 80px; right: 80px; top: 230px; display: flex; flex-direction: column; align-items: center; text-align: center; }}
.b6-title {{ font: 700 72px/1.22 var(--font-serif); letter-spacing: .12em; color: var(--cov-primary); }}
.b6-center .cov-rule {{ margin: 24px 0 20px; }}
.b6-sub {{ font: 400 20px/1.4 var(--font-serif); color: var(--cov-ink-mid); letter-spacing: .10em; }}
.b6 .inline-meta {{ position: absolute; left: 0; right: 0; bottom: 64px; color: var(--cov-ink-muted); }}
.b6 .inline-meta i {{ background: #DCE0E7; }}
.b6-strip {{ position: absolute; left: 0; right: 0; bottom: 0; height: 12px; background: var(--cov-primary); }}
.b6-strip-gold {{ position: absolute; left: 0; right: 0; bottom: 16px; height: 1.5px; background: var(--cov-gold); }}

/* ── 目录页（当前 T4-1 左栏使用实景或水纹，支持 3–6 章与页码显隐） ── */
.toc-s {{ width: 1280px; height: 720px; position: relative; overflow: hidden; background: #FFFFFF; color: var(--ink-body); }}
.toc-s.hide-pg .pg-tag {{ display: none !important; }}
.pg-tag {{ font: 400 13.5px/1 var(--font-sans); font-variant-numeric: tabular-nums; color: var(--ink-muted); white-space: nowrap; flex-shrink: 0; }}
.eyebrow-lt {{ font: 700 12px/1 var(--font-sans); letter-spacing: .30em; color: var(--brand-primary); display: inline-flex; align-items: center; gap: 10px; }}
.eyebrow-dk {{ font: 700 12px/1 var(--font-sans); letter-spacing: .36em; color: var(--cover-gold); }}
.ctr-ls {{ padding-left: .36em; }}
.vt {{ writing-mode: vertical-rl; font-family: var(--font-serif); font-weight: 700; letter-spacing: .34em; line-height: 1; }}
.t1v2-left .hz {{ font: 700 40px/1.12 var(--font-serif); color: var(--ink-primary); letter-spacing: .02em; }}
.t1v2-left.is-en {{ flex-direction: column; align-items: flex-start; justify-content: center; gap: 14px; }}
.t1v2-left.is-en .t1v2-side {{ flex-direction: row; align-items: center; gap: 12px; }}
.t1v2-left.is-en .t1v2-rule {{ width: 42px; height: 3px; }}
.t1v2-left.is-en .t1v2-en {{ writing-mode: horizontal-tb; letter-spacing: .28em; }}
.t4v1-title .hz {{ font: 700 38px/1.15 var(--font-serif); color: #FFFFFF; letter-spacing: .04em; text-align: center; }}
.gold-rule {{ width: 62px; height: 3px; background: var(--cover-gold); }}
.rl {{ width: 100%; }}
.rl.rules {{ border-top: 2px solid var(--ink-primary); border-bottom: 1.5px solid var(--ink-primary); }}
.rl.rules .rl-row:last-child {{ border-bottom: 0; }}
.rl.hair .rl-row:first-child {{ border-top: 1px solid var(--border-subtle); }}
.rl-row {{ display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: var(--rp) 6px; border-bottom: 1px solid var(--border-subtle); }}
.rl-l {{ display: flex; align-items: baseline; gap: 26px; min-width: 0; }}
.rl-num {{ font: 700 var(--nf)/1 var(--font-sans); color: var(--brand-primary); font-variant-numeric: tabular-nums; width: calc(var(--nf) * 1.5); flex-shrink: 0; }}
.rl-ch {{ font: 700 var(--tf)/1.3 var(--font-serif); color: var(--ink-primary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.rl.vs .rl-row {{ padding-left: 0; padding-right: 0; }}
.rl.vs .rl-l {{ align-items: center; gap: 22px; }}
.rl-vsep {{ width: 1.5px; height: calc(var(--tf) * .92); background: var(--brand-border); flex-shrink: 0; }}

.toc-s.t1 {{ padding: 44px 56px 52px; display: flex; flex-direction: column; }}
.t1-top {{ height: 38px; display: flex; align-items: center; justify-content: flex-end; flex-shrink: 0; }}
.t1v2 .t1-body {{ flex: 1; min-height: 0; display: grid; grid-template-columns: 188px 1fr; column-gap: 80px; }}
.t1v2-left {{ display: flex; align-items: center; gap: 22px; padding-bottom: 36px; }}
.t1v2-left .vt {{ font-size: 88px; color: var(--ink-primary); }}
.t1v2-side {{ display: flex; flex-direction: column; align-items: center; gap: 16px; }}
.t1v2-rule {{ width: 3px; height: 56px; background: var(--brand-primary); }}
.t1v2-en {{ writing-mode: vertical-rl; font: 700 12px var(--font-sans); letter-spacing: .4em; color: var(--brand-primary); }}
.t1-right {{ display: flex; flex-direction: column; justify-content: center; padding-bottom: 16px; }}

.t1v3 {{ padding: 52px 56px 56px; display: flex; flex-direction: column; }}
.t1v3-hd {{ display: flex; align-items: flex-end; justify-content: space-between; padding-bottom: 20px; border-bottom: 2px solid var(--ink-primary); flex-shrink: 0; }}
.t1v3-tt {{ display: flex; align-items: baseline; gap: 24px; }}
.t1v3-h {{ font: 700 56px/1 var(--font-serif); color: var(--ink-primary); letter-spacing: .2em; }}
.t1v3-stage {{ flex: 1; display: flex; align-items: center; padding-top: 12px; }}
.t1v3-grid {{ display: grid; grid-auto-flow: column; column-gap: 72px; width: 100%; }}
.t1v3-it {{ display: flex; align-items: baseline; gap: 24px; padding: var(--rp) 4px; border-bottom: 1px solid var(--border-subtle); min-width: 0; }}
.t1v3-it.first {{ border-top: 1px solid var(--border-subtle); }}
.t1v3-n {{ font: 700 var(--nf)/1 var(--font-sans); color: var(--brand-primary); font-variant-numeric: tabular-nums; width: calc(var(--nf) * 1.4); flex-shrink: 0; }}
.t1v3-ch {{ font: 700 var(--tf)/1.3 var(--font-serif); color: var(--ink-primary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.t1v3-it .pg-tag {{ margin-left: auto; }}

.pn {{ position: absolute; overflow: hidden; background: var(--brand-deep); color: #FFFFFF; }}
.pn-photo, .pn-tint {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }}
.pn-frame {{ position: absolute; border: 1px solid rgba(226,195,148,.26); pointer-events: none; z-index: 2; }}
.gold-div {{ position: absolute; top: 0; width: {SS.TOC_DIVIDER_PX}px; height: 720px; background: var(--cover-gold); z-index: 4; }}
.t4v1-inner {{ position: relative; z-index: 3; height: 100%; padding: 54px 26px; display: flex; flex-direction: column; align-items: center; }}
.t4v1-title {{ flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 26px; padding-bottom: 36px; }}
.t4v1-right .rl-row {{ min-height: calc(2 * var(--rp) + 1.3 * var(--tf) + 1px); padding-block: 0; }}
.t4v1-right .rl-ch {{ white-space: normal; overflow-wrap: anywhere; text-wrap: balance; }}
.t4v1-title .vt {{ font-size: 86px; color: #FFFFFF; }}
.t4v1-title .gold-rule {{ width: 40px; }}
.t4v1-right {{ position: absolute; left: {SS.TOC_PANEL_PX + SS.TOC_DIVIDER_PX}px; right: 0; top: 0; bottom: 0; padding: 52px 88px 52px 84px; display: flex; flex-direction: column; justify-content: center; }}

.bn {{ position: relative; overflow: hidden; flex-shrink: 0; background: var(--brand-deep); color: #FFFFFF; border-bottom: 3px solid var(--cover-gold); }}
.bn-line {{ position: absolute; inset: 16px 42px; border: 1px solid rgba(226,195,148,.22); pointer-events: none; z-index: 2; }}
.bn-inner {{ position: relative; z-index: 3; height: 100%; padding: 0 56px; display: flex; align-items: center; justify-content: space-between; }}
.t5v3 {{ display: flex; flex-direction: column; }}
.t5v3-h {{ font: 700 50px/1.1 var(--font-serif); color: #FFFFFF; letter-spacing: .18em; margin-top: 8px; }}
.t5v3-stage {{ flex: 1; padding: 36px 56px 62px; display: flex; align-items: center; }}
.t5v3-grid {{ display: grid; grid-auto-flow: column; column-gap: 64px; width: 100%; }}
.t5v3-it {{ display: flex; align-items: center; gap: 20px; padding: var(--rp) 0; border-bottom: 1px solid var(--border-subtle); min-width: 0; }}
.t5v3-it.first {{ border-top: 1px solid var(--border-subtle); }}
.t5v3-sq {{
  width: var(--sq); height: var(--sq); border-radius: 2px; flex-shrink: 0;
  background: var(--brand-primary); color: #FFFFFF;
  display: flex; align-items: center; justify-content: center;
  font: 700 var(--nf) var(--font-sans); font-variant-numeric: tabular-nums;
}}
.t5v3-ch {{ font: 700 var(--tf)/1.3 var(--font-serif); color: var(--ink-primary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.t5v3-it .pg-tag {{ margin-left: auto; }}
.t5v3-foot {{ position: absolute; left: 0; right: 0; bottom: 0; height: 24px; background: var(--grad-07); border-top: 2.5px solid var(--cover-gold); }}
"""


# ══════════════════════════════════════════════════════════════════════
# 二、纯矢量肌理底纹生成器（弦光月牙 / 鎏金双绸 / 几何云阵，零 Canvas 依赖）
# ══════════════════════════════════════════════════════════════════════

def render_texture_svg(
    tex_id: str,
    width: int,
    height: int,
    geo: str = "left",
    uid: str = "t1",
) -> str:
    """生成高精纯矢量底纹 SVG（直接委托 core.shell_spec 唯一事实源，与 PPTX 高清底纹 100% 同源）。"""
    return SS.build_texture_svg(tex_id, width, height, geo=geo, uid=uid, include_bg=True)


# ══════════════════════════════════════════════════════════════════════
# 三、校标与身份渲染（严格联动 实景+校徽 / 校徽+肌理 / 纯字）
# ══════════════════════════════════════════════════════════════════════

def render_brand_emblem_svg(color: str, size_pt: float) -> str:
    """内置简约矢量学府徽标（无自定义校徽图片时用于校徽档位兜底）。"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size_pt:g}pt" height="{size_pt:g}pt" '
        f'viewBox="0 0 32 32" fill="none" style="display:block;flex-shrink:0;">'
        f'<circle cx="16" cy="16" r="14.2" stroke="{color}" stroke-width="1.8"/>'
        f'<circle cx="16" cy="16" r="10.8" stroke="{color}" stroke-width=".9" stroke-opacity=".72"/>'
        f'<path d="M11 20.5V12.2C11 11.4 11.7 10.8 12.6 10.8H19.4C20.3 10.8 21 11.4 21 12.2V20.5" '
        f'stroke="{color}" stroke-width="1.5" stroke-linecap="round"/>'
        f'<path d="M9.5 21.2H22.5M16 10.8V21.2M13.3 14.5H18.7" '
        f'stroke="{color}" stroke-width="1.4" stroke-linecap="round"/></svg>'
    )


def _resolve_media(src: str, media_resolver: Optional[MediaResolver]) -> str:
    if not src:
        return ""
    if media_resolver is not None:
        return media_resolver(src)
    return src


def _school_display_info(deck: Dict[str, Any]) -> Dict[str, str]:
    style = deck.get("style") or {}
    return {
        "zh": str(style.get("school_name") or "").strip(),
        "en": str(style.get("school_name_en") or "").strip(),
    }


def _cover_brand_html(
    deck: Dict[str, Any],
    on_dark: bool,
    center: bool = False,
    media_resolver: Optional[MediaResolver] = None,
) -> str:
    style = deck.get("style") or {}
    tier = style.get("cover_tier", "L2")
    info = _school_display_info(deck)
    logo, wordmark, combined = SS.brand_images(style, on_dark)
    logo_src = _resolve_media(logo, media_resolver)
    wordmark_src = _resolve_media(wordmark, media_resolver)
    if not (info["zh"] or info["en"] or logo_src or wordmark_src):
        return ""

    zh_cls = "bz-w" if on_dark else "bz-c"
    en_cls = "be-w" if on_dark else "be-c"
    en_html = f'<span class="{en_cls}">{esc_attr(info["en"])}</span>' if info["en"] else ""
    zh_html = (
        f'<img class="cover-wordmark-img" src="{esc_attr(wordmark_src)}" alt="{esc_attr(info["zh"])}"/>'
        if wordmark_src
        else f'<span class="{zh_cls}">{esc_attr(info["zh"])}</span>'
    )
    txt_col = f'<div class="brand-col{" center-col" if center else ""}">{zh_html}{en_html}</div>'

    if combined:
        txt_col = ""
    if tier == "L3":
        if on_dark:
            right_bar = '<span class="gold-bar"></span>' if center else ""
            return f'<div class="brand-row"><span class="gold-bar"></span>{txt_col}{right_bar}</div>'
        return txt_col

    if logo_src:
        seal = f'<img class="seal-img" src="{esc_attr(logo_src)}" alt="{esc_attr(info["zh"])}"/>'
    else:
        seal = render_brand_emblem_svg("#FFFFFF" if on_dark else "var(--cov-primary)", 30.0)
    return f'<div class="brand-row">{seal}{txt_col}</div>'


def _toc_brand_html(
    deck: Dict[str, Any],
    on_dark: bool,
    media_resolver: Optional[MediaResolver] = None,
) -> str:
    style = deck.get("style") or {}
    tier = style.get("cover_tier", "L2")
    info = _school_display_info(deck)
    logo, wordmark, combined = SS.brand_images(style, on_dark)
    logo_src = _resolve_media(logo, media_resolver)
    wordmark_src = _resolve_media(wordmark, media_resolver)
    if not (info["zh"] or info["en"] or logo_src or wordmark_src):
        return ""
    col = "#FFFFFF" if on_dark else "var(--brand-primary)"
    en_col = "rgba(242,224,194,.84)" if on_dark else "var(--ink-muted)"

    if tier == "L3":
        bar_col = "var(--cover-gold)" if on_dark else "var(--brand-primary)"
        seal = f'<span style="width:3px;height:22px;background:{bar_col};flex-shrink:0;"></span>'
    elif logo_src:
        seal = f'<img src="{esc_attr(logo_src)}" style="height:30px;width:auto;max-width:110px;object-fit:contain;display:block;flex-shrink:0;" alt="{esc_attr(info["zh"])}"/>'
    else:
        seal = render_brand_emblem_svg(col, 22.0)

    if combined:
        return seal
    en_span = (
        f'<span style="font:400 8.5px/1.1 var(--font-serif);color:{en_col};letter-spacing:.16em;">{esc_attr(info["en"])}</span>'
        if info["en"]
        else ""
    )
    zh_ls = ".08em" if len(info["zh"]) >= 6 else ".16em"
    zh_node = (
        f'<img class="toc-wordmark-img" src="{esc_attr(wordmark_src)}" style="height:21px;width:auto;max-width:155px;object-fit:contain;display:block;" alt="{esc_attr(info["zh"])}"/>'
        if wordmark_src
        else f'<span style="font:700 18px/1.15 var(--font-serif);color:{col};letter-spacing:{zh_ls};white-space:nowrap;">{esc_attr(info["zh"])}</span>'
    )
    return (
        f'<div style="display:inline-flex;align-items:center;gap:10px;">{seal}'
        f'<div style="display:flex;flex-direction:column;gap:1px;">'
        f"{zh_node}"
        f"{en_span}</div></div>"
    )


def _nav_brand_right_html(
    deck: Dict[str, Any],
    on_light: bool,
    compact: bool,
    media_resolver: Optional[MediaResolver] = None,
) -> str:
    style = deck.get("style") or {}
    tier = style.get("cover_tier", "L2")
    info = _school_display_info(deck)
    logo, wordmark, combined = SS.brand_images(style, on_dark=not on_light)
    logo_src = _resolve_media(logo, media_resolver)
    wordmark_src = _resolve_media(wordmark, media_resolver)
    if not (info["zh"] or logo_src or wordmark_src):
        return ""
    cls = f'brand-right{" on-light" if on_light else ""}{" compact" if compact else ""}'
    zh_node = (
        f'<img class="school-wordmark-img" src="{esc_attr(wordmark_src)}" alt="{esc_attr(info["zh"])}"/>'
        if wordmark_src
        else f'<span class="school-zh">{esc_attr(info["zh"])}</span>'
    )

    if tier == "L3":
        return f'<div class="{cls}">{zh_node}</div>'

    if logo_src:
        return (
            f'<div class="{cls}">'
            f'<img class="school-logo-img" src="{esc_attr(logo_src)}" alt="{esc_attr(info["zh"])}"/>'
            f"{zh_node if not combined else ''}</div>"
        )
    emblem = render_brand_emblem_svg("var(--brand-primary)" if on_light else "#FFFFFF", 15.5 if compact else 18.0)
    return f'<div class="{cls}">{emblem}{zh_node}</div>'


# ══════════════════════════════════════════════════════════════════════
# 四、封面 / 目录 / 导航 / 正文壳 / 封底 渲染函数
# ══════════════════════════════════════════════════════════════════════

def _auto_cover_title_px(title: str, scheme: str) -> int:
    return int(round(SS.compute_cover_title_pt(title, scheme) * 4.0 / 3.0))


def _auto_back_title_px(title: str, layout: str) -> int:
    return int(round(SS.compute_back_title_pt(title, layout) * 4.0 / 3.0))


def _auto_slide_title_pt(title: str, title_style: int) -> float:
    """与 PPTX 严格共享单一事实源计算正文单行主标题字号。"""
    return SS.compute_slide_title_pt(title, title_style)


def render_cover_slide(deck, media_resolver=None):
    return WX.render_html("cover", deck)


def _format_sections_for_shell(deck: Dict[str, Any]) -> List[Dict[str, Any]]:
    secs = deck.get("sections") or []
    out: List[Dict[str, Any]] = []
    for idx, s in enumerate(secs, start=1):
        n_int = int(s.get("n", idx))
        pgs = s.get("pages") or []
        if s.get("pg"):
            pg_str = str(s["pg"])
        elif pgs:
            pg_str = f"P{pgs[0]:02d}" if len(pgs) == 1 else f"P{pgs[0]:02d}–P{pgs[-1]:02d}"
        else:
            pg_str = ""
        out.append({
            "n_int": n_int,
            "n": f"{n_int:02d}",
            "t": str(s.get("title") or s.get("t") or f"第{n_int}部分"),
            "pg": pg_str,
            "pages": pgs,
            "subs": s.get("subs") or [],
        })
    return out


def render_toc_slide(deck, media_resolver=None):
    return WX.render_html("toc", deck)


def render_navbar_html(
    deck: Dict[str, Any],
    slide: Dict[str, Any],
    nav_style: Optional[int] = None,
    media_resolver: Optional[MediaResolver] = None,
) -> str:
    """渲染四档顶部导航条（含 6 章紧凑模式与校标档位联动，严格不放页码）。"""
    style = deck.get("style") or {}
    ns = int(nav_style if nav_style is not None else style.get("nav_style", 1))
    if ns not in (1, 2, 3, 4):
        ns = 1

    sections = _format_sections_for_shell(deck)
    if not sections:
        sections = [{"n_int": 1, "n": "01", "t": "核心内容", "pages": [slide.get("page", 1)], "subs": []}]

    cur_sec = slide.get("sec")
    cur_page = int(slide.get("page", 1))
    si = 0
    for idx, s in enumerate(sections):
        if cur_sec is not None and (s["n_int"] == cur_sec or s["n"] == str(cur_sec)):
            si = idx
            break
        if cur_page in s["pages"]:
            si = idx
            break

    dense = " dense" if len(sections) >= 6 else ""

    if ns == 1:
        parts = []
        for idx, s in enumerate(sections):
            cls = "active" if idx == si else ("done" if idx < si else "")
            pgs = s["pages"] or [cur_page]
            dots = "".join(
                f'<span class="nb-dot{" filled" if p <= cur_page else (" up" if idx == si else "")}"></span>'
                for p in pgs
            )
            parts.append(
                f'<div class="nb-sec {cls}"><div class="nb-title">'
                f'<span class="nb-num">{s["n"]}</span><span>{esc_attr(s["t"])}</span></div>'
                f'<div class="nb-dots">{dots}</div></div>'
            )
            if idx < len(sections) - 1:
                parts.append('<span class="sep-line-dark"></span>')
        return (
            f'<div class="nav-s1{dense}"><div class="nb-list">{"".join(parts)}</div>'
            f'<img class="wx-icon" src="{WX.image_uri("white.png")}" alt="长江委"></div>'
        )

    if ns == 2:
        items = "".join(
            f'<div class="s2-item {"active" if idx == si else ("done" if idx < si else "")}">'
            f'<span class="s2-num">{s["n"]}</span><span>{esc_attr(s["t"])}</span></div>'
            for idx, s in enumerate(sections)
        )
        return (
            f'<div class="nav-s2{dense}"><div class="s2-list">{items}</div>'
            f'{_nav_brand_right_html(deck, on_light=True, compact=False, media_resolver=media_resolver)}</div>'
        )

    if ns == 3:
        items = "".join(
            f'<div class="s3-item {"active" if idx == si else ("done" if idx < si else "")}">'
            f'<span class="s3-num">{s["n"]}</span><span>{esc_attr(s["t"])}</span></div>'
            for idx, s in enumerate(sections)
        )
        return (
            f'<div class="nav-s3{dense}"><div class="s3-list">{items}</div>'
            f'<div style="display:flex;align-items:center;">{_nav_brand_right_html(deck, on_light=True, compact=False, media_resolver=media_resolver)}</div></div>'
        )

    # ns == 4 双层阶梯导航
    l1 = "".join(
        f'<div class="s4-l1 {"active" if idx == si else ("done" if idx < si else "")}">'
        f'<span>{s["n"]} {esc_attr(s["t"])}</span></div>'
        for idx, s in enumerate(sections)
    )
    cur_sec_obj = sections[si]
    sec_no = str(cur_sec_obj["n_int"])
    subs = cur_sec_obj["subs"] or [{"page": cur_page, "t": slide.get("sub") or slide.get("title", "")[:6]}]
    sub_parts = []
    for idx, sb in enumerate(subs):
        sp = int(sb.get("page", 0))
        cls = "active" if sp == cur_page else ("done" if sp < cur_page else "")
        sub_parts.append(f'<span class="s4-l2 {cls}">{sec_no}.{idx + 1} {esc_attr(sb.get("t", ""))}</span>')
        if idx < len(subs) - 1:
            sub_parts.append('<span class="s4-sep-line"></span>')
    return (
        f'<div class="nav-s4{dense}">'
        f'<div class="s4-top"><div class="s4-l1-list">{l1}</div>'
        f'<div style="display:flex;align-items:center;">{_nav_brand_right_html(deck, on_light=False, compact=True, media_resolver=media_resolver)}</div></div>'
        f'<div class="s4-sub">{"".join(sub_parts)}</div></div>'
    )


def render_content_shell(
    deck: Dict[str, Any],
    slide: Dict[str, Any],
    body_html: str,
    nav_style: Optional[int] = None,
    media_resolver: Optional[MediaResolver] = None,
) -> str:
    """渲染正文母版外壳（顶导航 + 单行主标题 + 876pt 绝对布局内容区 + 纯中性灰页脚）。"""
    style = deck.get("style") or {}
    meta = deck.get("meta") or {}
    lang = style.get("language", "zh")

    title_style = int(style.get("title_style", 1))
    if title_style not in (1, 3):
        title_style = 1
    foot_style = int(style.get("foot_style", 0))
    if foot_style not in (0, 1):
        foot_style = 0

    title_raw = str(slide.get("title", ""))
    title_html = safe_inline_html(title_raw)
    t_pt = _auto_slide_title_pt(title_raw, title_style)
    t_style_attr = f' style="font-size:{t_pt:g}pt;"' if abs(t_pt - 25.5) > 0.05 else ""

    page_no = int(slide.get("page", 1))
    total = max(1, len(deck.get("slides") or []))
    foot_left = esc_attr(meta.get("footer_left") or "")
    presenter = esc_attr(meta.get("presenter", ""))
    if presenter:
        pres_label = f"Presenter: {presenter}" if lang == "en" else f"汇报人：{presenter}"
        meta_line = f'{foot_left}<span class="bar">｜</span>{pres_label}' if foot_left else pres_label
    else:
        meta_line = foot_left

    nav_html = render_navbar_html(deck, slide, nav_style=nav_style, media_resolver=media_resolver)

    return (
        f'<div class="slide t{title_style} f{foot_style}" data-slide-kind="content" data-page="{page_no}">'
        f"{nav_html}"
        f'<div class="body">'
        f'<div class="hd"><div class="title"{t_style_attr}>{title_html}</div>'
        f'<div class="hrule"><span class="hrule-accent"></span></div></div>'
        f'<div class="ct le-mode">{body_html}</div>'
        f"</div>"
        f'<div class="ft">'
        f'<span class="meta">{meta_line}</span>'
        f'<span class="pg"><span class="cur">{page_no:02d}</span><em>/</em><span class="tot">{total:02d}</span></span>'
        f"</div></div>"
    )


def render_backcover_slide(deck, media_resolver=None):
    return WX.render_html("backcover", deck)

// -*- coding: utf-8 -*-
// v2 Tier-2 原生混合 PPTX 编译器 · 无头 Edge 单次渲染树探针（dom_probe.js）
//
// 职责：
//   在 1280×720（960pt × 540pt）真实浏览器排版后，单次遍历每页 `.fc-canvas` 并输出
//   SlideRenderTree JSON（rasterZones / tables / svgs / boxes / images / texts），
//   严格遵循：
//     1. PX_TO_PT = 0.75；
//     2. 首字族精确判别衬线/无衬线（严禁对完整 fontFamily 做 "serif" 子串匹配）；
//     3. SVG 真实物理字号按 Math.min(rect.width / vbW, rect.height / vbH) * 0.75 换算，
//        并通过 getScreenCTM() 100% 展开嵌套 <g transform="..."> 变换矩阵；
//     4. 严格区域互斥：rasterZones / tables 后代绝不重复落入 boxes / texts。

(function () {
  'use strict';

  const PX_TO_PT = 0.75;

  function round2(v) {
    return Math.round((Number(v) || 0) * 100) / 100;
  }

  function toHex2(n) {
    const c = Math.max(0, Math.min(255, Math.round(Number(n) || 0)));
    return c.toString(16).padStart(2, '0').toUpperCase();
  }

  function parseCssColor(str) {
    if (!str) return { hex: null, alpha: 0 };
    const s = String(str).trim().toLowerCase();
    if (!s || s === 'none' || s === 'transparent') {
      return { hex: null, alpha: 0 };
    }
    if (s.startsWith('#')) {
      let h = s.slice(1);
      if (h.length === 3) {
        h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
      }
      if (h.length === 6) {
        return { hex: '#' + h.toUpperCase(), alpha: 1 };
      }
      if (h.length === 8) {
        const a = parseInt(h.slice(6, 8), 16) / 255;
        return { hex: '#' + h.slice(0, 6).toUpperCase(), alpha: round2(a) };
      }
    }
    // rgb(r, g, b) / rgba(r, g, b, a) / rgb(r g b / a)
    const m = s.match(/rgba?\(\s*([0-9.]+)[\s,]+([0-9.]+)[\s,]+([0-9.]+)(?:[\s,/]+([0-9.]+%?))?\s*\)/);
    if (m) {
      let a = 1;
      if (m[4] !== undefined) {
        a = m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]);
      }
      if (isNaN(a) || a <= 0.004) return { hex: null, alpha: 0 };
      const hex = '#' + toHex2(m[1]) + toHex2(m[2]) + toHex2(m[3]);
      return { hex, alpha: Math.max(0, Math.min(1, round2(a))) };
    }
    return { hex: null, alpha: 0 };
  }

  function getFirstFontFamily(fontFamilyStr) {
    return (fontFamilyStr || '')
      .split(',')[0]
      .replace(/['"]/g, '')
      .trim()
      .toLowerCase();
  }

  function detectIsSerif(firstFamily) {
    if (!firstFamily) return false;
    // 严格防止 "sans-serif" / "noto sans sc" 误判为衬线体
    if (firstFamily.includes('sans')) return false;
    return (
      firstFamily.includes('serif') ||
      firstFamily.includes('song') ||
      firstFamily.includes('simsun') ||
      firstFamily.includes('stsong') ||
      firstFamily.includes('georgia') ||
      firstFamily.includes('times') ||
      firstFamily.includes('fangsong')
    );
  }

  function parseFontWeight(fw) {
    if (!fw) return 400;
    const s = String(fw).trim().toLowerCase();
    if (s === 'bold' || s === 'bolder') return 700;
    if (s === 'normal' || s === 'lighter') return 400;
    const n = parseInt(s, 10);
    return isNaN(n) ? 400 : n;
  }

  function isElementHidden(el, cs) {
    if (!el || !cs) return true;
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    if (parseFloat(cs.opacity) <= 0.005) return true;
    return false;
  }

  function relRectPt(rect, slideRect) {
    return {
      xPt: round2((rect.left - slideRect.left) * PX_TO_PT),
      yPt: round2((rect.top - slideRect.top) * PX_TO_PT),
      wPt: round2(rect.width * PX_TO_PT),
      hPt: round2(rect.height * PX_TO_PT),
    };
  }

  function hasAncestorInSet(el, set) {
    let cur = el;
    while (cur) {
      if (set.has(cur)) return true;
      cur = cur.parentElement;
    }
    return false;
  }

  function parseBorderSide(cs, side) {
    const cap = side.charAt(0).toUpperCase() + side.slice(1);
    const style = (cs['border' + cap + 'Style'] || 'none').toLowerCase();
    const widthPx = parseFloat(cs['border' + cap + 'Width']) || 0;
    if (style === 'none' || style === 'hidden' || widthPx <= 0.05) {
      return { widthPt: 0, color: null, alpha: 0, style: 'none' };
    }
    const col = parseCssColor(cs['border' + cap + 'Color']);
    if (!col.hex || col.alpha <= 0.01) {
      return { widthPt: 0, color: null, alpha: 0, style: 'none' };
    }
    return {
      widthPt: round2(widthPx * PX_TO_PT),
      color: col.hex,
      alpha: col.alpha,
      style,
    };
  }

  function parseRadiusPt(cs, wPt, hPt) {
    const raw = (cs.borderTopLeftRadius || '0px').split(/\s+/)[0];
    let rPt = 0;
    if (raw.endsWith('%')) {
      const pct = parseFloat(raw) || 0;
      rPt = (pct / 100) * Math.min(wPt, hPt);
    } else {
      rPt = (parseFloat(raw) || 0) * PX_TO_PT;
    }
    const maxR = Math.min(wPt, hPt) / 2;
    return round2(Math.max(0, Math.min(maxR, rPt)));
  }

  function parseSvgViewBox(svg, fallbackW, fallbackH) {
    const vbAttr = svg.getAttribute('viewBox');
    if (vbAttr) {
      const parts = vbAttr.trim().split(/[\s,]+/).map(Number);
      if (parts.length === 4 && parts.every((v) => !isNaN(v)) && parts[2] > 0 && parts[3] > 0) {
        return parts;
      }
    }
    return [0, 0, Math.max(1, fallbackW), Math.max(1, fallbackH)];
  }

  function getRelativeCtm(svg, el) {
    try {
      const rootCtm = svg.getScreenCTM();
      const elCtm = el.getScreenCTM();
      if (rootCtm && elCtm) {
        const m = rootCtm.inverse().multiply(elCtm);
        return [
          round2(m.a * 1000) / 1000,
          round2(m.b * 1000) / 1000,
          round2(m.c * 1000) / 1000,
          round2(m.d * 1000) / 1000,
          round2(m.e * 1000) / 1000,
          round2(m.f * 1000) / 1000,
        ];
      }
    } catch (e) {
      // ignore singular matrix
    }
    return [1, 0, 0, 1, 0, 0];
  }

  function svgHasUnsupportedFeatures(svg) {
    return Boolean(
      svg.querySelector(
        'clipPath, mask, filter, foreignObject, linearGradient, radialGradient, pattern'
      )
    );
  }

  function extractSvgEntry(svg, slideRect) {
    const rect = svg.getBoundingClientRect();
    if (rect.width <= 0.2 || rect.height <= 0.2) return null;
    const box = relRectPt(rect, slideRect);
    const viewBox = parseSvgViewBox(svg, box.wPt, box.hPt);
    const vbW = viewBox[2];
    const vbH = viewBox[3];
    const svgScaleToPt = Math.min(rect.width / vbW, rect.height / vbH) * PX_TO_PT;

    const primitives = [];
    const ALLOWED_TAGS = new Set([
      'rect',
      'circle',
      'ellipse',
      'line',
      'polyline',
      'polygon',
      'path',
      'text',
    ]);

    const allEls = svg.querySelectorAll('rect, circle, ellipse, line, polyline, polygon, path, text');
    for (const el of allEls) {
      const tag = (el.tagName || '').toLowerCase();
      if (!ALLOWED_TAGS.has(tag)) continue;
      if (el.closest('defs, clipPath, mask, marker, symbol')) continue;

      const cs = getComputedStyle(el);
      if (isElementHidden(el, cs)) continue;

      const ctm = getRelativeCtm(svg, el);
      const fillParsed = parseCssColor(cs.fill);
      const strokeParsed = parseCssColor(cs.stroke);
      const fillOp = parseFloat(cs.fillOpacity);
      const strokeOp = parseFloat(cs.strokeOpacity);
      const elOp = parseFloat(cs.opacity);
      const baseOp = isNaN(elOp) ? 1 : elOp;
      const effFillAlpha = fillParsed.hex ? round2(fillParsed.alpha * (isNaN(fillOp) ? 1 : fillOp) * baseOp) : 0;
      const effStrokeAlpha = strokeParsed.hex ? round2(strokeParsed.alpha * (isNaN(strokeOp) ? 1 : strokeOp) * baseOp) : 0;
      const sw = parseFloat(cs.strokeWidth) || 0;
      const dashRaw = (cs.strokeDasharray || '').trim();
      const dash = dashRaw && dashRaw !== 'none' ? dashRaw : null;

      if (tag === 'rect') {
        const w = parseFloat(el.getAttribute('width')) || 0;
        const h = parseFloat(el.getAttribute('height')) || 0;
        if (w <= 0 || h <= 0) continue;
        primitives.push({
          tag: 'rect',
          x: parseFloat(el.getAttribute('x')) || 0,
          y: parseFloat(el.getAttribute('y')) || 0,
          width: w,
          height: h,
          rx: parseFloat(el.getAttribute('rx')) || parseFloat(el.getAttribute('ry')) || 0,
          fill: effFillAlpha > 0.005 ? fillParsed.hex : null,
          fillAlpha: effFillAlpha,
          stroke: effStrokeAlpha > 0.005 && sw > 0 ? strokeParsed.hex : null,
          strokeAlpha: effStrokeAlpha,
          strokeWidth: sw,
          dash,
          opacity: round2(baseOp),
          ctm,
        });
      } else if (tag === 'circle') {
        const r = parseFloat(el.getAttribute('r')) || 0;
        if (r <= 0) continue;
        primitives.push({
          tag: 'circle',
          cx: parseFloat(el.getAttribute('cx')) || 0,
          cy: parseFloat(el.getAttribute('cy')) || 0,
          r,
          fill: effFillAlpha > 0.005 ? fillParsed.hex : null,
          fillAlpha: effFillAlpha,
          stroke: effStrokeAlpha > 0.005 && sw > 0 ? strokeParsed.hex : null,
          strokeAlpha: effStrokeAlpha,
          strokeWidth: sw,
          dash,
          opacity: round2(baseOp),
          ctm,
        });
      } else if (tag === 'ellipse') {
        const rx = parseFloat(el.getAttribute('rx')) || 0;
        const ry = parseFloat(el.getAttribute('ry')) || 0;
        if (rx <= 0 || ry <= 0) continue;
        primitives.push({
          tag: 'ellipse',
          cx: parseFloat(el.getAttribute('cx')) || 0,
          cy: parseFloat(el.getAttribute('cy')) || 0,
          rx,
          ry,
          fill: effFillAlpha > 0.005 ? fillParsed.hex : null,
          fillAlpha: effFillAlpha,
          stroke: effStrokeAlpha > 0.005 && sw > 0 ? strokeParsed.hex : null,
          strokeAlpha: effStrokeAlpha,
          strokeWidth: sw,
          dash,
          opacity: round2(baseOp),
          ctm,
        });
      } else if (tag === 'line') {
        if (!strokeParsed.hex || effStrokeAlpha <= 0.005 || sw <= 0) continue;
        primitives.push({
          tag: 'line',
          x1: parseFloat(el.getAttribute('x1')) || 0,
          y1: parseFloat(el.getAttribute('y1')) || 0,
          x2: parseFloat(el.getAttribute('x2')) || 0,
          y2: parseFloat(el.getAttribute('y2')) || 0,
          stroke: strokeParsed.hex,
          strokeAlpha: effStrokeAlpha,
          strokeWidth: sw,
          dash,
          opacity: round2(baseOp),
          ctm,
        });
      } else if (tag === 'polyline' || tag === 'polygon') {
        const pts = (el.getAttribute('points') || '').trim();
        if (!pts) continue;
        primitives.push({
          tag,
          points: pts,
          fill: effFillAlpha > 0.005 ? fillParsed.hex : null,
          fillAlpha: effFillAlpha,
          stroke: effStrokeAlpha > 0.005 && sw > 0 ? strokeParsed.hex : null,
          strokeAlpha: effStrokeAlpha,
          strokeWidth: sw,
          dash,
          opacity: round2(baseOp),
          ctm,
        });
      } else if (tag === 'path') {
        const d = (el.getAttribute('d') || '').trim();
        if (!d) continue;
        primitives.push({
          tag: 'path',
          d,
          fill: effFillAlpha > 0.005 ? fillParsed.hex : null,
          fillAlpha: effFillAlpha,
          stroke: effStrokeAlpha > 0.005 && sw > 0 ? strokeParsed.hex : null,
          strokeAlpha: effStrokeAlpha,
          strokeWidth: sw,
          dash,
          linecap: cs.strokeLinecap || 'round',
          linejoin: cs.strokeLinejoin || 'round',
          opacity: round2(baseOp),
          ctm,
        });
      } else if (tag === 'text') {
        const tspans = Array.from(el.querySelectorAll('tspan'));
        const baseX = parseFloat(el.getAttribute('x')) || 0;
        const baseY = parseFloat(el.getAttribute('y')) || 0;
        const emitTextPrim = (node, txt, nx, ny) => {
          const clean = String(txt || '').replace(/\s+/g, ' ').trim();
          if (!clean) return;
          const ncs = getComputedStyle(node);
          const nf = parseCssColor(ncs.fill);
          const firstFam = getFirstFontFamily(ncs.fontFamily);
          const fsUser = parseFloat(ncs.fontSize) || 12;
          const realPt = round2(fsUser * svgScaleToPt);
          primitives.push({
            tag: 'text',
            x: nx,
            y: ny,
            text: clean,
            fontSize: fsUser,
            realFontSizePt: realPt,
            fontWeight: parseFontWeight(ncs.fontWeight),
            firstFontFamily: firstFam,
            isSerif: detectIsSerif(firstFam),
            fill: nf.hex || '#111315',
            fillAlpha: round2(nf.alpha * baseOp),
            textAnchor: ncs.textAnchor || node.getAttribute('text-anchor') || el.getAttribute('text-anchor') || 'start',
            dominantBaseline: ncs.dominantBaseline || node.getAttribute('dominant-baseline') || el.getAttribute('dominant-baseline') || 'auto',
            opacity: round2(baseOp),
            ctm,
          });
        };

        if (tspans.length > 0) {
          let curY = baseY;
          for (const ts of tspans) {
            const txAttr = ts.getAttribute('x');
            const tyAttr = ts.getAttribute('y');
            const dyAttr = ts.getAttribute('dy');
            const tx = txAttr !== null ? parseFloat(txAttr) : baseX;
            if (tyAttr !== null) {
              curY = parseFloat(tyAttr);
            } else if (dyAttr !== null) {
              const fsTmp = parseFloat(getComputedStyle(ts).fontSize) || 12;
              if (dyAttr.endsWith('em')) {
                curY += parseFloat(dyAttr) * fsTmp;
              } else {
                curY += parseFloat(dyAttr) || 0;
              }
            }
            emitTextPrim(ts, ts.textContent, tx, curY);
          }
        } else {
          emitTextPrim(el, el.textContent, baseX, baseY);
        }
      }
    }

    return {
      xPt: box.xPt,
      yPt: box.yPt,
      wPt: box.wPt,
      hPt: box.hPt,
      viewBox,
      preserveAspectRatio: svg.getAttribute('preserveAspectRatio') || 'xMidYMid meet',
      primitives,
    };
  }

  function extractInlineParagraphsFromElement(rootEl, skipSet) {
    const paragraphs = [[]];

    function walk(node) {
      if (node.nodeType === Node.TEXT_NODE) {
        const parentEl = node.parentElement;
        if (!parentEl) return;
        const cs = getComputedStyle(parentEl);
        if (isElementHidden(parentEl, cs)) return;

        const ws = (cs.whiteSpace || 'normal').toLowerCase();
        const preserveWs = ws === 'pre' || ws === 'pre-wrap' || ws === 'break-spaces';
        let raw = node.nodeValue || '';
        if (!preserveWs) {
          raw = raw.replace(/\r?\n/g, ' ').replace(/[ \t]+/g, ' ');
          if (!raw.trim()) return;
        } else if (!raw) {
          return;
        }

        const firstFam = getFirstFontFamily(cs.fontFamily);
        const isSerif = detectIsSerif(firstFam);
        const fontSizePt = round2((parseFloat(cs.fontSize) || 16) * PX_TO_PT);
        const weight = parseFontWeight(cs.fontWeight);
        const bold = weight >= 600;
        const italic = (cs.fontStyle || '').toLowerCase() === 'italic';
        const underline = (cs.textDecorationLine || cs.textDecoration || '').includes('underline');
        const col = parseCssColor(cs.color);

        let baseline = 0;
        if (parentEl.closest('sub') || cs.verticalAlign === 'sub') baseline = -25000;
        else if (parentEl.closest('sup') || cs.verticalAlign === 'super') baseline = 30000;

        const lines = preserveWs ? raw.split('\n') : [raw];
        for (let i = 0; i < lines.length; i++) {
          if (i > 0) paragraphs.push([]);
          const seg = lines[i];
          if (!seg) continue;
          paragraphs[paragraphs.length - 1].push({
            text: seg,
            fontSizePt,
            fontWeight: weight,
            bold,
            italic,
            underline,
            baseline,
            color: col.hex || '#111315',
            alpha: col.alpha || 1,
            firstFamily: firstFam,
            isSerif,
          });
        }
        return;
      }

      if (node.nodeType !== Node.ELEMENT_NODE) return;
      const el = node;
      if (skipSet && skipSet.has(el)) return;
      const tag = (el.tagName || '').toLowerCase();
      if (tag === 'svg' || tag === 'img' || tag === 'table' || tag === 'script' || tag === 'style') {
        return;
      }
      if (tag === 'br') {
        paragraphs.push([]);
        return;
      }
      const cs = getComputedStyle(el);
      if (isElementHidden(el, cs)) return;
      const cellBlock = (rootEl.tagName === 'TD' || rootEl.tagName === 'TH') && cs.display === 'block';
      if (cellBlock && paragraphs.at(-1).length) paragraphs.push([]);
      const mLeft = parseFloat(cs.marginLeft) || 0;
      const mRight = parseFloat(cs.marginRight) || 0;
      const curPBefore = paragraphs[paragraphs.length - 1];
      if (mLeft >= 3 && curPBefore.length > 0 && !/\s$/.test(curPBefore[curPBefore.length - 1].text)) {
        curPBefore[curPBefore.length - 1].text += ' ';
      }
      const runsBefore = curPBefore.length;
      const pCountBefore = paragraphs.length;
      for (const ch of el.childNodes) {
        walk(ch);
      }
      const curPAfter = paragraphs[paragraphs.length - 1];
      const addedRuns = paragraphs.length > pCountBefore || curPAfter.length > runsBefore;
      if (mRight >= 3 && addedRuns && curPAfter.length > 0 && !/\s$/.test(curPAfter[curPAfter.length - 1].text)) {
        curPAfter[curPAfter.length - 1].text += ' ';
      }
      if (cellBlock && curPAfter.length) paragraphs.push([]);
    }

    for (const ch of rootEl.childNodes) {
      walk(ch);
    }

    // 清理首尾多余空白（非 pre 文本）
    const rootWs = (getComputedStyle(rootEl).whiteSpace || 'normal').toLowerCase();
    const isPre = rootWs === 'pre' || rootWs === 'pre-wrap' || rootWs === 'break-spaces';
    if (!isPre) {
      for (const runs of paragraphs) {
        if (runs.length > 0) {
          runs[0].text = runs[0].text.replace(/^\s+/, '');
          runs[runs.length - 1].text = runs[runs.length - 1].text.replace(/\s+$/, '');
        }
      }
    }
    const cleaned = paragraphs
      .map((runs) => runs.filter((r) => r.text.length > 0))
      .filter((runs) => runs.length > 0);
    return cleaned;
  }

  function extractTable(tableEl, slideRect) {
    const tRect = tableEl.getBoundingClientRect();
    if (tRect.width <= 1 || tRect.height <= 1) return null;
    const tBox = relRectPt(tRect, slideRect);
    const tCs = getComputedStyle(tableEl);
    const tableBorders = {
      top: parseBorderSide(tCs, 'top'),
      bottom: parseBorderSide(tCs, 'bottom'),
      left: parseBorderSide(tCs, 'left'),
      right: parseBorderSide(tCs, 'right'),
    };
    const tableBg = parseCssColor(tCs.backgroundColor);

    const trList = Array.from(tableEl.rows || []);
    const nRows = trList.length;
    if (nRows === 0) return null;
    // 表题单独写入文本框，原生表格只占实际行区，兼容上下表题。
    if (tableEl.caption && tableEl.caption.getBoundingClientRect().height > 0) {
      const top = trList[0].getBoundingClientRect().top;
      const bottom = trList[nRows - 1].getBoundingClientRect().bottom;
      tBox.yPt = round2((top - slideRect.top) * PX_TO_PT);
      tBox.hPt = round2((bottom - top) * PX_TO_PT);
    }

    // 构造 2D 占位网格
    const occ = Array.from({ length: nRows }, () => []);
    const cellRecords = [];
    let nCols = 0;

    for (let r = 0; r < nRows; r++) {
      const tr = trList[r];
      const trCs = getComputedStyle(tr);
      const trBg = parseCssColor(trCs.backgroundColor);
      const secEl = tr.parentElement;
      const secBg = secEl ? parseCssColor(getComputedStyle(secEl).backgroundColor) : { hex: null, alpha: 0 };

      let cCursor = 0;
      for (const cell of Array.from(tr.cells || [])) {
        while (occ[r][cCursor]) cCursor++;
        const rowspan = Math.max(1, parseInt(cell.getAttribute('rowspan') || '1', 10));
        const colspan = Math.max(1, parseInt(cell.getAttribute('colspan') || '1', 10));
        for (let dr = 0; dr < rowspan && r + dr < nRows; dr++) {
          for (let dc = 0; dc < colspan; dc++) {
            occ[r + dr][cCursor + dc] = true;
          }
        }
        nCols = Math.max(nCols, cCursor + colspan);

        const cRect = cell.getBoundingClientRect();
        const cCs = getComputedStyle(cell);
        let bg = parseCssColor(cCs.backgroundColor);
        if (!bg.hex || bg.alpha <= 0.01) bg = trBg;
        if (!bg.hex || bg.alpha <= 0.01) bg = secBg;
        if (!bg.hex || bg.alpha <= 0.01) bg = tableBg;

        const borders = {
          top: parseBorderSide(cCs, 'top'),
          bottom: parseBorderSide(cCs, 'bottom'),
          left: parseBorderSide(cCs, 'left'),
          right: parseBorderSide(cCs, 'right'),
        };

        const paragraphs = extractInlineParagraphsFromElement(cell, null);
        const flatRuns = paragraphs.flat();
        const plainText = paragraphs.map((p) => p.map((x) => x.text).join('')).join('\n');

        const alignRaw = (cCs.textAlign || 'left').toLowerCase();
        const align = alignRaw === 'center' ? 'center' : alignRaw === 'right' || alignRaw === 'end' ? 'right' : 'left';
        const vRaw = (cCs.verticalAlign || 'middle').toLowerCase();
        const valign = vRaw === 'top' ? 'top' : vRaw === 'bottom' ? 'bottom' : 'middle';

        cellRecords.push({
          row: r,
          col: cCursor,
          rowspan,
          colspan,
          isHeader: cell.tagName.toLowerCase() === 'th',
          fontSizePt: round2((parseFloat(cCs.fontSize) || 16) * PX_TO_PT),
          wPt: round2(cRect.width * PX_TO_PT),
          hPt: round2(cRect.height * PX_TO_PT),
          bgColor: bg.hex,
          bgAlpha: bg.alpha,
          borders,
          align,
          valign,
          paddingPt: {
            left: round2((parseFloat(cCs.paddingLeft) || 0) * PX_TO_PT),
            top: round2((parseFloat(cCs.paddingTop) || 0) * PX_TO_PT),
            right: round2((parseFloat(cCs.paddingRight) || 0) * PX_TO_PT),
            bottom: round2((parseFloat(cCs.paddingBottom) || 0) * PX_TO_PT),
          },
          text: plainText,
          paragraphs,
          runs: flatRuns,
        });
        cCursor += colspan;
      }
    }

    if (nCols === 0) return null;

    // 合并外框 table border 到边界单元格（防止 border-collapse 丢失顶部/底部粗线）
    for (const rec of cellRecords) {
      if (rec.row === 0 && tableBorders.top.widthPt > rec.borders.top.widthPt) {
        rec.borders.top = tableBorders.top;
      }
      if (rec.row + rec.rowspan >= nRows && tableBorders.bottom.widthPt > rec.borders.bottom.widthPt) {
        rec.borders.bottom = tableBorders.bottom;
      }
      if (rec.col === 0 && tableBorders.left.widthPt > rec.borders.left.widthPt) {
        rec.borders.left = tableBorders.left;
      }
      if (rec.col + rec.colspan >= nCols && tableBorders.right.widthPt > rec.borders.right.widthPt) {
        rec.borders.right = tableBorders.right;
      }
    }

    // 精确计算每列宽度与每行高度
    const colWidthsPt = new Array(nCols).fill(0);
    for (const rec of cellRecords) {
      if (rec.colspan === 1 && rec.wPt > colWidthsPt[rec.col]) {
        colWidthsPt[rec.col] = rec.wPt;
      }
    }
    const knownW = colWidthsPt.reduce((a, b) => a + b, 0);
    const missingCols = colWidthsPt.filter((w) => w <= 0).length;
    if (missingCols > 0) {
      const rem = Math.max(10, (tBox.wPt - knownW) / missingCols);
      for (let c = 0; c < nCols; c++) {
        if (colWidthsPt[c] <= 0) colWidthsPt[c] = round2(rem);
      }
    }
    const sumW = colWidthsPt.reduce((a, b) => a + b, 0) || 1;
    const normColWidths = colWidthsPt.map((w) => round2((w / sumW) * tBox.wPt));

    const rowHeightsPt = new Array(nRows).fill(0);
    for (let r = 0; r < nRows; r++) {
      const trRect = trList[r].getBoundingClientRect();
      rowHeightsPt[r] = round2(Math.max(12, trRect.height * PX_TO_PT));
    }
    const sumH = rowHeightsPt.reduce((a, b) => a + b, 0) || 1;
    const normRowHeights = rowHeightsPt.map((h) => round2((h / sumH) * tBox.hPt));

    // 按行组织输出
    const rows = Array.from({ length: nRows }, () => []);
    for (const rec of cellRecords) {
      rows[rec.row].push(rec);
    }

    return {
      xPt: tBox.xPt,
      yPt: tBox.yPt,
      wPt: tBox.wPt,
      hPt: tBox.hPt,
      nRows,
      nCols,
      colWidthsPt: normColWidths,
      rowHeightsPt: normRowHeights,
      rows,
    };
  }

  function isFlexOrGrid(el) {
    if (!el || el.nodeType !== Node.ELEMENT_NODE) return false;
    const d = (getComputedStyle(el).display || '').toLowerCase();
    return d === 'flex' || d === 'inline-flex' || d === 'grid' || d === 'inline-grid';
  }

  function hasOwnBoxDecoration(cs) {
    const bg = parseCssColor(cs.backgroundColor);
    if (bg.hex && bg.alpha > 0.01) return true;
    for (const side of ['top', 'right', 'bottom', 'left']) {
      if (parseBorderSide(cs, side).widthPt > 0.05) return true;
    }
    return false;
  }

  function findTextContainer(textNode, canvasEl) {
    let cur = textNode.parentElement;
    if (!cur) return null;
    while (cur && cur !== canvasEl) {
      const cs = getComputedStyle(cur);
      const disp = (cs.display || 'inline').toLowerCase();
      // 若自身是 flex/grid 子项，则独立成盒
      if (cur.parentElement && cur.parentElement !== canvasEl && isFlexOrGrid(cur.parentElement)) {
        return cur;
      }
      if (disp !== 'inline' && disp !== 'contents') {
        // inline-block：若是带背景/边框的独立小标（如胶囊/方印）则独立成盒；
        // 若是普通行内文本修饰且父级是块级文本，则归入父级同行
        if (disp === 'inline-block' && !hasOwnBoxDecoration(cs) && cur.parentElement && cur.parentElement !== canvasEl) {
          cur = cur.parentElement;
          continue;
        }
        return cur;
      }
      cur = cur.parentElement;
    }
    return cur || canvasEl;
  }

  // 外部 SVG 的渐变在 MuPDF 中可能变黑。复用已加载的浏览器图像，保留透明度和原比例。
  function svgPng(img, longEdge) {
    const w = img.naturalWidth, h = img.naturalHeight;
    if (!w || !h) throw new Error('无法加载 SVG 图片');
    const scale = Math.min(2400, Math.max(480, longEdge)) / Math.max(w, h);
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(w * scale));
    canvas.height = Math.max(1, Math.round(h * scale));
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/png');
  }

  function probeSingleSlide(wrapperEl) {
    const pageNo = parseInt(wrapperEl.getAttribute('data-page') || '0', 10);
    const slideEl = wrapperEl.querySelector('.slide') || wrapperEl;
    const canvasEl = wrapperEl.querySelector('.fc-canvas');
    const slideRect = slideEl.getBoundingClientRect();

    const tree = {
      page: pageNo,
      slideWidthPt: round2(slideRect.width * PX_TO_PT),
      slideHeightPt: round2(slideRect.height * PX_TO_PT),
      rasterZones: [],
      tables: [],
      svgs: [],
      boxes: [],
      images: [],
      texts: [],
    };
    if (!canvasEl) throw new Error('第 ' + pageNo + ' 页缺少正文画布');

    const rasterSet = new Set();
    const tableSet = new Set();

    // ── 1. rasterZones（指定光栅区及无法原生转换的 SVG/CSS 特效）──
    const rasterCandidates = [];
    for (const el of canvasEl.querySelectorAll('[data-pptx-mode="raster-4k"]')) {
      rasterCandidates.push(el);
    }
    for (const svg of canvasEl.querySelectorAll('svg')) {
      if (svgHasUnsupportedFeatures(svg)) {
        rasterCandidates.push(svg);
      }
    }
    for (const el of canvasEl.querySelectorAll('*')) {
      if (el instanceof SVGElement) continue;
      const cs = getComputedStyle(el);
      if (isElementHidden(el, cs)) continue;
      const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
      const cp = cs.clipPath || 'none';
      const bgImg = cs.backgroundImage || 'none';
      if ((bf && bf !== 'none') || (cp && cp !== 'none') || bgImg.includes('gradient(')) {
        rasterCandidates.push(el);
      }
    }

    let rzIdx = 0;
    for (const el of rasterCandidates) {
      if (hasAncestorInSet(el, rasterSet)) continue;
      const cs = getComputedStyle(el);
      if (isElementHidden(el, cs)) continue;
      const r = el.getBoundingClientRect();
      if (r.width <= 1 || r.height <= 1) continue;
      const box = relRectPt(r, slideRect);
      const id = 'rz-p' + pageNo + '-' + rzIdx++;
      el.setAttribute('data-probe-raster-id', id);
      rasterSet.add(el);
      tree.rasterZones.push({
        id,
        // 放大的原件仍是底图，允许在取景框上方标注。
        imageCrop: el.dataset.pptxMode === 'raster-4k' &&
          ['hidden', 'clip'].includes(cs.overflow) && !!el.querySelector(':scope > img'),
        xPt: box.xPt,
        yPt: box.yPt,
        wPt: box.wPt,
        hPt: box.hPt,
        hasShadow: Boolean(cs.boxShadow && cs.boxShadow !== 'none'),
        tag: el.tagName.toLowerCase(),
        className: typeof el.className === 'string' ? el.className : '',
      });
    }

    // ── 2. tables（原生可编辑 PowerPoint a:tbl）──
    for (const tbl of canvasEl.querySelectorAll('table')) {
      if (hasAncestorInSet(tbl, rasterSet) || hasAncestorInSet(tbl, tableSet)) {
        continue;
      }
      const cs = getComputedStyle(tbl);
      if (isElementHidden(tbl, cs)) continue;
      const parsed = extractTable(tbl, slideRect);
      if (parsed) {
        tableSet.add(tbl);
        tree.tables.push(parsed);
      }
    }

    // ── 3. svgs（受限内联 SVG）──
    for (const svg of canvasEl.querySelectorAll('svg')) {
      if (hasAncestorInSet(svg, rasterSet)) continue;
      // 跳过嵌套在另一个 <svg> 内部的 <svg>
      if (svg.parentElement && svg.parentElement.closest('svg')) continue;
      const cs = getComputedStyle(svg);
      if (isElementHidden(svg, cs)) continue;
      const entry = extractSvgEntry(svg, slideRect);
      if (entry && entry.primitives.length > 0) {
        tree.svgs.push(entry);
      }
    }

    // ── 4. boxes（可见背景 / 边框 / 阴影 / 细线 / 圆点 / ::before 装饰条）──
    let zCounter = 0;
    const allDomEls = canvasEl.querySelectorAll('*');
    for (const el of allDomEls) {
      if (el instanceof SVGElement) continue;
      const tag = el.tagName.toLowerCase();
      if (tag === 'img' || tag === 'br' || tag === 'script' || tag === 'style') continue;
      if (hasAncestorInSet(el, rasterSet) || hasAncestorInSet(el, tableSet)) {
        continue;
      }
      const cs = getComputedStyle(el);
      if (isElementHidden(el, cs)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 0.3 || r.height < 0.3) continue;

      const box = relRectPt(r, slideRect);
      const bg = parseCssColor(cs.backgroundColor);
      const borders = {
        top: parseBorderSide(cs, 'top'),
        right: parseBorderSide(cs, 'right'),
        bottom: parseBorderSide(cs, 'bottom'),
        left: parseBorderSide(cs, 'left'),
      };
      const hasBorder =
        borders.top.widthPt > 0.05 ||
        borders.right.widthPt > 0.05 ||
        borders.bottom.widthPt > 0.05 ||
        borders.left.widthPt > 0.05;
      const hasShadow = Boolean(cs.boxShadow && cs.boxShadow !== 'none');

      // 跳过与纯白舞台背景重合且无边框无阴影的纯布局容器
      const isWhiteFullStage =
        !hasBorder &&
        !hasShadow &&
        bg.hex === '#FFFFFF' &&
        box.wPt > 840 &&
        box.hPt > 320;

      if ((bg.hex && bg.alpha > 0.01 && !isWhiteFullStage) || hasBorder || hasShadow) {
        const radiusPt = parseRadiusPt(cs, box.wPt, box.hPt);
        const isCircle =
          radiusPt >= Math.min(box.wPt, box.hPt) / 2 - 0.5 &&
          Math.abs(box.wPt - box.hPt) <= 1.5;
        tree.boxes.push({
          xPt: box.xPt,
          yPt: box.yPt,
          wPt: box.wPt,
          hPt: box.hPt,
          bgColor: bg.hex,
          bgAlpha: bg.alpha,
          border: borders,
          radiusPt,
          isCircle,
          aboveImages: Number(cs.zIndex) > 0,
          hasShadow,
          zOrder: zCounter++,
          tag,
          className: typeof el.className === 'string' ? el.className : '',
        });
      }

      // 捕获绝对定位装饰伪元素
      for (const pseudo of ['::before', '::after']) {
        const pcs = getComputedStyle(el, pseudo);
        const content = pcs.content || 'none';
        if (content === 'none' || content === 'normal') continue;
        if (pcs.display === 'none' || pcs.visibility === 'hidden' || parseFloat(pcs.opacity) <= 0.01) continue;
        const pbg = parseCssColor(pcs.backgroundColor);
        const pw = (parseFloat(pcs.width) || 0) * PX_TO_PT;
        const ph = (parseFloat(pcs.height) || 0) * PX_TO_PT;
        if (pbg.hex && pbg.alpha > 0.01 && pw >= 0.3 && ph >= 0.3 && pcs.position === 'absolute') {
          const padOriginX = box.xPt + borders.left.widthPt;
          const padOriginY = box.yPt + borders.top.widthPt;
          const padBoxW = Math.max(0, box.wPt - borders.left.widthPt - borders.right.widthPt);
          const padBoxH = Math.max(0, box.hPt - borders.top.widthPt - borders.bottom.widthPt);
          const rawLeft = parseFloat(pcs.left);
          const rawRight = parseFloat(pcs.right);
          const rawTop = parseFloat(pcs.top);
          const rawBottom = parseFloat(pcs.bottom);
          const pLeft = !isNaN(rawLeft)
            ? rawLeft * PX_TO_PT
            : (!isNaN(rawRight) ? (padBoxW - pw - rawRight * PX_TO_PT) : 0);
          const pTop = !isNaN(rawTop)
            ? rawTop * PX_TO_PT
            : (!isNaN(rawBottom) ? (padBoxH - ph - rawBottom * PX_TO_PT) : 0);
          tree.boxes.push({
            xPt: round2(padOriginX + pLeft),
            yPt: round2(padOriginY + pTop),
            wPt: round2(pw),
            hPt: round2(ph),
            bgColor: pbg.hex,
            bgAlpha: pbg.alpha,
            border: {
              top: { widthPt: 0, color: null, alpha: 0, style: 'none' },
              right: { widthPt: 0, color: null, alpha: 0, style: 'none' },
              bottom: { widthPt: 0, color: null, alpha: 0, style: 'none' },
              left: { widthPt: 0, color: null, alpha: 0, style: 'none' },
            },
            radiusPt: parseRadiusPt(pcs, pw, ph),
            isCircle: false,
            hasShadow: false,
            zOrder: zCounter++,
            tag: tag + pseudo,
            className: typeof el.className === 'string' ? el.className : '',
          });
        }
      }
    }

    // ── 5. images（<img> 原图装裱）──
    for (const img of canvasEl.querySelectorAll('img')) {
      if (hasAncestorInSet(img, rasterSet)) continue;
      const cs = getComputedStyle(img);
      if (isElementHidden(img, cs)) continue;
      const r = img.getBoundingClientRect();
      if (r.width <= 1 || r.height <= 1) continue;
      const box = relRectPt(r, slideRect);
      const src = img.getAttribute('src') || '';
      // Chromium 会把 left / top / center 等关键词计算为百分比。
      const position = cs.objectPosition.split(/\s+/).map(value =>
        /^-?[\d.]+%$/.test(value) ? Math.min(1, Math.max(0, parseFloat(value) / 100)) : 0.5
      );
      const svg = /^data:image\/svg\+xml[;,]|\.svg$/i.test(src);
      tree.images.push({
        xPt: box.xPt,
        yPt: box.yPt,
        wPt: box.wPt,
        hPt: box.hPt,
        src: svg ? svgPng(img, Math.max(r.width, r.height) * 3) : src || img.currentSrc,
        naturalWidth: img.naturalWidth || 0,
        naturalHeight: img.naturalHeight || 0,
        objectFit: (cs.objectFit || 'contain').toLowerCase(),
        focalX: position[0],
        focalY: position[1],
        radiusPt: parseRadiusPt(cs, box.wPt, box.hPt),
        zOrder: zCounter++,
      });
    }

    // ── 6. texts（原生 PowerPoint 可编辑文本框，按语义容器聚合行内 runs）──
    const containerOrder = [];
    const containerTextNodes = new Map();
    const walker = document.createTreeWalker(canvasEl, NodeFilter.SHOW_TEXT);
    let tn;
    while ((tn = walker.nextNode())) {
      const parentEl = tn.parentElement;
      if (!parentEl) continue;
      if (parentEl.closest('svg')) continue;
      if (hasAncestorInSet(parentEl, rasterSet) ||
          (hasAncestorInSet(parentEl, tableSet) && !parentEl.closest('caption'))) {
        continue;
      }
      const pcs = getComputedStyle(parentEl);
      if (isElementHidden(parentEl, pcs)) continue;
      const ws = (pcs.whiteSpace || 'normal').toLowerCase();
      const preserveWs = ws === 'pre' || ws === 'pre-wrap' || ws === 'break-spaces';
      const val = tn.nodeValue || '';
      if (!preserveWs && !val.trim()) continue;
      if (preserveWs && !val.replace(/\r?\n/g, '').length) continue;

      const owner = findTextContainer(tn, canvasEl);
      if (!owner) continue;
      if (!containerTextNodes.has(owner)) {
        containerTextNodes.set(owner, []);
        containerOrder.push(owner);
      }
      containerTextNodes.get(owner).push(tn);
    }

    const ownedContainerSet = new Set(containerOrder);

    for (const owner of containerOrder) {
      const textNodes = containerTextNodes.get(owner) || [];
      if (textNodes.length === 0) continue;

      // 跳过已作为其他独立容器的子元素，避免父子双写
      const childSkipSet = new Set();
      for (const other of ownedContainerSet) {
        if (other !== owner && owner.contains(other)) {
          childSkipSet.add(other);
        }
      }

      const paragraphs = extractInlineParagraphsFromElement(owner, childSkipSet);
      const flatRuns = paragraphs.flat();
      if (flatRuns.length === 0) continue;

      const cs = getComputedStyle(owner);
      const r = owner.getBoundingClientRect();
      const padL = parseFloat(cs.paddingLeft) || 0;
      const padR = parseFloat(cs.paddingRight) || 0;
      const padT = parseFloat(cs.paddingTop) || 0;
      const padB = parseFloat(cs.paddingBottom) || 0;
      const bdrL = parseFloat(cs.borderLeftWidth) || 0;
      const bdrR = parseFloat(cs.borderRightWidth) || 0;
      const bdrT = parseFloat(cs.borderTopWidth) || 0;
      const bdrB = parseFloat(cs.borderBottomWidth) || 0;

      const contentLeft = r.left + padL + bdrL;
      const contentTop = r.top + padT + bdrT;
      const contentRight = r.right - padR - bdrR;
      const contentBottom = r.bottom - padB - bdrB;
      const contentW = Math.max(2, contentRight - contentLeft);
      const contentH = Math.max(2, contentBottom - contentTop);

      // 测量文本节点真实 Range 外接框（处理容器内混排内联 <svg> 图标或兄弟块时的避让）
      let rMinL = Infinity;
      let rMinT = Infinity;
      let rMaxR = -Infinity;
      let rMaxB = -Infinity;
      for (const tNode of textNodes) {
        const range = document.createRange();
        range.selectNodeContents(tNode);
        const rr = range.getBoundingClientRect();
        if (rr.width > 0 || rr.height > 0) {
          if (rr.left < rMinL) rMinL = rr.left;
          if (rr.top < rMinT) rMinT = rr.top;
          if (rr.right > rMaxR) rMaxR = rr.right;
          if (rr.bottom > rMaxB) rMaxB = rr.bottom;
        }
      }

      const alignRaw = (cs.textAlign || 'left').toLowerCase();
      const singleGridItem = (cs.display === 'grid' || cs.display === 'inline-grid') &&
        owner.childElementCount === 0;
      let align = 'left';
      if (alignRaw === 'center' || (isFlexOrGrid(owner) && cs.justifyContent === 'center') ||
          (singleGridItem && cs.justifyItems === 'center')) {
        align = 'center';
      } else if (alignRaw === 'right' || alignRaw === 'end') {
        align = 'right';
      } else if (alignRaw === 'justify') {
        align = 'justify';
      }

      let valign = 'top';
      const disp = (cs.display || '').toLowerCase();
      if (
        (disp === 'flex' || disp === 'inline-flex' || singleGridItem) &&
        cs.alignItems === 'center'
      ) {
        valign = 'middle';
      } else if (align === 'center' && hasOwnBoxDecoration(cs) && paragraphs.length === 1) {
        valign = 'middle';
      }

      const hasInlineMedia = Boolean(owner.querySelector('svg, img'));
      const hasSubBlocks = childSkipSet.size > 0;

      let finalL = contentLeft;
      let finalT = contentTop;
      let finalW = contentW;
      let finalH = contentH;

      if ((hasInlineMedia || hasSubBlocks) && isFinite(rMinL) && rMaxR > rMinL) {
        finalL = rMinL;
        finalT = rMinT;
        finalW = Math.max(rMaxR - rMinL, Math.min(contentRight - rMinL, contentW));
        finalH = Math.max(rMaxB - rMinT, 4);
      }

      const firstFsPx = parseFloat(cs.fontSize) || 16;
      const lhPx = parseFloat(cs.lineHeight);
      const lineHeightRatio = !isNaN(lhPx) && firstFsPx > 0 ? round2(lhPx / firstFsPx) : 1.42;

      const singleLineCheck =
        paragraphs.length === 1 &&
        isFinite(rMinT) &&
        rMaxB - rMinT <= firstFsPx * Math.max(1.55, lineHeightRatio * 1.15);

      tree.texts.push({
        xPt: round2((finalL - slideRect.left) * PX_TO_PT),
        yPt: round2((finalT - slideRect.top) * PX_TO_PT),
        wPt: round2(finalW * PX_TO_PT),
        hPt: round2(finalH * PX_TO_PT),
        align,
        valign,
        lineHeightRatio,
        isSingleLine: singleLineCheck,
        whiteSpace: (cs.whiteSpace || 'normal').toLowerCase(),
        paragraphs,
        runs: flatRuns,
        tag: owner.tagName.toLowerCase(),
        className: typeof owner.className === 'string' ? owner.className : '',
      });
    }

    return tree;
  }

  function runProbe() {
    const slides = Array.from(document.querySelectorAll('.v2-probe-slide'));
    let payload;
    try {
      const trees = slides.map(probeSingleSlide);
      const shellImages = {};
      for (const img of document.querySelectorAll('body > img[data-shell-svg]')) {
        const key = img.dataset.shellSvg;
        shellImages[key] = img.naturalWidth ? svgPng(img, ['cover_photo', 'cover_band', 'toc_panel'].includes(key) ? 2400 : 960) : null;
      }
      payload = {ok: true, slideCount: trees.length, slides: trees, shellImages};
    } catch (error) {
      payload = {ok: false, error: String(error)};
    }
    let pre = document.getElementById('v2-dom-probe-result');
    if (!pre) {
      pre = document.createElement('pre');
      pre.id = 'v2-dom-probe-result';
      pre.style.display = 'none';
      document.body.appendChild(pre);
    }
    pre.textContent = JSON.stringify(payload);
  }

  window.addEventListener('load', () => {
    const ready = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
    ready.then(runProbe, runProbe);
  });
})();

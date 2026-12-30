const SLIDES = DECK_DATA.slides || [];
const TIMER_PREF_KEY = "academic_ppt_timer_" + DECK_DATA.deckId;
const SPLIT_PREF_KEY = "academic_ppt_split_" + DECK_DATA.deckId;
const params = new URLSearchParams(location.search);
const isCapture = ["1", "true"].includes(params.get("capture"));
const isPresenter = !isCapture && params.get("presenter") === "1";
const templates = document.querySelectorAll("body > template.v2-slide-item");
const requested = Number(location.hash.match(/^#p(\d+)$/i)?.[1] || params.get("slide") || params.get("page"));
let curIdx = Number.isInteger(requested) && requested > 0 && requested <= SLIDES.length ? requested - 1 : 0;

function mountSlide(host, idx) {
  host.replaceChildren(templates[idx].content.cloneNode(true));
}

// 抓拍只挂载指定页，跳过同步、计时和键鼠事件。
if (isCapture) {
  document.documentElement.classList.add("capture-mode");
  if (templates[curIdx]) mountSlide(document.getElementById("slideHost"), curIdx);
  return;
}

// ── 交互与标注状态 ──
let overviewOpen = false;
let activeTool = "none"; // "none" | "laser" | "pen" | "highlighter" | "rect"
const PALETTES = {
  pen: [
    { col: "#DC2626", name: "红笔" },
    { col: "#2563EB", name: "蓝笔" },
    { col: "#D97706", name: "橙笔" },
    { col: "#16A34A", name: "绿笔" },
  ],
  rect: [
    { col: "#DC2626", name: "红框" },
    { col: "#2563EB", name: "蓝框" },
    { col: "#D97706", name: "橙框" },
    { col: "#16A34A", name: "绿框" },
  ],
  highlighter: [
    { col: "#FACC15", name: "黄荧光" },
    { col: "#22D3EE", name: "青荧光" },
    { col: "#FB7185", name: "粉荧光" },
    { col: "#4ADE80", name: "绿荧光" },
  ],
};
const toolColors = {
  pen: "#DC2626",
  rect: "#DC2626",
  highlighter: "#FACC15",
};

// 每页矢量笔画表: pageIdx -> Stroke[]
const strokesByPage = {};
let drawing = false;
let draftStroke = null;
let remoteLiveStroke = null;
let lastLaserEmit = 0;
let lastStrokeLiveEmit = 0;
let lastWheelTime = 0;
let presenterWin = null;
let hudTimer = null;
let toastTimer = null;

// ── 演讲者计时器状态（默认正计时；倒计时初值继承 AI 生成时长并支持自由输入） ──
const defaultTargetSec = Math.max(10, Math.round((DECK_DATA.targetMinutes || 15) * 60));
let targetSec = defaultTargetSec;
try {
  const savedSec = Number(localStorage.getItem(TIMER_PREF_KEY));
  if (Number.isFinite(savedSec) && savedSec >= 10 && savedSec <= 35999) {
    targetSec = Math.round(savedSec);
  }
} catch (_) {}
let timerRunning = false;
let timerCountdown = false; // 默认正计时
let elapsedMs = 0;
let startedAt = 0;
let notesFontSize = 16;

function showToast(msg) {
  const el = document.getElementById("deckToast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 1700);
}

function isTypingInInput(ev) {
  const t = ev && ev.target;
  if (!t) return false;
  const tag = (t.tagName || "").toUpperCase();
  return tag === "INPUT" || tag === "TEXTAREA" || t.isContentEditable;
}

// 只同步本次放映打开的两个窗口，同一文件的其他放映互不影响。
function peerWindow() {
  return isPresenter ? window.opener : presenterWin;
}

function sendSync(payload) {
  const peer = peerWindow();
  if (peer && !peer.closed) peer.postMessage({ ...payload, deckId: DECK_DATA.deckId }, "*");
}

function broadcastPage(idx) {
  sendSync({ type: "sync-page", idx });
}

function broadcastPageStrokes(pageIdx) {
  sendSync({ type: "sync-strokes", pageIdx, strokes: strokesByPage[pageIdx] || [] });
}

function broadcastLiveStroke(pageIdx, stroke) {
  sendSync({ type: "sync-stroke-live", pageIdx, stroke });
}

function broadcastLaser(x, y, visible) {
  sendSync({ type: "sync-laser", x, y, visible });
}

function onSyncPayload(data) {
  if (!data || data.deckId !== DECK_DATA.deckId) return;
  if (data.type === "sync-page") {
    const ni = Number(data.idx);
    if (Number.isFinite(ni) && ni >= 0 && ni < SLIDES.length && ni !== curIdx) {
      goTo(ni, false);
    }
  } else if (data.type === "sync-strokes") {
    const p = Number(data.pageIdx);
    if (Number.isFinite(p)) {
      strokesByPage[p] = Array.isArray(data.strokes) ? data.strokes : [];
      remoteLiveStroke = null;
      if (p === curIdx) {
        redrawActiveCanvas();
        updateInkActionButtons();
      }
    }
  } else if (data.type === "sync-stroke-live") {
    const p = Number(data.pageIdx);
    if (p === curIdx) {
      remoteLiveStroke = data.stroke || null;
      redrawRemoteInk();
    }
  } else if (data.type === "sync-laser") {
    applyLaserVisual(data.x, data.y, !!data.visible);
  } else if (data.type === "sync-request-state") {
    sendSync({ type: "sync-full-state", idx: curIdx, strokesByPage });
  } else if (data.type === "sync-full-state") {
    if (data.strokesByPage && typeof data.strokesByPage === "object") {
      for (const [k, v] of Object.entries(data.strokesByPage)) {
        if (Array.isArray(v)) strokesByPage[Number(k)] = v;
      }
    }
    const ni = Number(data.idx);
    if (Number.isFinite(ni) && ni >= 0 && ni < SLIDES.length && ni !== curIdx) {
      goTo(ni, false);
    } else {
      redrawActiveCanvas();
      updateInkActionButtons();
    }
  }
}

window.addEventListener("message", (ev) => {
  if (ev.source && ev.source === peerWindow()) onSyncPayload(ev.data);
});

// ── 原生 SVG 矢量标注渲染核心（1280×720 viewBox，4K/5K 无损锐利 + 二次贝塞尔曲线平滑） ──
const SVG_NS = "http://www.w3.org/2000/svg";

function getActiveCanvas() {
  return document.getElementById(isPresenter ? "prInkCanvas" : "inkCanvas");
}
function getActiveLaserEl() {
  return document.getElementById(isPresenter ? "prLaserDot" : "laserDot");
}
function getActiveStageBox() {
  return document.getElementById(isPresenter ? "prCurScale" : "deckFrame");
}

function buildSmoothPathD(pts) {
  if (!pts || !pts.length) return "";
  if (pts.length === 1) return `M ${pts[0][0]} ${pts[0][1]}`;
  if (pts.length === 2) return `M ${pts[0][0]} ${pts[0][1]} L ${pts[1][0]} ${pts[1][1]}`;
  let d = `M ${pts[0][0]} ${pts[0][1]}`;
  const m0x = ((pts[0][0] + pts[1][0]) / 2).toFixed(2);
  const m0y = ((pts[0][1] + pts[1][1]) / 2).toFixed(2);
  d += ` L ${m0x} ${m0y}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const mx = ((pts[i][0] + pts[i + 1][0]) / 2).toFixed(2);
    const my = ((pts[i][1] + pts[i + 1][1]) / 2).toFixed(2);
    d += ` Q ${pts[i][0]} ${pts[i][1]} ${mx} ${my}`;
  }
  const last = pts[pts.length - 1];
  d += ` L ${last[0]} ${last[1]}`;
  return d;
}

function createStrokeSvgNode(st) {
  if (!st) return null;
  const color = st.color || "#DC2626";
  const width = st.width || 3;
  const alpha = typeof st.alpha === "number" ? st.alpha : 1;

  if (st.tool === "rect") {
    const x = Math.min(st.x1, st.x2);
    const y = Math.min(st.y1, st.y2);
    const w = Math.abs(st.x2 - st.x1);
    const h = Math.abs(st.y2 - st.y1);
    if (w < 1.5 && h < 1.5) return null;
    const r = document.createElementNS(SVG_NS, "rect");
    r.setAttribute("x", x.toFixed(2));
    r.setAttribute("y", y.toFixed(2));
    r.setAttribute("width", w.toFixed(2));
    r.setAttribute("height", h.toFixed(2));
    r.setAttribute("rx", "5");
    r.setAttribute("ry", "5");
    r.setAttribute("fill", "none");
    r.setAttribute("stroke", color);
    r.setAttribute("stroke-width", String(width));
    r.setAttribute("stroke-opacity", String(alpha));
    r.setAttribute("stroke-linejoin", "round");
    return r;
  }

  if (Array.isArray(st.points) && st.points.length > 0) {
    if (st.points.length === 1) {
      const c = document.createElementNS(SVG_NS, "circle");
      c.setAttribute("cx", String(st.points[0][0]));
      c.setAttribute("cy", String(st.points[0][1]));
      c.setAttribute("r", String(width / 2));
      c.setAttribute("fill", color);
      c.setAttribute("fill-opacity", String(alpha));
      return c;
    }
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("d", buildSmoothPathD(st.points));
    p.setAttribute("fill", "none");
    p.setAttribute("stroke", color);
    p.setAttribute("stroke-width", String(width));
    p.setAttribute("stroke-opacity", String(alpha));
    p.setAttribute("stroke-linecap", "round");
    p.setAttribute("stroke-linejoin", "round");
    return p;
  }
  return null;
}

function renderSingleLayer(groupCls, stroke) {
  const svg = getActiveCanvas();
  if (!svg) return;
  const g = svg.querySelector("." + groupCls);
  if (!g) return;
  g.textContent = "";
  const node = createStrokeSvgNode(stroke);
  if (node) g.appendChild(node);
}

function redrawDraftInk() {
  renderSingleLayer("ink-draft", draftStroke);
}

function redrawRemoteInk() {
  renderSingleLayer("ink-remote", remoteLiveStroke);
}

function redrawCommittedInk() {
  const svg = getActiveCanvas();
  if (!svg) return;
  const g = svg.querySelector(".ink-committed");
  if (!g) return;
  g.textContent = "";
  const list = strokesByPage[curIdx] || [];
  for (const st of list) {
    const node = createStrokeSvgNode(st);
    if (node) g.appendChild(node);
  }
}

function redrawActiveCanvas() {
  redrawCommittedInk();
  redrawRemoteInk();
  redrawDraftInk();
}

function applyLaserVisual(x, y, visible) {
  const dot = getActiveLaserEl();
  if (!dot) return;
  if (!visible) {
    dot.style.display = "none";
    return;
  }
  dot.style.display = "block";
  dot.style.left = ((x / 1280) * 100).toFixed(4) + "%";
  dot.style.top = ((y / 720) * 100).toFixed(4) + "%";
}

function undoCurrentInk() {
  const list = strokesByPage[curIdx];
  if (!list || !list.length) return;
  list.pop();
  redrawActiveCanvas();
  updateInkActionButtons();
  broadcastPageStrokes(curIdx);
}

function clearCurrentInk() {
  const list = strokesByPage[curIdx];
  if (!list || !list.length) {
    showToast("当前页暂无标注");
    return;
  }
  strokesByPage[curIdx] = [];
  draftStroke = null;
  remoteLiveStroke = null;
  redrawActiveCanvas();
  updateInkActionButtons();
  broadcastPageStrokes(curIdx);
  showToast("已清除当前页标注");
}

function updateInkActionButtons() {
  const hasInk = (strokesByPage[curIdx] || []).length > 0;
  const isDraw = activeTool === "pen" || activeTool === "highlighter" || activeTool === "rect";
  if (isPresenter) {
    const u = document.getElementById("prUndoInk");
    const c = document.getElementById("prClearInk");
    if (u) u.disabled = !hasInk;
    if (c) c.disabled = !hasInk;
  } else {
    const u = document.getElementById("btnUndoInk");
    const c = document.getElementById("btnClearInk");
    if (u) { u.style.display = (isDraw || hasInk) ? "inline-flex" : "none"; u.disabled = !hasInk; }
    if (c) { c.style.display = (isDraw || hasInk) ? "inline-flex" : "none"; c.disabled = !hasInk; }
  }
}

function renderColorDots() {
  const container = document.getElementById(isPresenter ? "prColorGroup" : "hudColorGroup");
  if (!container) return;
  const paletteKey = (activeTool === "pen" || activeTool === "highlighter" || activeTool === "rect") ? activeTool : null;
  if (!paletteKey) {
    container.innerHTML = "";
    container.classList.add("hidden");
    return;
  }
  container.classList.remove("hidden");
  const list = PALETTES[paletteKey];
  const curCol = toolColors[paletteKey];
  container.innerHTML = list.map(item => `
    <span class="color-dot ${item.col === curCol ? "active" : ""}"
          data-col="${item.col}"
          style="background:${item.col}"
          title="${item.name}"></span>
  `).join("");
  container.querySelectorAll(".color-dot").forEach(dot => {
    dot.onclick = (e) => {
      e.stopPropagation();
      toolColors[paletteKey] = dot.dataset.col;
      renderColorDots();
    };
  });
}

function setActiveTool(tool, silent = false) {
  const next = (tool === activeTool && tool !== "none") ? "none" : tool;
  if (activeTool === "laser" && next !== "laser") {
    applyLaserVisual(0, 0, false);
    broadcastLaser(0, 0, false);
  }
  activeTool = next;
  const isDraw = activeTool === "pen" || activeTool === "highlighter" || activeTool === "rect";
  document.body.classList.toggle("tool-draw", isDraw);
  document.body.classList.toggle("tool-laser", activeTool === "laser");

  document.querySelectorAll("[data-tool]").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.tool === activeTool);
  });
  renderColorDots();
  updateInkActionButtons();

  const hintEl = document.getElementById("prModeHint");
  if (hintEl) {
    const hints = {
      none: "点击画面或滚轮翻页",
      laser: "激光笔实时投屏",
      pen: "自由画笔实时投屏",
      highlighter: "荧光笔实时投屏",
      rect: "拖拽框选实时投屏",
    };
    hintEl.textContent = hints[activeTool] || "";
  }
  if (!silent) {
    const labels = {
      none: "已切回指针翻页模式",
      laser: "激光笔已开启，再点一次关闭",
      pen: "自由画笔已开启，再点一次关闭",
      highlighter: "半透明荧光笔已开启，再点一次关闭",
      rect: "矩形框工具已开启，再点一次关闭",
    };
    showToast(labels[activeTool] || "");
  }
}

// ── 舞台缩放与页面渲染（缩放与内容挂载分离，拖拽调宽不闪屏、不丢墨迹） ──
function fitMainStage() {
  if (isPresenter) return;
  const frame = document.getElementById("deckFrame");
  const inner = document.getElementById("deckStageInner");
  const vw = window.innerWidth, vh = window.innerHeight;
  const s = Math.min(vw / 1280, vh / 720);
  frame.style.width = Math.floor(1280 * s) + "px";
  frame.style.height = Math.floor(720 * s) + "px";
  inner.style.transform = `scale(${s})`;
}

function fitPresenterStages() {
  if (!isPresenter) return;
  const curSlot = document.getElementById("prCurSlot");
  const curScale = document.getElementById("prCurScale");
  const curInner = document.getElementById("prCurInner");
  if (curSlot && curScale && curInner) {
    const rw = Math.max(160, curSlot.clientWidth - 8);
    const rh = Math.max(90, curSlot.clientHeight - 8);
    const s = Math.min(rw / 1280, rh / 720);
    curScale.style.width = Math.floor(1280 * s) + "px";
    curScale.style.height = Math.floor(720 * s) + "px";
    curInner.style.transform = `scale(${s})`;
  }

  const nxtSlot = document.getElementById("prNxtSlot");
  const nxtBox = nxtSlot && nxtSlot.querySelector(".pr-slide-scale");
  if (nxtSlot && nxtBox) {
    const rw = Math.max(100, nxtSlot.clientWidth - 6);
    const rh = Math.max(56, nxtSlot.clientHeight - 6);
    const s = Math.min(rw / 1280, rh / 720);
    nxtBox.style.width = Math.floor(1280 * s) + "px";
    nxtBox.style.height = Math.floor(720 * s) + "px";
    const inner = nxtBox.querySelector(".pr-slide-inner");
    if (inner) inner.style.transform = `scale(${s})`;
  }
}

function formatPageCounter() {
  return `${String(curIdx + 1).padStart(2, "0")} / ${String(SLIDES.length).padStart(2, "0")}`;
}

function renderMainSlide() {
  const sl = SLIDES[curIdx];
  if (!sl) return;
  mountSlide(document.getElementById("slideHost"), curIdx);
  document.getElementById("hudPg").textContent = formatPageCounter();
  const pct = SLIDES.length > 1 ? ((curIdx + 1) / SLIDES.length) * 100 : 100;
  document.getElementById("deckProgressFill").style.width = pct + "%";
  remoteLiveStroke = null;
  redrawActiveCanvas();
  updateInkActionButtons();
  fitMainStage();
}

function renderPresenterView() {
  const sl = SLIDES[curIdx];
  const nxt = SLIDES[curIdx + 1] || null;
  document.getElementById("prDeckTitle").textContent = DECK_DATA.title || "演讲者视图";
  document.getElementById("prPg").textContent = formatPageCounter();
  document.getElementById("prCurTitle").textContent = sl ? `P${String(sl.page).padStart(2,"0")} · ${sl.title || ""}` : "";
  document.getElementById("prNxtTitle").textContent = nxt ? `P${String(nxt.page).padStart(2,"0")} · ${nxt.title || ""}` : "已至最后一页";

  if (sl) mountSlide(document.getElementById("prCurHost"), curIdx);

  const nxtSlot = document.getElementById("prNxtSlot");
  const nxtCard = document.getElementById("prNextCard");
  const nxtCta = document.getElementById("prNextCta");
  if (nxt) {
    nxtCard.classList.remove("disabled");
    nxtCta.textContent = "点击切换 ›";
    nxtSlot.innerHTML = '<div class="pr-slide-scale"><div class="pr-slide-inner"></div></div>';
    mountSlide(nxtSlot.querySelector(".pr-slide-inner"), curIdx + 1);
  } else {
    nxtCard.classList.add("disabled");
    nxtCta.textContent = "最后一页";
    nxtSlot.innerHTML = '<div style="color:#64748B;font-size:12.5px;">放映结束</div>';
  }

  const sp = (sl && sl.speech) || {};
  const notes = document.getElementById("prNotesText");
  notes.textContent = sp.text || "（本页暂无演讲稿）";
  notes.scrollTop = 0;
  document.getElementById("prPace").textContent = sp.seconds ? `建议约 ${sp.seconds} 秒` : "";

  const trEl = document.getElementById("prTransition");
  if (sp.transition) {
    trEl.style.display = "block";
    const label = document.createElement("b");
    label.textContent = "翻页过渡";
    trEl.replaceChildren(label, sp.transition);
    trEl.scrollTop = 0;
  } else {
    trEl.style.display = "none";
  }

  remoteLiveStroke = null;
  redrawActiveCanvas();
  updateInkActionButtons();
  requestAnimationFrame(fitPresenterStages);
}

function goTo(idx, emit = true) {
  const clamped = Math.max(0, Math.min(SLIDES.length - 1, idx));
  curIdx = clamped;
  draftStroke = null;
  drawing = false;
  try { history.replaceState(null, "", `${isPresenter ? "?presenter=1" : ""}#p${curIdx + 1}`); } catch (_) {}
  if (isPresenter) renderPresenterView();
  else renderMainSlide();
  if (overviewOpen) updateOverviewHighlight();
  if (emit) broadcastPage(curIdx);
}

// ── 页码按钮原地直输跳页 ──
function openInlinePageJump(btnEl) {
  if (btnEl.dataset.editing === "1") return;
  btnEl.dataset.editing = "1";
  const origText = btnEl.textContent;
  const inp = document.createElement("input");
  inp.type = "text";
  inp.className = "pg-jump-input";
  inp.value = String(curIdx + 1);
  inp.setAttribute("aria-label", "输入目标页码");
  btnEl.textContent = "";
  btnEl.appendChild(inp);
  inp.focus();
  inp.select();

  let done = false;
  const finish = (apply) => {
    if (done) return;
    done = true;
    const raw = inp.value.trim();
    btnEl.dataset.editing = "0";
    btnEl.textContent = origText;
    if (apply && raw) {
      const num = parseInt(raw, 10);
      if (Number.isFinite(num) && num >= 1 && num <= SLIDES.length) {
        goTo(num - 1);
      } else {
        showToast(`请输入 1–${SLIDES.length} 之间的页码`);
      }
    } else {
      btnEl.textContent = formatPageCounter();
    }
  };
  inp.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") { e.preventDefault(); finish(true); }
    else if (e.key === "Escape") { e.preventDefault(); finish(false); }
  });
  inp.addEventListener("click", (e) => e.stopPropagation());
  inp.addEventListener("blur", () => finish(true));
}

// 总览只改变本窗口的显示。选中另一页才通知对端翻页。
const overview = document.getElementById("overviewOverlay");
const grid = document.getElementById("ovGrid");
const overviewButton = document.getElementById(isPresenter ? "prOverview" : "btnOverview");
if (isPresenter) document.querySelector(".pr-stage-card").append(overview);
const resizeThumbs = new ResizeObserver(() => {
  if (!overviewOpen || !grid.firstElementChild) return;
  const scale = grid.querySelector(".ov-thumb").clientWidth / 1280;
  grid.querySelectorAll(".ov-thumb-inner").forEach(el => el.style.transform = "scale(" + scale + ")");
});

function toggleOverview(open = !overviewOpen) {
  overviewOpen = open;
  getActiveStageBox().inert = open;
  overview.classList.toggle("open", open);
  document.body.classList.toggle("overview-open", open);
  overviewButton.setAttribute("aria-expanded", String(open));
  overviewButton.textContent = open ? (isPresenter ? "收起总览" : "收起") : (isPresenter ? "全页总览" : "总览");
  if (!open) {
    overviewButton.focus({ preventScroll: true });
    return;
  }
  if (!grid.children.length) {
    SLIDES.forEach((sl, idx) => {
      const card = document.createElement("button");
      card.className = "ov-card";
      card.dataset.idx = idx;
      card.innerHTML = '<div class="ov-thumb"><div class="ov-thumb-inner" inert></div></div>' +
        '<div class="ov-meta"><span class="ov-no"></span><span class="ov-nm"></span></div>';
      card.querySelector(".ov-no").textContent = String(sl.page).padStart(2, "0");
      card.querySelector(".ov-nm").textContent = sl.title;
      mountSlide(card.querySelector(".ov-thumb-inner"), idx);
      grid.append(card);
    });
    if (grid.firstElementChild) resizeThumbs.observe(grid.querySelector(".ov-thumb"));
  }
  updateOverviewHighlight();
  grid.children[curIdx]?.scrollIntoView({ block: "nearest", behavior: "instant" });
}

function updateOverviewHighlight() {
  document.getElementById("ovTitle").textContent = "全页总览 · " + formatPageCounter();
  for (const card of grid.children) {
    const current = Number(card.dataset.idx) === curIdx;
    card.classList.toggle("cur", current);
    card.setAttribute("aria-current", String(current));
  }
}

overviewButton.onclick = () => toggleOverview();
let dismissedByClick = false;
document.addEventListener("click", e => {
  // 双击缩略图时，第二击可能已经落到下方的放映画面。
  if (dismissedByClick && e.detail > 1) {
    e.stopPropagation();
    return;
  }
  dismissedByClick = false;
  if (!overviewOpen || overviewButton.contains(e.target)) return;
  // 拦住外部点击，避免收起时触发底下的画面翻页或下一页预告。
  e.stopPropagation();
  dismissedByClick = true;
  const card = e.target.closest(".ov-card");
  toggleOverview(false);
  if (card && grid.contains(card) && Number(card.dataset.idx) !== curIdx) goTo(Number(card.dataset.idx));
}, true);

function openPresenterWindow() {
  if (isPresenter) return;
  if (presenterWin && !presenterWin.closed) { presenterWin.focus(); return; }
  const baseUrl = location.href.split("#")[0].split("?")[0];
  const url = `${baseUrl}?presenter=1#p${curIdx + 1}`;
  presenterWin = window.open(url, "_blank", "width=1360,height=800");
  if (presenterWin) {
    presenterWin.focus();
    showToast("已打开演讲者双屏同步视图");
  } else {
    showToast("浏览器拦截了弹窗，请允许弹窗后再点“演讲者视图”");
  }
}

function toggleFullscreen() {
  if (!document.fullscreenElement) document.documentElement.requestFullscreen?.();
  else document.exitFullscreen?.();
}

// ── 统一舞台交互：指针点击翻页 + 激光笔 + 画笔 + 荧光笔 + 矩形框 ──
function stagePointFromEvent(stageEl, e) {
  const rect = stageEl.getBoundingClientRect();
  return {
    x: Math.max(0, Math.min(1280, (e.clientX - rect.left) * (1280 / rect.width))),
    y: Math.max(0, Math.min(720, (e.clientY - rect.top) * (720 / rect.height))),
  };
}

function bindStageInteractions(stageEl, canvasEl) {
  if (!stageEl || !canvasEl) return;

  // 点击舞台翻页（仅指针模式下触发，避免激光/绘制时误翻页）
  stageEl.addEventListener("click", (e) => {
    if (activeTool !== "none" || overviewOpen) return;
    const rect = stageEl.getBoundingClientRect();
    const relX = (e.clientX - rect.left) / rect.width;
    if (relX < 0.22) goTo(curIdx - 1);
    else goTo(curIdx + 1);
  });

  // 激光笔追踪与双屏同步
  stageEl.addEventListener("pointermove", (e) => {
    if (overviewOpen || activeTool !== "laser") return;
    const pt = stagePointFromEvent(stageEl, e);
    applyLaserVisual(pt.x, pt.y, true);
    const now = performance.now();
    if (now - lastLaserEmit >= 24) {
      lastLaserEmit = now;
      broadcastLaser(pt.x, pt.y, true);
    }
  });
  stageEl.addEventListener("pointerleave", () => {
    if (activeTool !== "laser") return;
    applyLaserVisual(0, 0, false);
    broadcastLaser(0, 0, false);
  });

  // 自由画笔 / 半透明荧光笔 / 矩形框绘制
  canvasEl.addEventListener("pointerdown", (e) => {
    if (activeTool !== "pen" && activeTool !== "highlighter" && activeTool !== "rect") return;
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    drawing = true;
    canvasEl.setPointerCapture(e.pointerId);
    const pt = stagePointFromEvent(stageEl, e);

    if (activeTool === "rect") {
      draftStroke = {
        id: Date.now() + "_" + Math.random().toString(36).slice(2, 6),
        tool: "rect",
        color: toolColors.rect,
        width: 2.6,
        alpha: 1,
        x1: Math.round(pt.x * 10) / 10,
        y1: Math.round(pt.y * 10) / 10,
        x2: Math.round(pt.x * 10) / 10,
        y2: Math.round(pt.y * 10) / 10,
      };
    } else {
      const isHi = activeTool === "highlighter";
      draftStroke = {
        id: Date.now() + "_" + Math.random().toString(36).slice(2, 6),
        tool: activeTool,
        color: toolColors[activeTool],
        width: isHi ? 22 : 3.0,
        alpha: isHi ? 0.32 : 1,
        points: [[Math.round(pt.x * 10) / 10, Math.round(pt.y * 10) / 10]],
      };
    }
    redrawDraftInk();
    broadcastLiveStroke(curIdx, draftStroke);
  });

  canvasEl.addEventListener("pointermove", (e) => {
    if (!drawing || !draftStroke) return;
    e.preventDefault();
    const evList = (typeof e.getCoalescedEvents === "function") ? e.getCoalescedEvents() : [];
    const samples = evList.length ? evList : [e];
    let changed = false;

    if (draftStroke.tool === "rect") {
      const pt = stagePointFromEvent(stageEl, samples[samples.length - 1]);
      draftStroke.x2 = Math.round(pt.x * 10) / 10;
      draftStroke.y2 = Math.round(pt.y * 10) / 10;
      changed = true;
    } else {
      const pts = draftStroke.points;
      for (const se of samples) {
        const pt = stagePointFromEvent(stageEl, se);
        const prev = pts[pts.length - 1];
        const dx = pt.x - prev[0], dy = pt.y - prev[1];
        if (dx * dx + dy * dy < 3.24) continue; // 1.8px 精细采样
        pts.push([Math.round(pt.x * 10) / 10, Math.round(pt.y * 10) / 10]);
        changed = true;
      }
    }
    if (!changed) return;
    redrawDraftInk();
    const now = performance.now();
    if (now - lastStrokeLiveEmit >= 28) {
      lastStrokeLiveEmit = now;
      broadcastLiveStroke(curIdx, draftStroke);
    }
  });

  const finishStroke = () => {
    if (!drawing || !draftStroke) return;
    drawing = false;
    let valid = true;
    if (draftStroke.tool === "rect") {
      const w = Math.abs(draftStroke.x2 - draftStroke.x1);
      const h = Math.abs(draftStroke.y2 - draftStroke.y1);
      valid = Math.max(w, h) >= 6;
    }
    if (valid) {
      if (!strokesByPage[curIdx]) strokesByPage[curIdx] = [];
      strokesByPage[curIdx].push(draftStroke);
    }
    draftStroke = null;
    redrawActiveCanvas();
    updateInkActionButtons();
    broadcastLiveStroke(curIdx, null);
    broadcastPageStrokes(curIdx);
  };

  canvasEl.addEventListener("pointerup", finishStroke);
  canvasEl.addEventListener("pointercancel", finishStroke);
}

// ── 观众屏触摸滑动翻页 + 进度条跳页 ──
let touchStartX = null, touchStartY = null;
document.getElementById("deckFrame").addEventListener("touchstart", (e) => {
  if (overviewOpen || activeTool !== "none" || e.touches.length !== 1) return;
  touchStartX = e.touches[0].clientX;
  touchStartY = e.touches[0].clientY;
}, { passive: true });
document.getElementById("deckFrame").addEventListener("touchend", (e) => {
  if (activeTool !== "none" || touchStartX === null || !e.changedTouches.length) return;
  const dx = e.changedTouches[0].clientX - touchStartX;
  const dy = e.changedTouches[0].clientY - touchStartY;
  touchStartX = touchStartY = null;
  if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.4) {
    goTo(dx < 0 ? curIdx + 1 : curIdx - 1);
  }
}, { passive: true });

document.getElementById("deckProgress").addEventListener("click", (e) => {
  if (!SLIDES.length) return;
  const rect = e.currentTarget.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(0.9999, (e.clientX - rect.left) / rect.width));
  goTo(Math.floor(ratio * SLIDES.length));
});

// 只接收方向键和常见翻页笔发送的上下页键。
window.addEventListener("keydown", (e) => {
  if (overviewOpen || isTypingInInput(e) || e.isComposing || e.defaultPrevented) return;
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const prev = ["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key);
  const next = ["ArrowRight", "ArrowDown", "PageDown"].includes(e.key);
  if (!prev && !next) return;
  e.preventDefault();
  const target = curIdx + (prev ? -1 : 1);
  if (target >= 0 && target < SLIDES.length) goTo(target);
});

// ── 双端滚轮翻页（严格隔离演讲者右侧讲稿滚动区与总览层） ──
window.addEventListener("wheel", (e) => {
  if (overviewOpen || isTypingInInput(e)) return;
  if (e.ctrlKey || e.metaKey) return;
  if (e.target.closest?.(".pr-notes-card")) return;
  if (Math.abs(e.deltaY) < 18 && Math.abs(e.deltaX) < 18) return;
  const now = performance.now();
  if (now - lastWheelTime < 260) return;
  lastWheelTime = now;
  const delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
  if (delta > 0) goTo(curIdx + 1);
  else if (delta < 0) goTo(curIdx - 1);
}, { passive: true });

// ── 演讲者中缝拖拽调宽（记忆宽度，双击复位默认 30%） ──
(function initSplitter() {
  const splitter = document.getElementById("prSplitter");
  const rightEl = document.getElementById("prRight");
  const bodyEl = document.getElementById("prBody");
  if (!splitter || !rightEl || !bodyEl) return;

  try {
    const savedW = Number(localStorage.getItem(SPLIT_PREF_KEY));
    if (Number.isFinite(savedW) && savedW >= 240 && savedW <= 560) {
      rightEl.style.width = savedW + "px";
    }
  } catch (_) {}

  let dragging = false;
  splitter.addEventListener("pointerdown", (e) => {
    dragging = true;
    splitter.classList.add("dragging");
    splitter.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  splitter.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const rect = bodyEl.getBoundingClientRect();
    const maxW = Math.min(560, Math.floor(rect.width * 0.46));
    const minW = 240;
    const nextW = Math.max(minW, Math.min(maxW, Math.round(rect.right - e.clientX - 14)));
    rightEl.style.width = nextW + "px";
    fitPresenterStages();
  });
  const endDrag = () => {
    if (!dragging) return;
    dragging = false;
    splitter.classList.remove("dragging");
    const w = parseInt(rightEl.style.width, 10);
    if (Number.isFinite(w)) {
      try { localStorage.setItem(SPLIT_PREF_KEY, String(w)); } catch (_) {}
    }
    fitPresenterStages();
  };
  splitter.addEventListener("pointerup", endDrag);
  splitter.addEventListener("pointercancel", endDrag);
  splitter.addEventListener("dblclick", () => {
    rightEl.style.width = "";
    try { localStorage.removeItem(SPLIT_PREF_KEY); } catch (_) {}
    fitPresenterStages();
  });
})();

// ── 计时器：默认正计时，倒计时支持自由输入（如 10、12.5 或 08:30） ──
function fmtTime(sec) {
  const neg = sec < 0;
  const abs = Math.abs(Math.floor(sec));
  const h = Math.floor(abs / 3600);
  const m = String(Math.floor((abs % 3600) / 60)).padStart(2, "0");
  const s = String(abs % 60).padStart(2, "0");
  return (neg ? "-" : "") + (h > 0 ? `${h}:${m}:${s}` : `${m}:${s}`);
}

function parseDurationInput(raw) {
  const s = (raw || "").trim().toLowerCase().replace(/：/g, ":");
  if (/^\d+(?::[0-5]?\d){1,2}$/.test(s)) {
    return s.split(":").reduce((sum, part) => sum * 60 + Number(part), 0);
  }
  const unit = s.match(/^(\d+(?:\.\d+)?)\s*(min|m|分钟|分|s|秒)?$/);
  return unit ? Math.round(Number(unit[1]) * (["s", "秒"].includes(unit[2]) ? 1 : 60)) : null;
}

function updateTimerDisplay() {
  const el = document.getElementById("prTimer");
  const elapsed = Math.floor((elapsedMs + (timerRunning ? performance.now() - startedAt : 0)) / 1000);
  const disp = timerCountdown ? targetSec - elapsed : elapsed;
  el.textContent = fmtTime(disp);
  el.classList.toggle("over", timerCountdown && disp < 0);
  el.classList.toggle("editable", timerCountdown);
  el.title = timerCountdown ? "点击修改倒计时时长，保留已用时间" : "正计时";
  document.getElementById("prTimerEdit").style.display = timerCountdown ? "inline-flex" : "none";
  document.getElementById("prTimerMode").textContent = timerCountdown ? "切换正计时" : "切换倒计时";
}

function openTimerEditor() {
  if (!timerCountdown) return;
  const el = document.getElementById("prTimer");
  const inp = document.getElementById("prTimerInput");
  if (!el || !inp || inp.style.display === "inline-block") return;
  el.style.display = "none";
  inp.style.display = "inline-block";
  inp.value = fmtTime(targetSec);
  inp.focus();
  inp.select();
}

function closeTimerEditor(apply) {
  const el = document.getElementById("prTimer");
  const inp = document.getElementById("prTimerInput");
  if (!el || !inp || inp.style.display !== "inline-block") return;
  const raw = inp.value;
  inp.style.display = "none";
  el.style.display = "";
  if (apply) {
    const parsed = parseDurationInput(raw);
    if (parsed !== null && parsed >= 10 && parsed <= 35999) {
      targetSec = parsed;
      try { localStorage.setItem(TIMER_PREF_KEY, String(targetSec)); } catch (_) {}
      updateTimerDisplay();
      showToast(`倒计时已设为 ${fmtTime(targetSec)}`);
    } else {
      showToast("请输入有效时长（如 10 或 08:30）");
    }
  }
}

// ── 按钮绑定 ──
document.getElementById("btnPrev").onclick = () => goTo(curIdx - 1);
document.getElementById("btnNext").onclick = () => goTo(curIdx + 1);
document.getElementById("hudPg").onclick = (e) => { e.stopPropagation(); openInlinePageJump(e.currentTarget); };
document.getElementById("btnPresenter").onclick = () => openPresenterWindow();
document.getElementById("btnLaser").onclick = () => setActiveTool("laser");
document.getElementById("btnPen").onclick = () => setActiveTool("pen");
document.getElementById("btnHighlight").onclick = () => setActiveTool("highlighter");
document.getElementById("btnRect").onclick = () => setActiveTool("rect");
document.getElementById("btnUndoInk").onclick = () => undoCurrentInk();
document.getElementById("btnClearInk").onclick = () => clearCurrentInk();
document.getElementById("btnFS").onclick = () => toggleFullscreen();

// 演讲者视图控件绑定
document.getElementById("prPrev").onclick = () => goTo(curIdx - 1);
document.getElementById("prNext").onclick = () => goTo(curIdx + 1);
document.getElementById("prPg").onclick = (e) => { e.stopPropagation(); openInlinePageJump(e.currentTarget); };
document.getElementById("prNextCard").onclick = () => {
  if (curIdx + 1 < SLIDES.length) goTo(curIdx + 1);
};
document.getElementById("prToolNone").onclick = () => setActiveTool("none");
document.getElementById("prToolLaser").onclick = () => setActiveTool("laser");
document.getElementById("prToolPen").onclick = () => setActiveTool("pen");
document.getElementById("prToolHighlight").onclick = () => setActiveTool("highlighter");
document.getElementById("prToolRect").onclick = () => setActiveTool("rect");
document.getElementById("prUndoInk").onclick = () => undoCurrentInk();
document.getElementById("prClearInk").onclick = () => clearCurrentInk();

document.getElementById("prFontMinus").onclick = () => {
  notesFontSize = Math.max(13, notesFontSize - 2);
  document.getElementById("prNotesText").style.fontSize = notesFontSize + "px";
};
document.getElementById("prFontPlus").onclick = () => {
  notesFontSize = Math.min(28, notesFontSize + 2);
  document.getElementById("prNotesText").style.fontSize = notesFontSize + "px";
};

document.getElementById("prTimer").onclick = () => openTimerEditor();
document.getElementById("prTimerEdit").onclick = () => openTimerEditor();
const prTimerInput = document.getElementById("prTimerInput");
prTimerInput.addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "Enter") { e.preventDefault(); closeTimerEditor(true); }
  else if (e.key === "Escape") { e.preventDefault(); closeTimerEditor(false); }
});
prTimerInput.addEventListener("blur", () => closeTimerEditor(true));

document.getElementById("prTimerToggle").onclick = () => {
  if (timerRunning) elapsedMs += performance.now() - startedAt;
  else startedAt = performance.now();
  timerRunning = !timerRunning;
  document.getElementById("prTimerToggle").textContent = timerRunning ? "暂停计时" : "继续计时";
  updateTimerDisplay();
};
document.getElementById("prTimerMode").onclick = () => {
  closeTimerEditor(false);
  timerCountdown = !timerCountdown;
  updateTimerDisplay();
};
document.getElementById("prTimerReset").onclick = () => {
  closeTimerEditor(false);
  elapsedMs = 0;
  timerRunning = false;
  document.getElementById("prTimerToggle").textContent = "开始计时";
  updateTimerDisplay();
};

if (isPresenter) setInterval(() => {
  if (timerRunning) updateTimerDisplay();
  const now = new Date();
  document.getElementById("prClock").textContent = now.toTimeString().slice(0, 8);
}, 250);

// 观众屏 HUD 自动显隐
window.addEventListener("mousemove", () => {
  if (isPresenter) return;
  document.body.classList.add("hud-show");
  clearTimeout(hudTimer);
  hudTimer = setTimeout(() => document.body.classList.remove("hud-show"), 2600);
});

window.addEventListener("resize", () => {
  if (isPresenter) fitPresenterStages();
  else fitMainStage();
});

// ── 初始化挂载 ──
if (isPresenter) {
  document.body.classList.add("presenter-mode");
  document.title = "演讲者视图 · " + (DECK_DATA.title || "");
  bindStageInteractions(document.getElementById("prCurScale"), document.getElementById("prInkCanvas"));
  updateTimerDisplay();
  renderPresenterView();
  setActiveTool("none", true);
  // 启动时主动向主屏拉取当前页与已画标注
  sendSync({ type: "sync-request-state" });
  const now = new Date();
  document.getElementById("prClock").textContent = now.toTimeString().slice(0, 8);
} else {
  bindStageInteractions(document.getElementById("deckFrame"), document.getElementById("inkCanvas"));
  renderMainSlide();
  setActiveTool("none", true);
}

/* xhs-research 只读页面助手（严禁包含任何点击、翻页、导航或网络请求） */
(() => {
  const VERSION = "2.2.0";
  const prev = window.__xhs && typeof window.__xhs === "object" ? window.__xhs : {};

  const state = {
    _lists: prev._lists instanceof Map ? prev._lists : new Map(),
    _wave: prev._wave instanceof Map ? prev._wave : new Map(),
    _emptyIds: prev._emptyIds instanceof Set ? prev._emptyIds : new Set(),
    _emptyStreak: typeof prev._emptyStreak === "number" ? prev._emptyStreak : 0,
    stop: prev._stop || null,
  };

  function getPinia() {
    try {
      const app = document.querySelector("#app")?.__vue_app__;
      return app?.config?.globalProperties?.$pinia || null;
    } catch {
      return null;
    }
  }

  function unwrapRef(v) {
    if (!v || typeof v !== "object") return v;
    if ("_rawValue" in v) return v._rawValue;
    if ("value" in v) return v.value;
    return v;
  }

  function toIsoOffset(ms, offsetMin = 480) {
    if (ms == null) return null;
    const n = Number(ms);
    if (!Number.isFinite(n) || n <= 0) return null;
    const norm = n < 1e12 ? n * 1000 : n;
    const shifted = new Date(norm + offsetMin * 60000);
    if (Number.isNaN(shifted.getTime())) return null;
    const sign = offsetMin >= 0 ? "+" : "-";
    const abs = Math.abs(offsetMin);
    const hh = String(Math.floor(abs / 60)).padStart(2, "0");
    const mm = String(abs % 60).padStart(2, "0");
    return shifted.toISOString().slice(0, 19) + sign + hh + ":" + mm;
  }

  function parseCount(val, zeroPlaceholder = false) {
    if (val == null) return null;
    if (typeof val === "number") return Number.isFinite(val) && val >= 0 ? Math.round(val) : null;
    const s = String(val).trim();
    if (!s) return null;
    if (["赞", "点赞", "收藏", "评论", "抢首评", "喜欢"].includes(s)) {
      return zeroPlaceholder ? 0 : null;
    }
    const clean = s.replace(/,/g, "").replace(/\+$/, "");
    const mWan = clean.match(/^(\d+(?:\.\d+)?)\s*[万wW]$/);
    if (mWan) return Math.round(parseFloat(mWan[1]) * 10000);
    const mK = clean.match(/^(\d+(?:\.\d+)?)\s*[千kK]$/);
    if (mK) return Math.round(parseFloat(mK[1]) * 1000);
    if (/^\d+$/.test(clean)) return parseInt(clean, 10);
    return null;
  }

  function cleanText(s) {
    return String(s || "").replace(/[\u2028\u2029]/g, "\n");
  }

  function isVisible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const st = window.getComputedStyle(el);
    return st.display !== "none" && st.visibility !== "hidden" && st.opacity !== "0";
  }

  function selectorOf(el) {
    if (!el || el === document.body || el === document.documentElement) return null;
    if (el.id) return `#${el.id}`;
    const cls = typeof el.className === "string"
      ? el.className.split(/\s+/).filter((c) => c && /^[a-zA-Z0-9_-]+$/.test(c))
      : [];
    for (const c of cls) {
      try {
        if (document.querySelectorAll(`.${c}`).length === 1) return `.${c}`;
      } catch {}
    }
    if (cls.length) return `${el.tagName.toLowerCase()}.${cls.slice(0, 2).join(".")}`;
    return null;
  }

  function isScrollableEl(el) {
    if (!el || el === document.body || el === document.documentElement) return false;
    if (el.scrollHeight <= el.clientHeight + 80 || el.clientHeight < 240) return false;
    const oy = window.getComputedStyle(el).overflowY;
    return oy === "auto" || oy === "scroll" || oy === "overlay";
  }

  function findScrollContainer() {
    const candidates = [
      ".search-layout-wrapper",
      ".ai-feeds-page",
      "#exploreFeeds",
      ".feeds-page",
      ".search-layout",
      "main",
    ];
    for (const sel of candidates) {
      const el = document.querySelector(sel);
      if (isScrollableEl(el)) return sel;
    }
    // 动态向上查找卡片祖先里的独立滚动容器，防止页面改版改类名后误判 atBottom
    let cur = document.querySelector("section.note-item")?.parentElement || null;
    while (cur && cur !== document.body && cur !== document.documentElement) {
      if (isScrollableEl(cur)) {
        const dynSel = selectorOf(cur);
        if (dynSel) return dynSel;
      }
      cur = cur.parentElement;
    }
    return null;
  }

  function findSearchInput() {
    const candidates = [
      "#search-input-ai",
      "#search-input-in-feeds",
      "#search-input",
      "textarea[placeholder*='搜索']",
      "input[type='search']",
      "input[placeholder*='搜索']",
    ];
    for (const sel of candidates) {
      const el = document.querySelector(sel);
      if (el && isVisible(el)) return sel;
    }
    return null;
  }

  function findFilterBtn() {
    const candidates = [".filter", ".filter-box", "[class*='filter-btn']"];
    for (const sel of candidates) {
      const el = document.querySelector(sel);
      if (el && isVisible(el)) return sel;
    }
    return null;
  }

  function stop(reason) {
    state.stop ||= Object.freeze({ ok: false, blocked: true, circuitBreak: true, reason, url: location.pathname });
    return state.stop;
  }

  function checkBlocked() {
    if (state.stop) return state.stop;
    if (state._emptyStreak >= 2) return stop("consecutive_empty");
    const detected = detectBlock();
    return detected.blocked ? stop(detected.reason) : detected;
  }

  function detectBlock() {
    const path = location.pathname || "";
    // 状态摘要仅返回路径，不带查询参数或签名。
    const url = path;
    if (/\/404(?:\/|$|\?)|\/404\/sec_|\/captcha|\/website-login\/captcha/i.test(path) || /error_code=300031/i.test(location.href)) {
      return { blocked: true, reason: "redirect_404_or_captcha", url };
    }
    const loginModal = document.querySelector(".login-container, .login-modal, [class*='login-dialog']");
    if (loginModal && isVisible(loginModal) && /扫码登录|手机号登录|登录小红书/.test(loginModal.innerText || "")) {
      return { blocked: true, reason: "login_required", url };
    }

    const hasFeed = document.querySelectorAll("section.note-item").length > 0;
    const hasDetailContent = Boolean(
      (document.querySelector("#detail-title")?.innerText || "").trim() ||
      (document.querySelector("#detail-desc")?.innerText || "").trim()
    );

    // 1) 显式系统提示/验证弹窗/错误页容器（避免把讨论风控主题的正常笔记正文误判为拦截）
    const sysNodes = document.querySelectorAll(
      ".reds-toast, [class*='toast'], [class*='captcha'], .error-page, .not-found, .access-wrapper, [class*='verify-modal'], [class*='security-modal']"
    );
    const sysText = Array.from(sysNodes)
      .filter((el) => isVisible(el))
      .map((el) => el.innerText || "")
      .join("\n")
      .slice(0, 3000);

    // 自动化警告只匹配系统提示，避免把同题笔记正文当成平台通知。
    if (/(?:检测到|发现|疑似|禁止|限制).{0,30}(?:自动化操作|自动化访问|机器操作|自动化工具)/.test(sysText)) {
      return { blocked: true, reason: "automation_warning", url };
    }
    const sysRules = [
      ["300031", "error_300031"],
      ["当前笔记暂时无法浏览", "note_unavailable"],
      ["滑动完成拼图", "slider_captcha"],
      ["请完成安全验证", "security_captcha"],
      ["安全验证", "security_captcha"],
      ["访问频繁", "rate_limited"],
      ["访问过于频繁", "rate_limited"],
      ["操作过于频繁", "rate_limited"],
      ["异常访问", "abnormal_access"],
      ["访问异常", "abnormal_access"],
    ];
    for (const [needle, code] of sysRules) {
      if (sysText.includes(needle)) {
        return { blocked: true, reason: code, url };
      }
    }

    // 2) 详情弹窗打开但无正文，且弹窗内提示无法浏览
    const modal = document.querySelector("#noteContainer, .note-detail-mask");
    if (modal && !hasDetailContent) {
      const mTxt = (modal.innerText || "").slice(0, 2000);
      if (mTxt.includes("当前笔记暂时无法浏览")) {
        return { blocked: true, reason: "note_unavailable", url };
      }
      if (mTxt.includes("300031")) {
        return { blocked: true, reason: "error_300031", url };
      }
    }

    // 3) 整页拦截/空白异常页（页面既无列表卡片也无详情正文时扫描 body 文本）
    if (!hasFeed && !hasDetailContent) {
      const bodyTxt = (document.body?.innerText || "").slice(0, 4000);
      for (const [needle, code] of sysRules) {
        if (bodyTxt.includes(needle)) {
          return { blocked: true, reason: code, url };
        }
      }
    }
    return { blocked: false, reason: null, url };
  }

  function getUserInfo() {
    let nickname = "";
    let loggedIn = false;
    try {
      const pinia = getPinia();
      const uStore = pinia?._s?.get("user");
      const u1 = unwrapRef(uStore?.userInfo) || unwrapRef(window.__INITIAL_STATE__?.user?.userInfo);
      if (u1 && (u1.nickname || u1.userId || u1.redId)) {
        nickname = String(u1.nickname || "").trim();
        loggedIn = Boolean(u1.userId || u1.redId || nickname);
      }
    } catch {}
    if (!nickname) {
      const el = document.querySelector(".side-bar a[href*='/user/profile/'] .channel, .user .channel, .side-bar .user-name");
      const t = (el?.innerText || "").trim();
      if (t && t !== "我" && t !== "登录") nickname = t;
    }
    if (!loggedIn) {
      const hasProfileLink = Boolean(document.querySelector(".side-bar a[href*='/user/profile/']"));
      const loginBtn = document.querySelector(".side-bar .login-btn, button.login-btn");
      loggedIn = hasProfileLink && !(loginBtn && isVisible(loginBtn));
    }
    return { loggedIn, nickname };
  }

  function getSearchFeeds() {
    try {
      const pinia = getPinia();
      const sStore = pinia?._s?.get("search");
      const f1 = unwrapRef(sStore?.feeds);
      if (Array.isArray(f1) && f1.length) return f1;
    } catch {}
    try {
      const f2 = unwrapRef(window.__INITIAL_STATE__?.search?.feeds);
      if (Array.isArray(f2) && f2.length) return f2;
    } catch {}
    return [];
  }

  function getNoteFromStore(id) {
    if (!id) return null;
    try {
      const pinia = getPinia();
      const nStore = pinia?._s?.get("note");
      const map1 = unwrapRef(nStore?.noteDetailMap);
      if (map1 && map1[id]?.note) return map1[id].note;
    } catch {}
    try {
      const map2 = unwrapRef(window.__INITIAL_STATE__?.note?.noteDetailMap);
      if (map2 && map2[id]?.note) return map2[id].note;
    } catch {}
    return null;
  }

  function status() {
    const blk = checkBlocked();
    if (blk.blocked) {
      return {
        ...blk, version: VERSION, blockedReason: blk.reason, emptyStreak: state._emptyStreak,
        bufferedLists: state._lists.size, bufferedWave: state._wave.size,
      };
    }
    const user = getUserInfo();
    const feeds = getSearchFeeds();
    return {
      ok: !blk.blocked,
      version: VERSION,
      loggedIn: user.loggedIn,
      nickname: user.nickname,
      url: blk.url,
      blocked: blk.blocked,
      blockedReason: blk.reason,
      feedCount: feeds.length,
      domCardCount: document.querySelectorAll("section.note-item").length,
      bufferedLists: state._lists.size,
      bufferedWave: state._wave.size,
      emptyStreak: state._emptyStreak,
      ui: {
        searchInput: findSearchInput(),
        filterBtn: findFilterBtn(),
        scrollContainer: findScrollContainer(),
      },
    };
  }

  function uiSortHints() {
    const blk = checkBlocked();
    if (blk.blocked) return blk;
    const keywords = ["综合", "最新", "最多点赞", "最多评论", "最多收藏", "图文", "视频", "一天内", "一周内", "半年内", "不限"];
    const out = [];
    const seen = new Set();
    const panelTags = Array.from(document.querySelectorAll(".filter-panel .tags"));
    const els = panelTags.length ? panelTags : Array.from(document.querySelectorAll("div, span, li, button, a"));
    for (const el of els) {
      if (!panelTags.length && el.children.length > 1) continue;
      if (!isVisible(el)) continue;
      const t = (el.innerText || "").split("\n")[0].trim();
      if (!t || t.length > 10 || !keywords.includes(t)) continue;
      const r = el.getBoundingClientRect();
      const cx = Math.round(r.left + r.width / 2);
      const cy = Math.round(r.top + r.height / 2);
      const key = `${t}@${Math.round(cx / 40)},${Math.round(cy / 30)}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        text: t,
        x: cx,
        y: cy,
        active: /active|selected|checked/i.test(el.className || ""),
      });
    }
    return { filterBtn: findFilterBtn(), searchInput: findSearchInput(), scrollContainer: findScrollContainer(), options: out };
  }

  function scanList(queryLabel = "") {
    const blk = checkBlocked();
    if (blk.blocked) return blk;
    const items = [];
    const feeds = getSearchFeeds();
    for (const f of feeds) {
      if (!f || !f.id || !/^[a-f0-9]{24}$/i.test(String(f.id))) continue;
      const nc = f.noteCard || f.note_card;
      if (!nc) continue;
      const tag = (nc.cornerTagInfo || []).find((t) => t && t.type === "publish_time");
      items.push({
        id: String(f.id),
        title: String(nc.displayTitle || nc.title || "").trim(),
        author: String(nc.user?.nickname || nc.user?.nickName || "").trim(),
        likes: String(nc.interactInfo?.likedCount ?? ""),
        time: String(tag?.text || "").trim(),
        video: nc.type === "video",
        query: queryLabel,
      });
    }
    if (!items.length) {
      for (const el of document.querySelectorAll("section.note-item")) {
        const a = el.querySelector("a.cover, a[href*='/search_result/'], a[href*='/explore/']");
        const href = a ? a.getAttribute("href") || "" : "";
        const m = href.match(/\/(?:search_result|explore)\/([a-f0-9]{24})/i);
        if (!m) continue;
        items.push({
          id: m[1],
          title: (el.querySelector(".title, a.title span, .footer .title")?.innerText || "").trim(),
          author: (el.querySelector(".author .name, .author-wrapper .name")?.innerText || "").trim(),
          likes: (el.querySelector(".like-wrapper .count, .count")?.innerText || "").trim(),
          time: (el.querySelector(".author .time, .time")?.innerText || "").trim(),
          video: Boolean(el.querySelector(".play-icon, [class*='play-icon'], svg[class*='play']")),
          query: queryLabel,
        });
      }
    }
    let added = 0;
    for (const it of items) {
      const prevItem = state._lists.get(it.id);
      if (!prevItem) {
        state._lists.set(it.id, {
          id: it.id,
          title: it.title,
          author: it.author,
          likes: it.likes,
          time: it.time,
          video: it.video,
          queries: queryLabel ? [queryLabel] : [],
        });
        added++;
      } else {
        if (queryLabel && !prevItem.queries.includes(queryLabel)) prevItem.queries.push(queryLabel);
        const oldL = parseCount(prevItem.likes, true);
        const newL = parseCount(it.likes, true);
        if (newL !== null && (oldL === null || newL > oldL)) prevItem.likes = it.likes;
        if (!prevItem.title && it.title) prevItem.title = it.title;
        if (!prevItem.time && it.time) prevItem.time = it.time;
      }
    }
    return {
      ok: true,
      blocked: false,
      query: queryLabel,
      seen: items.length,
      added,
      totalBuffered: state._lists.size,
    };
  }

  function chunkMap(mapObj, kind, fieldName, clearAfter, maxBytes) {
    const entries = Array.from(mapObj.entries());
    const batch = [];
    const poppedKeys = [];
    let approx = 128;
    for (const [k, v] of entries) {
      const s = JSON.stringify(v);
      const bLen = new TextEncoder().encode(s).length + 2;
      if (batch.length > 0 && approx + bLen > maxBytes) break;
      batch.push(v);
      poppedKeys.push(k);
      approx += bLen;
    }
    if (clearAfter) {
      for (const k of poppedKeys) mapObj.delete(k);
    }
    return {
      kind,
      ...(state.stop ? { stop_reason: state.stop.reason } : {}),
      count: batch.length,
      remaining: clearAfter ? mapObj.size : entries.length - batch.length,
      [fieldName]: batch,
    };
  }

  function dumpLists(clearAfter = false, maxBytes = 45000) {
    return chunkMap(state._lists, "xhs_lists", "items", clearAfter, maxBytes);
  }

  // 仅返回已加载且完整位于当前视口内的图像区域。截图由宿主完成。
  function coverRect(img) {
    if (!img?.complete || !img.naturalWidth || !isVisible(img)) return null;
    const { left, top, right, bottom } = img.getBoundingClientRect();
    const { innerWidth: viewportWidth, innerHeight: viewportHeight } = window;
    if (left < 0 || top < 0 || right > viewportWidth || bottom > viewportHeight) return null;
    const x = Math.ceil(left), y = Math.ceil(top);
    const width = Math.floor(right) - x, height = Math.floor(bottom) - y;
    if (width < 80 || height < 80) return null;
    return { x, y, width, height, viewportWidth, viewportHeight };
  }

  function visibleTargets(wantedIds) {
    const blk = checkBlocked();
    if (blk.blocked) return blk;
    const want = new Set(Array.isArray(wantedIds) ? wantedIds : []);
    const found = [];
    const seen = new Set();
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    for (const el of document.querySelectorAll("section.note-item")) {
      const links = Array.from(el.querySelectorAll("a[href*='/search_result/'], a[href*='/explore/']"));
      let id = null;
      let hrefCover = null;
      let visibleLink = null;
      for (const lk of links) {
        const href = lk.getAttribute("href") || "";
        const m = href.match(/\/(?:search_result|explore)\/([a-f0-9]{24})/i);
        if (!m) continue;
        if (!id) id = m[1];
        const r = lk.getBoundingClientRect();
        if (r.width >= 10 && r.height >= 10) {
          if (lk.classList.contains("cover")) hrefCover = lk;
          if (!visibleLink) visibleLink = lk;
        }
      }
      if (!id || !want.has(id) || seen.has(id) || state._wave.has(id) || state._emptyIds.has(id)) continue;
      const coverEl = el.querySelector("a.cover");
      const targetEl = hrefCover || (coverEl && coverEl.getBoundingClientRect().width >= 10 ? coverEl : visibleLink);
      if (!targetEl) continue;
      const r = targetEl.getBoundingClientRect();
      if (r.width < 10 || r.height < 10) continue;
      seen.add(id);
      let sel;
      if (hrefCover) {
        sel = `a.cover[href*="${id}"]`;
      } else if (targetEl === coverEl) {
        sel = `section.note-item:has(a[href*="${id}"]) a.cover`;
      } else {
        sel = `a[href*="${id}"]`;
      }
      found.push({
        id,
        sel,
        y: Math.round(r.top),
        coverRect: coverRect((hrefCover || coverEl)?.querySelector("img")),
        inView: r.bottom > 40 && r.top < vh - 40 && r.right > 0 && r.left < vw,
      });
    }
    found.sort((p, q) => p.y - q.y);
    const scSel = findScrollContainer();
    const sc = scSel ? document.querySelector(scSel) : document.scrollingElement;
    return {
      ok: true,
      blocked: false,
      count: found.length,
      inViewCount: found.filter((t) => t.inView).length,
      targets: found,
      scroll: {
        container: scSel,
        top: Math.round(sc?.scrollTop || 0),
        height: Math.round(sc?.scrollHeight || 0),
        clientHeight: Math.round(sc?.clientHeight || vh),
        atBottom: sc ? sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 120 : false,
      },
    };
  }

  async function grab(expectedId = null, opts = {}) {
    const tStart = Date.now();
    const waitMs = typeof opts.waitMs === "number" ? opts.waitMs : 3500;
    const minDwellMs = typeof opts.minDwellMs === "number" ? opts.minDwellMs : 1800 + Math.floor(Math.random() * 1400);
    const withComments = Boolean(opts.comments);
    const offsetMin = typeof opts.tzOffsetMin === "number" ? opts.tzOffsetMin : 480;
    const deadline = tStart + waitMs;

    let id = null;
    let note = null;
    let detailReadyAt = 0;
    while (true) {
      const blk = checkBlocked();
      if (blk.blocked) return blk;
      const m = location.pathname.match(/^\/(?:explore|search_result|discovery\/item)\/([a-f0-9]{24})\/?$/i);
      const curId = m ? m[1] : null;
      const idOk = !expectedId || curId === expectedId;
      if (curId && idOk) {
        id = curId;
        const n = getNoteFromStore(id);
        const detailComplete = Boolean(n && n.time && (n.type === "video" || typeof n.desc === "string"));
        if (detailComplete) {
          note = n;
          if (!withComments || n.type === "video") break;
          const commentCount = parseCount(n.interactInfo?.commentCount) ?? 0;
          if (commentCount <= 0 || document.querySelector(".comment-item")) break;
          if (!detailReadyAt) detailReadyAt = Date.now();
          if (Date.now() - detailReadyAt >= 600) break;
        }
      }
      if (Date.now() >= deadline) {
        id = idOk ? curId : null;
        note = getNoteFromStore(id);
        break;
      }
      await new Promise((r) => setTimeout(r, 150));
    }

    const modal = document.querySelector("#noteContainer, .note-detail-mask");
    const root = modal || document;
    const domTitle = (root.querySelector("#detail-title")?.innerText || "").trim();
    const domDesc = (root.querySelector("#detail-desc .note-text, #detail-desc")?.innerText || "").trim();
    if (!id || (!note?.time && !domTitle && !domDesc && !modal?.querySelector(".engage-bar-style"))) {
      state._emptyStreak += 1;
      if (expectedId || id) state._emptyIds.add(expectedId || id);
      return {
        ...(state._emptyStreak >= 2 ? stop("consecutive_empty") : { ok: false, blocked: false, circuitBreak: false }),
        empty: true,
        id: expectedId || id,
        emptyStreak: state._emptyStreak,
        url: location.pathname,
      };
    }

    state._emptyStreak = 0;
    const ii = note?.interactInfo;
    const readMetric = (piniaKey, domSel) => {
      if (ii && piniaKey in ii && ii[piniaKey] !== undefined && ii[piniaKey] !== null) {
        const v = parseCount(ii[piniaKey], true);
        if (v !== null) return v;
      }
      const el = root.querySelector(domSel);
      if (el) return parseCount(el.innerText, true);
      return null;
    };
    const likes = readMetric("likedCount", ".engage-bar-style .like-wrapper .count");
    const saves = readMetric("collectedCount", ".engage-bar-style .collect-wrapper .count");
    const replies = readMetric("commentCount", ".engage-bar-style .chat-wrapper .count");

    const video = note?.type === "video" || Boolean(root.querySelector("video"));
    const domTags = Array.from(
      root.querySelectorAll("#detail-desc a.tag, a#hash-tag, .note-scroller a[href*='/search_result']")
    )
      .map((a) => (a.textContent || "").trim())
      .filter((t) => t.startsWith("#") && t.length > 1);
    const storeTags = Array.isArray(note?.tagList)
      ? note.tagList.map((t) => "#" + String(t?.name || "").trim()).filter((t) => t.length > 1)
      : [];
    const tags = Array.from(new Set(domTags.length ? domTags : storeTags));

    const imgList = Array.isArray(note?.imageList) ? note.imageList : [];

    let comments = "";
    if (withComments && !video) {
      const cList = Array.from(
        new Set(
          Array.from(root.querySelectorAll(".comment-item .content .note-text"))
            .map((el) => cleanText(el.innerText).trim().replace(/\s+/g, " ").slice(0, 120))
            .filter(Boolean)
        )
      ).slice(0, 5);
      comments = cList.join(" | ").slice(0, 500);
    }

    const title = cleanText(note?.title || domTitle).replace(/\s+/g, " ").trim();
    const author = cleanText(
      note?.user?.nickname || root.querySelector(".author-wrapper .username")?.innerText || ""
    ).trim();
    const dateText = cleanText(root.querySelector(".bottom-container .date, .note-scroller .date, .date")?.innerText).trim();
    const publishedAt = toIsoOffset(note?.time, offsetMin);
    const lastUpdateAt = toIsoOffset(note?.lastUpdateTime, offsetMin);
    const collectedAt = toIsoOffset(Date.now(), offsetMin);

    const rec = {
      id,
      author,
      title,
      date: dateText,
      published_at: publishedAt,
      last_update_at: lastUpdateAt,
      stats: [likes, saves, replies],
      video,
      image_count: imgList.length || null,
      collected_at: collectedAt,
    };
    const page = new URL(location.href);
    if (page.searchParams.get("xsec_token")?.trim()) rec.note_url = location.href;
    if (!video) {
      const rawBody = cleanText(note?.desc || domDesc)
        .replace(/#[^#\n]+\[话题\]#/g, "")
        .replace(/[ \t]+\n/g, "\n")
        .trim();
      rec.body = rawBody.slice(0, 2000);
      rec.tags = tags;
      if (comments) rec.comments = comments;
    }

    state._wave.set(id, rec);
    const remDwell = minDwellMs - (Date.now() - tStart);
    if (remDwell > 0) {
      await new Promise((r) => setTimeout(r, remDwell));
    }
    const blk = checkBlocked();
    if (blk.blocked) return blk;
    const firstImage = !video && modal && page.pathname === location.pathname
      ? modal.querySelector('.swiper-slide-active[data-swiper-slide-index="0"] img')
      : null;
    return {
      ok: true,
      blocked: false,
      empty: false,
      circuitBreak: false,
      n: state._wave.size,
      coverRect: coverRect(firstImage),
      id,
      video,
      title: title.slice(0, 20),
      stats: rec.stats,
      pub: publishedAt ? publishedAt.slice(5, 16).replace("T", " ") : dateText.slice(0, 16),
      tags: video ? 0 : tags.length,
    };
  }

  function dumpWave(clearAfter = true, maxBytes = 45000) {
    const chunk = chunkMap(state._wave, "xhs_wave", "notes", clearAfter, maxBytes);
    if (state._emptyIds.size) chunk.empty_ids = Array.from(state._emptyIds);
    return chunk;
  }

  function clearWave(ids = null) {
    if (!ids) {
      state._wave.clear();
      return { remaining: 0 };
    }
    for (const id of ids) state._wave.delete(id);
    return { remaining: state._wave.size };
  }

  window.__xhs = {
    version: VERSION,
    _lists: state._lists,
    _wave: state._wave,
    _emptyIds: state._emptyIds,
    get _emptyStreak() {
      return state._emptyStreak;
    },
    get _stop() {
      return state.stop;
    },
    checkBlocked,
    status,
    uiSortHints,
    scanList,
    dumpLists,
    visibleTargets,
    grab,
    dumpWave,
    clearWave,
  };
  return status();
})();

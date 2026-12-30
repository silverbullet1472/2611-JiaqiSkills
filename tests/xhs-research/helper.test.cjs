const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const src = readFileSync(join(__dirname, "../../xhs-research/scripts/xhs_helper.js"), "utf8");
const id = "123456781234567812345678";

function page() {
  const location = { pathname: "/explore/" + id, href: "https://example.test/explore/" + id + "?xsec_token=example" };
  const img = {
    complete: true, naturalWidth: 600,
    getBoundingClientRect: () => ({ left: 20, top: 30, right: 220, bottom: 330, width: 200, height: 300 }),
  };
  const link = {
    getAttribute: () => "/explore/" + id, classList: { contains: () => true },
    getBoundingClientRect: img.getBoundingClientRect, querySelector: () => img,
  };
  const card = { querySelector: () => link, querySelectorAll: () => [link] };
  const modal = {
    querySelector: (s) => s.includes('data-swiper-slide-index="0"') ? img : null,
    querySelectorAll: () => [],
  };
  const document = {
    querySelector: (s) => s.startsWith("#noteContainer") ? modal : null,
    querySelectorAll: (s) => s === "section.note-item" ? [card] : [],
  };
  const note = { time: 1700000000000, desc: "正文", imageList: [{ url: "https://example.test/image" }] };
  const window = {
    __INITIAL_STATE__: {
      note: { noteDetailMap: { [id]: { note } } },
      search: { feeds: [{ id, noteCard: { title: "标题" } }] },
    },
    innerWidth: 1000, innerHeight: 600, getComputedStyle: () => ({}),
  };
  const ctx = vm.createContext({ document, window, location, URL, TextEncoder, setTimeout });
  const load = () => vm.runInContext(src, ctx);
  load();
  return { helper: window.__xhs, img, location, window, document, load };
}

test("列表与详情提供可见首图区域，排除批内已采项，不导出图片地址", async () => {
  const { helper, img } = page();
  const rect = helper.visibleTargets([id]).targets[0].coverRect;
  assert.deepEqual({ ...rect }, { x: 20, y: 30, width: 200, height: 300, viewportWidth: 1000, viewportHeight: 600 });
  img.complete = false;
  assert.equal(helper.visibleTargets([id]).targets[0].coverRect, null);
  img.complete = true;
  const r = await helper.grab(id, { minDwellMs: 0 });
  assert.deepEqual(r.coverRect, rect);
  assert.equal(helper.visibleTargets([id]).count, 0);
  const rec = helper.dumpWave().notes[0];
  assert.equal("cover_url" in rec, false);
  assert.equal(rec.image_count, 1);
  assert.ok(rec.note_url.endsWith("?xsec_token=example"));
});

test("停留期间出现异常后锁定，重复加载仍可导出缓存", async () => {
  const { helper, location, load, window } = page();
  helper.scanList("测试");
  const pending = helper.grab(id, { minDwellMs: 50 });
  location.pathname = "/404/sec_test";
  assert.equal((await pending).circuitBreak, true);
  location.pathname = "/";
  assert.equal(load().blocked, true);
  const h = window.__xhs;
  for (const r of [h.status(), h.checkBlocked(), h.scanList(), h.visibleTargets([id]), await h.grab(id)]) {
    assert.equal(r.circuitBreak, true);
    assert.equal(r.reason, "redirect_404_or_captcha");
    assert.equal(r.url, "/404/sec_test");
  }
  for (const chunk of [h.dumpWave(), h.dumpLists()]) {
    assert.equal(chunk.count, 1);
    assert.equal(chunk.stop_reason, "redirect_404_or_captcha");
  }
});

test("一次空载后可继续，连续两次锁定", async () => {
  const { helper, location } = page();
  location.pathname = "/";
  assert.equal((await helper.grab(id, { waitMs: 0 })).circuitBreak, false);
  assert.equal(helper.visibleTargets([id]).count, 0);
  assert.deepEqual([...helper.dumpWave().empty_ids], [id]);
  assert.equal((await helper.grab("a".repeat(24), { waitMs: 0 })).reason, "consecutive_empty");
  assert.equal(helper.status().circuitBreak, true);
  assert.equal(helper.visibleTargets([id]).blocked, true);
});

test("系统自动化警告停止采集，普通正文不触发", () => {
  const { helper, document, img } = page();
  const message = "检测到 AI 自动化操作";
  document.body = { innerText: message };
  assert.equal(helper.checkBlocked().blocked, false);
  document.querySelectorAll = (s) => s.includes(".reds-toast") ? [{ ...img, innerText: message }] : [];
  assert.equal(helper.checkBlocked().reason, "automation_warning");
  assert.equal(helper.dumpWave().stop_reason, "automation_warning");
});

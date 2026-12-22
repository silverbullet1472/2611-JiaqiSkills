# 小红书线上采集高效执行手册

用 `scripts/xhs_helper.js` 读取已打开的页面，用 `scripts/collect.py` 在本地筛选、保存样本和生成拼版。60 篇（30+30）的目标用时为 15 分钟，实际耗时取决于页面加载、工具往返、服务响应和分析工作量。计时时分别记录预检、检索、详情与首图、分析交付四段用时，单列等待用户确认的时间。不得为赶时间跳过检查或并发访问。

## 一、按工具能力安排采集

默认由当前会话依次完成四个阶段。采集时只看必要的摘要，完成后再集中审阅样本和首图。无需切换提供商、模型或服务档位。

- **浏览器与本地处理**。确认能在同一可见、已登录的浏览器中操作页面，读取原始发布时间，并将结果传给本地脚本。下文的工具参数只示意操作含义，按宿主实际接口调用。若无法运行页面助手，可用获准的只读工具获取同等字段。缺少必要能力时，优先分析已有存档，说明缺失字段和受影响的结论。
- **有依赖的动作必须顺序完成**。点开目标 → 等待 `grab(id)` 返回并检查异常 → 关窗并确认已回到列表。若宿主提供工具编排能力，可在宿主侧逐步等待真实浏览器操作完成（例如用 `await`），按结果决定是否继续。同一次调用可依次处理多篇，每篇仍须检查停止条件并遵守节拍和批次上限。若只能发出独立工具调用，就收到上一步结果后再发下一步。仅把多个调用写在一起不能保证顺序。页面脚本只读，禁止在页面内驱动点击、关窗或翻页。
- **可选委派**。仅当用户和宿主允许、确实能减少等待，且单个子代理能复用已确认的浏览器通道、账号和输出目录时，才考虑委派阶段 1–2。无法确认这些条件时由当前会话继续。阶段 0 和 3 由当前会话完成。
- **标签页交接**。同一时间只由一个执行者操作一个采集页签。优先交接原页签。若页签无法共享，只能关闭本次自行创建的预检页，再由接手者在同一通道新建可见页并核对账号。账号不符立即停下。正常打开后用户切换面板导致的失焦不等于隐藏创建。完成或中止后关闭本次创建的页面，保留用户原有页面。

### 可选的采集委派模板

```text
你是 xhs-research 的单通道顺序采集执行器，只做 Phase 1 + Phase 2，不做内容分析和写报告。
- 技能目录：<SKILL_DIR>；输出目录：<OUT_DIR>；主题：<TOPIC>；时间窗口：近 <DAYS> 天；目标：<SIZE>+<SIZE>
- 检索词：<Q1, Q2...>；排除作者：<本人昵称>
- 复用已确认的 <浏览器通道> 和 <账号昵称>，核对账号后，独占一个正常可见的采集页签。禁止隐藏或无头模式。
  换词/排序/滚屏/点卡/按 Escape 关窗一律走真实浏览器交互；
  严禁裸跳 /explore/<id>、严禁 JS 内写 click/fetch/翻页循环、严禁并发；
  遇 /404、300031、当前笔记暂时无法浏览、验证码、登录失效、频繁/异常提示或连续 2 次空载/超时，立刻停止并把已缓存波次落盘返回。
- 执行流程：按 <SKILL_DIR>/references/collection-playbook.md 的 Phase 1 与 Phase 2 执行：
  一次注入 xhs_helper.js -> 多词 scanList + dumpLists -> collect.py rank -> 按每波 15–20 篇走「点卡 -> grab -> Escape」3 步循环 -> 每波 dumpWave + collect.py ingest + collect.py covers --min-wave-sec 15。
- 各步等待结果，检查异常后再继续。熔断时只保存已缓存数据，不再访问页面或下载首图。
- 优先用文件或管道传递导出结果，避免在聊天里转抄原始 JSON。
- 完成后关闭本次自行创建的页签，仅返回篇数（图文/视频）、精确发布时间篇数、首图成功/失败数、熔断原因和范围缺口。
```

---

## 二、Phase 0：通道预检与采前确认

1. 按 `SKILL.md` 选择一条已登录的可见浏览器通道（优先宿主自带/共享浏览器；不可用再退到本机日常浏览器附着通道；整轮固定不切换）。
2. 使用页面助手时，在小红书页面加载 `scripts/xhs_helper.js`（可用 `python "<SKILL_DIR>/scripts/collect.py" helper --compact` 取出），检查 `window.__xhs.status()` 返回的登录状态、异常提示与昵称。使用等效只读工具时做相同检查，后续按可用接口完成对应步骤。
3. 简短汇报浏览器通道、登录昵称或状态、采集方式、计划检索词和是否委派，等用户确认后再搜索。不输出 Cookie 或令牌。

---

## 三、Phase 1：多词检索与初筛

1. 在同一可见页签里，找到 `status().ui.searchInput` 指向的可见输入框，清空后输入检索词并按回车。结果加载后兼看「综合」和「最新」。可悬停 `.filter`，用 `window.__xhs.uiSortHints()` 定位排序项再真实点击。若换词后页面助手仍可用，直接复用。
2. 每个词/排序下，用真实滚屏下拉 2–5 屏（`deltaY` 约 `700–900`；若 `status().ui.scrollContainer` 或 `visibleTargets().scroll.container` 非空，如 `.search-layout-wrapper`，对该容器滚动；为 `null` 时滚整个页签），每次滚屏稳定后调用：
   ```js
   window.__xhs.scanList("<词>-<排序>")
   ```
   该函数只返回 1 行计数（如 `{seen: 22, added: 18, totalBuffered: 64}`），完整候选缓存在页面内存 `window.__xhs._lists`，几乎不占上下文。
3. 用 `window.__xhs.dumpLists(true)` 分块导出候选清单。默认每块约 45 KB，按宿主输出上限调整第二个参数。先确认能完整保存结果，`true` 会移除已导出的缓存。若 `remaining > 0`，继续导出。按导出顺序把各块一起交给 `rank`，以最后一块的剩余数为准。
   - 工具能自动保存输出时，直接传入文件路径。若支持管道，用 `-` 从标准输入读取。
   - 仅能返回内联结果时，优先用宿主的文件工具原样保存为临时 JSON。无法无损传递时说明限制，使用可用存档，避免手工重写正文或使用截断数据。
4. 运行粗排并生成队列，用 `--show-titles` 同时查看标题清单。
   ```bash
   python "<SKILL_DIR>/scripts/collect.py" rank <列表导出路径...> \
     --dir "<OUT_DIR>" --exclude-author "<本人昵称>" --days 30 --size 30 --show-titles
   ```
   - 脚本去重后排除本人、超窗及赞数未知的笔记，按估算日均赞粗排。先保留两端的目标篇数，再为每端各留最多 8 篇备用。输出 `.work/queue.json`（含按检索词分组的 `by_query` 与总 `pending_ids`）和 `.work/queue_preview.txt`。
   - 扫一眼标题清单：若有明显跑题/广告标题，用 `--exclude-ids "<id1,id2>"` 重跑 `rank` 即可剔除；若脚本提示有效可比候选不足 70 篇，可按弹性建议重跑 `--size 20` 或 `--size 15`。

---

## 四、Phase 2：分批采集详情

1. **按检索词顺序推进**。从当前检索词和排序开始，再依次切换到其他词。把队列中的 `pending_ids` 或上批结束后的 `remaining_ids` 传给 `visibleTargets`，一并处理当前页命中的其他词目标。
2. **定位当前屏幕目标**：每屏操作前调一次：
   ```js
   window.__xhs.visibleTargets(remainingIds)
   ```
   返回按纵坐标从上到下排好序的 `targets: [{id, sel, y, inView}]` 以及滚动条位置 `scroll.atBottom`。优先依次点击 `inView: true` 的卡片。
3. **单篇严格 3 步（严禁多余滚屏、DOM 探针或手工写 JSON）**：
   - **步骤 1（真实点击）**：对目标 `sel` 执行真实浏览器点击打开详情弹窗（点击超时设短，如 5 秒，避免虚拟列表卡片失效时白等 15 秒）。
   - **步骤 2（单次只读提取 + 熔断检查）**：
     ```js
     window.__xhs.grab("<id>", { comments: false })
     ```
     - 仅对**较高组前 5–8 篇重点图文**将 `comments` 设为 `true`（其余设 `false`，视频自动忽略正文、标签与评论）。
     - 返回仅 1 行摘要（如 `{ok: true, n: 12, id, video, stats, pub, tags}`），完整数据保存在页面内存 `window.__xhs._wave`。
     - **熔断检查**。出现 `blocked: true`、`circuitBreak: true` 或技能正文列出的任一停止条件时，立即停止后续页面操作和下载。仅导出已有缓存并执行本地 `ingest`，报告缺口。首次空载且未熔断时，记录缺失，不计为成功。
   - **步骤 3（真实关窗）**：未熔断且详情弹窗仍打开时，发送真实键盘 `Escape`。确认已回到列表后再处理下一篇。
4. **节拍控制**：
   - `grab()` 默认从调用开始计时，最短等待约 1.8–3.2 秒。按实际经过时间执行技能正文的停留与间隔要求，工具和模型往返计入。无需滚正文或重复等待。
5. **翻屏与波次收口（每 15–20 篇一波，60 篇约 3 波）**：
   - 当前屏可见目标采完后，做 1 次真实向下滚动（`scroll.container` 非空时滚该容器，否则滚页签，`deltaY` 约 `700–800` 保持重叠不漏卡），再调 `visibleTargets(remainingIds)`；若连续 2 屏无新目标或 `scroll.atBottom: true`（页面到底不再续载），**立刻切下一检索词或用同端备用候选补齐，不要反复上下回滚找漏网之鱼**。
   - 每当 `grab` 返回的 `n` 达到 **15–20**（或准备切换检索词/遇到熔断/全部采完时）：
     1. 用 `window.__xhs.dumpWave(true)` 分块导出，保存方式与列表相同。按 `remaining` 确认全部导出，不假定一块能容纳整批。
     2. 按导出顺序将各块增量合并到 `样本.json`。脚本沿用队列的每组目标篇数，自动去重并打印进度与待采 ID。提示已达标时停止打开新笔记。
        ```bash
        python "<SKILL_DIR>/scripts/collect.py" ingest <波次文件或-> \
          --dir "<OUT_DIR>" --topic "<主题>" --scope "<采集范围与筛选说明>"
        ```
     3. 仅在未熔断时顺序保存本批首图，所用时间计入 **15–30 秒**的批间暂停。
        ```bash
        python "<SKILL_DIR>/scripts/collect.py" covers --dir "<OUT_DIR>" --min-wave-sec 15
        ```
   - 若中途页面意外刷新导致 `window.__xhs` 清空，重新注入 `xhs_helper.js` 并读 `.work/pending.json` 续采即可，已落盘波次不会丢失。

---

## 五、Phase 3：拼版看图、分析与交付

1. **一键生成统计与首图拼版**：
   ```bash
   python "<SKILL_DIR>/scripts/collect.py" sheets --dir "<OUT_DIR>"
   python "<SKILL_DIR>/scripts/report.py" "<OUT_DIR>/样本.json"
   ```
   - `sheets` 按 `report.py` 最终分组顺序生成 `.work/covers_H.png` 和 `.work/covers_L.png`（无本地 Pillow 时自动通过 `uv run --with pillow` 生成；若也无 `uv` 则自动输出离线 HTML 拼版）。
   - `report.py` 打印最终 `H01..L30` 编号、中位数、标签计数、周几与 6 时段统计及提示。
2. **批量审阅首图**。查看实际生成的分组拼版或 `covers_sheet.html`，按需放大原图。没有可用的看图能力时，明确标注首图未审阅，不推断画面内容。
3. **写入报告并生成离线 HTML**：
   把写好的 `report` JSON（`{"结论式小标题": "含 H01/L03 编号与计数依据的建议"}`）通过 `patch-report --build` 一次写入 `样本.json` 并生成 `同题调研.html`（自动校验引用编号合法性）：
   ```bash
   python "<SKILL_DIR>/scripts/collect.py" patch-report \
     --dir "<OUT_DIR>" --report-file - --build
   ```
4. **收尾清理**：抽查 `同题调研.html` 的首图、发布时间表与引用无误后，运行：
   ```bash
   python "<SKILL_DIR>/scripts/collect.py" clean --dir "<OUT_DIR>"
   ```
   清理 `.work/`，仅保留正式交付文件（`样本.json`、`首图/`、`同题调研.html`）。

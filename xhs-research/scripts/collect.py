"""小红书同题调研采集与落盘配套脚本（纯标准库，按需用 uv/Pillow 生成首图拼版）。

子命令：
  helper        打印可直接注入的只读页面助手 xhs_helper.js
  rank          汇总并去重多词搜索列表，按估算日均赞粗排并生成待采队列 .work/queue.json
  ingest        解析分批导出文件（支持工具输出包装、JSON、JSONL、stdin），增量写入样本.json
  covers        从当前视口的本地截图按笔记 ID 裁出首图
  sheets        按 report.py 的最终分组生成高低两组首图拼版（covers_H.png / covers_L.png）
  patch-report  安全写入顶层 report（及可选 scope/topic）到样本.json，可选直接生成同题调研.html
  clean         清理中间目录 .work/，只保留正式交付文件
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import report  # noqa: E402

BJT = timezone(timedelta(hours=8))
HEX24_RE = re.compile(r"^[a-f0-9]{24}$", re.I)
IMAGE_EXTS = (".webp", ".jpg", ".png", ".jpeg", ".avif")


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def parse_count(val):
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return int(round(val)) if val >= 0 else None
    s = str(val).strip()
    if s in ("赞", "点赞", "喜欢"):
        return 0
    if not s:
        return None
    clean = s.replace(",", "").rstrip("+")
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[万wW]$", clean)
    if m:
        return int(round(float(m.group(1)) * 10000))
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[千kK]$", clean)
    if m:
        return int(round(float(m.group(1)) * 1000))
    if clean.isdecimal():
        return int(clean)
    return None


def unwrap_json_payload(raw_text, state=None):
    """兼容裸 JSON、JSONL、工具返回的 value 包装及带前缀头的日志文本。"""
    text = raw_text.lstrip("\ufeff").strip()
    if not text:
        return [], 0

    def try_load(s):
        try:
            return json.loads(s)
        except Exception:
            return None

    obj = try_load(text)
    if obj is None:
        # 去掉 Created At / Completed At 等前缀行，从首个 { 或 [ 开始尝试解析
        idx_obj = text.find("{")
        idx_arr = text.find("[")
        starts = [i for i in (idx_obj, idx_arr) if i >= 0]
        if starts:
            obj = try_load(text[min(starts):])

    if obj is None:
        # 尝试按 JSONL 解析（严格按 \n 切行，避免正文内 \u2028/\u2029 被 splitlines() 截断）
        rows = []
        remaining = 0
        found = False
        for line in text.split("\n"):
            line = line.rstrip("\r").strip()
            if not line:
                continue
            parsed = try_load(line)
            if isinstance(parsed, dict):
                found = True
                records, remaining = extract_records(parsed, state)
                rows.extend(records)
        if found:
            return rows, remaining
        raise ValueError("无法解析输入为 JSON 或 JSONL")

    return extract_records(obj, state)


def extract_records(obj, state=None):
    if isinstance(obj, str):
        return unwrap_json_payload(obj, state)
    if isinstance(obj, list):
        # 兼容 MCP [{"type":"text","text":"..."}] 包装
        if len(obj) == 1 and isinstance(obj[0], dict) and obj[0].get("type") == "text" and isinstance(obj[0].get("text"), str):
            return unwrap_json_payload(obj[0]["text"], state)
        if any(isinstance(x, dict) and ("stop_reason" in x or "notes" in x or "items" in x) for x in obj):
            rows = []
            for x in obj:
                records, remaining = extract_records(x, state)
                rows.extend(records)
            return rows, remaining
        return [x for x in obj if isinstance(x, dict)], 0
    if isinstance(obj, dict):
        if "value" in obj and obj["value"] is not None:
            return extract_records(obj["value"], state)
        if state is not None:
            if obj.get("stop_reason") or obj.get("blocked") or obj.get("circuitBreak"):
                state["stop_reason"] = obj.get("stop_reason") or obj.get("reason") or "blocked"
            state["skipped"].update(nid for nid in obj.get("empty_ids", []) if HEX24_RE.fullmatch(nid))
        rem = int(obj.get("remaining") or 0) if isinstance(obj.get("remaining"), (int, float)) else 0
        for key in ("notes", "items", "wave", "out", "records"):
            if isinstance(obj.get(key), list):
                return [x for x in obj[key] if isinstance(x, dict)], rem
        if obj.get("id"):
            return [obj], rem
    return [], 0


def read_input_records(paths, state):
    records = []
    remaining = 0
    for p in paths:
        if p == "-":
            raw = sys.stdin.read()
        else:
            raw = Path(p).read_text(encoding="utf-8-sig")
        # 按导出顺序读入，最后一块的 remaining 才是当前缓存余量。
        recs, remaining = unwrap_json_payload(raw, state)
        records.extend(recs)
    return records, remaining


def work_dir_of(out_dir):
    d = out_dir / ".work"
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_local_cover(cover_dir, nid):
    for ext in IMAGE_EXTS:
        p = cover_dir / f"{nid}{ext}"
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None


def load_raw_map(raw_jsonl):
    out = {}
    if not raw_jsonl.is_file():
        return out
    for raw_line in raw_jsonl.read_text(encoding="utf-8-sig").split("\n"):
        line = raw_line.rstrip("\r").strip()
        if not line:
            continue
        rec = json.loads(line)
        nid = str(rec.get("id") or "").strip()
        if nid:
            out[nid] = merge_raw_record(out.get(nid), rec)
    return out


def save_raw_map(raw_jsonl, raw_map):
    lines = [
        json.dumps(rec, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        for rec in raw_map.values()
    ]
    raw_jsonl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def raw_richness(rec):
    stats = rec.get("stats") if isinstance(rec.get("stats"), list) else []
    full_stats = len(stats) == 3 and all(report.number(v) is not None for v in stats)
    has_pub = bool(rec.get("published_at"))
    has_content = bool(rec.get("body") or rec.get("video"))
    tags = rec.get("tags")
    tags_score = 2 if (isinstance(tags, list) and len(tags) > 0) else (1 if isinstance(tags, list) else 0)
    has_cover = bool(rec.get("cover"))
    return (full_stats, has_pub, has_content, tags_score, has_cover)


def seed_raw_from_sample(out_dir, raw_map):
    """把已有样本.json 中尚未出现在 raw_map 的历史笔记合并进来，确保增量操作与续采不丢数据。"""
    sample_path = out_dir / "样本.json"
    if not sample_path.is_file():
        return raw_map
    old_data = json.loads(sample_path.read_text(encoding="utf-8-sig"))
    if not isinstance(old_data, dict) or not isinstance(old_data.get("notes"), list):
        raise ValueError(f"已有样本缺少有效的 notes 数组，停止合并：{sample_path}")
    for n in old_data.get("notes", []):
        nid = str(n.get("id") or "").strip()
        if nid:
            if old_data.get("collected_at") and not n.get("collected_at"):
                n["collected_at"] = old_data["collected_at"]
            raw_map[nid] = merge_raw_record(n, raw_map[nid]) if nid in raw_map else dict(n)
    return raw_map


def merge_raw_record(old, new):
    if old is None:
        return dict(new)
    merged = dict(old)
    old_r, new_r = raw_richness(old), raw_richness(new)
    take_new = new_r > old_r or (
        new_r == old_r and str(new.get("collected_at") or "") >= str(old.get("collected_at") or "")
    )
    if take_new:
        for k, v in new.items():
            if v is not None and v != "":
                merged[k] = v
        # 保留空数组标签（确认无标签）
        if new.get("tags") == [] and "tags" not in merged:
            merged["tags"] = []
    else:
        # 仅补齐旧记录缺失的字段（如首图或评论）
        for k in ("cover", "comments", "published_at"):
            if not merged.get(k) and new.get(k):
                merged[k] = new[k]
    # 内容更完整的快照未必带有详情链接，续采时独立保留可用链接。
    link = report.note_url(new) or report.note_url(old)
    if link:
        merged["note_url"] = link
    return merged


def estimate_list_days(time_text, now_dt):
    """估算列表页相对日期天数，返回 (days_float, known_bool)。"""
    t = (time_text or "").strip()
    if not t:
        return 1.0, False
    t_clean = re.sub(r"^(?:编辑于|更新于)\s*", "", t)
    if any(k in t_clean for k in ("刚刚", "分钟前", "小时前", "今天")):
        return 1.0, True
    if t_clean.startswith("昨天"):
        return 1.0, True
    if t_clean.startswith("前天"):
        return 2.0, True
    m = re.match(r"^(\d+)\s*天前", t_clean)
    if m:
        return max(1.0, float(m.group(1))), True
    m = re.match(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})", t_clean)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return max(1.0, float((now_dt.date() - d).days)), True
        except ValueError:
            return 1.0, False
    m = re.match(r"^(\d{1,2})[-./](\d{1,2})(?:\s|$)", t_clean)
    if m:
        mm, dd = int(m.group(1)), int(m.group(2))
        for yr in (now_dt.year, now_dt.year - 1):
            try:
                d = date(yr, mm, dd)
            except ValueError:
                continue
            if d <= now_dt.date() + timedelta(days=1):
                return max(1.0, float((now_dt.date() - d).days)), True
    return 1.0, False


def cmd_helper(args):
    src = (SCRIPT_DIR / "xhs_helper.js").read_text(encoding="utf-8")
    if args.compact:
        lines = []
        for raw in src.splitlines():
            s = raw.strip()
            if not s or s.startswith("/*") or s.startswith("//"):
                continue
            lines.append(s)
        print("\n".join(lines))
    else:
        print(src)


def cmd_rank(args):
    out_dir = Path(args.dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    wdir = work_dir_of(out_dir)

    if args.now:
        _, _, now_dt = report.parse_iso(args.now, BJT, "--now")
        if now_dt is None:
            now_dt = datetime.now(BJT)
    else:
        now_dt = datetime.now(BJT)

    exclude_authors = {a.strip().casefold() for a in (args.exclude_author or "").split(",") if a.strip()}
    exclude_words = [w.strip().casefold() for w in (args.exclude_words or "").split(",") if w.strip()]
    exclude_ids = {i.strip().lower() for i in (args.exclude_ids or "").split(",") if i.strip()}

    state = load_state(wdir)
    raw_items, rem_lists = read_input_records(args.inputs, state)
    persist_stop(wdir, state)
    raw_map = seed_raw_from_sample(out_dir, load_raw_map(wdir / "raw_notes.jsonl"))
    sample = build_clean_sample(out_dir, raw_map, size=args.size, days_window=args.days)
    sample["window_at"] = now_dt.isoformat(timespec="seconds")
    scored = scored_ids(sample)
    exclude_ids.update(state["skipped"])
    exclude_ids.update(raw_map.keys() - scored)
    merged = {}
    for it in raw_items:
        nid = str(it.get("id") or "").strip()
        if not HEX24_RE.match(nid):
            continue
        likes = parse_count(it.get("likes"))
        queries = it.get("queries")
        if not isinstance(queries, list):
            q = str(it.get("query") or "").strip()
            queries = [q] if q else []
        if nid not in merged:
            merged[nid] = dict(
                id=nid,
                title=str(it.get("title") or "").strip(),
                author=str(it.get("author") or "").strip(),
                likes=likes,
                time=str(it.get("time") or "").strip(),
                video=bool(it.get("video")),
                queries=list(dict.fromkeys(queries)),
            )
        else:
            cur = merged[nid]
            if likes is not None and (cur["likes"] is None or likes > cur["likes"]):
                cur["likes"] = likes
            for q in queries:
                if q and q not in cur["queries"]:
                    cur["queries"].append(q)
            if not cur["title"] and it.get("title"):
                cur["title"] = str(it["title"]).strip()
            if not cur["time"] and it.get("time"):
                cur["time"] = str(it["time"]).strip()

    kept = []
    skipped_author = 0
    skipped_old = 0
    skipped_words = 0
    skipped_ids = 0
    skipped_unknown = 0
    already_done = 0

    for item in merged.values():
        if exclude_ids and item["id"].lower() in exclude_ids:
            skipped_ids += 1
            continue
        if exclude_authors and item["author"].casefold() in exclude_authors:
            skipped_author += 1
            continue
        title_cf = item["title"].casefold()
        if exclude_words and any(w in title_cf for w in exclude_words):
            skipped_words += 1
            continue
        if item["likes"] is None:
            skipped_unknown += 1
            continue
        est_days, known_date = estimate_list_days(item["time"], now_dt)
        if args.days > 0 and known_date and est_days > args.days + 1:
            skipped_old += 1
            continue
        done = item["id"] in raw_map
        if done:
            already_done += 1
        item["est_days"] = est_days
        item["known_date"] = known_date
        item["rate"] = round(item["likes"] / max(1.0, est_days), 2)
        item["collected"] = done
        kept.append(item)

    kept.sort(key=lambda x: (-x["rate"], -x["likes"], x["id"]))
    total_cand = len(kept)
    req_size = args.size
    if req_size < 1 or args.buffer < 0:
        sys.exit("--size 应为正整数，--buffer 不能为负数")
    # 从两端向内取，低组从最低分开始。候选为奇数时也保留可用于补位的那一篇。
    limit = req_size + args.buffer
    high = kept[:min(limit, (total_cand + 1) // 2)]
    low = list(reversed(kept[len(high):]))[:limit]
    selected = [dict(x, bucket=b) for b, rows in (("H", high), ("L", low)) for x in rows]
    queue = dict(
        generated_at=now_dt.isoformat(timespec="seconds"),
        days_window=args.days,
        requested_size=req_size,
        effective_size=min(req_size, total_cand // 2),
        total_raw=len(raw_items),
        total_unique=len(merged),
        total_comparable=total_cand,
        already_collected=already_done,
        selected=selected,
    )
    pending = refresh_pending_queue(wdir, queue, sample, state, scored)
    qpath = wdir / "queue.json"

    # 生成紧凑可读标题清单，方便在进详情前快速核对并剔除跑题样本
    preview_lines = []
    for bucket_code, label in (("H", "较高端队列"), ("L", "较低端队列")):
        rows = [x for x in selected if x["bucket"] == bucket_code]
        preview_lines.append(f"=== {label} ({len(rows)} 篇) ===")
        for idx, x in enumerate(rows, 1):
            mark = "[已采]" if x["collected"] else ""
            if not mark and x["id"] not in pending["remaining_ids"]:
                mark = "[候补]"
            vtag = "[V]" if x["video"] else ""
            preview_lines.append(
                f"{bucket_code}{idx:02d} {x['id']} {mark}{vtag} 赞{x['likes']} 日均{x['rate']} ({x['time'] or '无时间'}) {x['title']} @{x['author']}"
            )
    preview_path = wdir / "queue_preview.txt"
    preview_path.write_text("\n".join(preview_lines) + "\n", encoding="utf-8")

    skip_bits = [f"剔除本人 {skipped_author}", f"超窗 {skipped_old}", f"过滤词 {skipped_words}"]
    if skipped_ids:
        skip_bits.append(f"排除ID {skipped_ids}")
    if skipped_unknown:
        skip_bits.append(f"赞数未知 {skipped_unknown}")
    print(
        f"候选去重 {len(merged)} 篇 -> 有效可比 {total_cand} 篇"
        f"（{'、'.join(skip_bits)}；已采 {already_done}）"
    )
    print_progress(pending)
    print(f"队列：{qpath}（标题清单：{preview_path}）")
    if rem_lists > 0:
        print(f"WARN：页面列表缓存尚余 {rem_lists} 条未导完，请再调一次 dumpLists(true) 并一并传入 rank！")
    if args.show_titles:
        print("\n".join(preview_lines))


def build_clean_sample(out_dir, raw_map, topic=None, scope=None, tz=None, size=None, metric=None, days_window=None):
    sample_path = out_dir / "样本.json"
    cover_dir = out_dir / "首图"
    existing = {}
    if sample_path.is_file():
        existing = json.loads(sample_path.read_text(encoding="utf-8-sig"))

    notes_out = []
    for nid, r in raw_map.items():
        item = {
            "id": nid,
            "author": str(r.get("author") or ""),
            "title": str(r.get("title") or ""),
            "date": str(r.get("date") or ""),
            "stats": [
                report.number(v) for v in (r.get("stats") if isinstance(r.get("stats"), list) and len(r.get("stats")) == 3 else [None, None, None])
            ],
        }
        if link := report.note_url(r):
            item["note_url"] = link
        if r.get("collected_at"):
            item["collected_at"] = str(r["collected_at"])
        if r.get("published_at"):
            item["published_at"] = str(r["published_at"])
        if r.get("days") is not None and report.number(r.get("days")) is not None:
            item["days"] = report.number(r["days"])

        cp = find_local_cover(cover_dir, nid)
        if cp:
            item["cover"] = f"首图/{cp.name}"
        elif r.get("cover") and not str(r["cover"]).startswith(("http://", "https://")):
            item["cover"] = str(r["cover"])

        if r.get("video"):
            item["video"] = True
        else:
            if r.get("body") is not None:
                item["body"] = str(r["body"])
            if isinstance(r.get("tags"), list):
                item["tags"] = [str(t) for t in r["tags"] if str(t).strip()]
            if r.get("comments"):
                item["comments"] = str(r["comments"])
        notes_out.append(item)

    collected_ts = datetime.now(BJT).isoformat(timespec="seconds")
    sample = {
        "topic": topic if topic is not None else existing.get("topic", ""),
        "scope": scope if scope is not None else existing.get("scope", ""),
        "collected_at": collected_ts,
    }
    eff_tz = tz if tz is not None else existing.get("tz")
    if eff_tz:
        sample["tz"] = eff_tz
    eff_size = size if size is not None else existing.get("size")
    if eff_size is not None:
        sample["size"] = eff_size
    eff_metric = metric if metric is not None else existing.get("metric")
    if eff_metric:
        sample["metric"] = eff_metric
    if days_window is not None:
        sample["days_window"] = days_window
    elif "days_window" in existing:
        sample["days_window"] = existing["days_window"]
    if "window_at" in existing:
        sample["window_at"] = existing["window_at"]
    sample["notes"] = notes_out
    if existing.get("report"):
        sample["report"] = existing["report"]

    return sample


def load_state(wdir):
    path = wdir / "pending.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    marker = wdir.parent / "采集停止.json"
    reason = json.loads(marker.read_text(encoding="utf-8"))["reason"] if marker.is_file() else None
    return {"skipped": set(previous.get("skipped_ids", [])), "stop_reason": reason}


def persist_stop(wdir, state):
    marker = wdir.parent / "采集停止.json"
    if state["stop_reason"] and not marker.exists():
        reason = str(state["stop_reason"])
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", reason):
            reason = "blocked"
        marker.write_text(json.dumps({"reason": reason, "at": datetime.now(BJT).isoformat(timespec="seconds")}), encoding="utf-8")


def scored_ids(sample, *, auto_metric=True):
    size = sample.get("size", 30)
    _, ranked, _ = report.rank_notes(sample)
    if auto_metric and "metric" not in sample and len(ranked) < 2 * size:
        # 仅在整批改用日均赞确实能增加有效样本时降级，不覆盖显式口径。
        if any(n["stats"][0] is not None and None in n["stats"] for n in sample["notes"]):
            _, likes_ranked, _ = report.rank_notes(dict(sample, metric="likes"))
            if len(likes_ranked) > len(ranked):
                sample["metric"] = "likes"
                ranked = likes_ranked
    return {row["id"] for row in ranked}


def refresh_pending_queue(wdir, queue, sample, state, scored):
    # 列表高低组只决定补位顺序。报告重新计分，合适的同题存档也抵扣目标。
    size = sample.get("size", 30)
    seen = {n["id"] for n in sample["notes"]} | state["skipped"]
    gap = max(0, 2 * size - len(scored))
    candidates = {}
    needs = {}
    for bucket in ("H", "L"):
        rows = [x for x in queue.get("selected", []) if x["bucket"] == bucket]
        rows.sort(key=lambda x: x["rate"], reverse=bucket == "H")
        done = sum(x["id"] in scored for x in rows)
        candidates[bucket] = [x for x in rows if x["id"] not in seen]
        needs[bucket] = max(0, size - done)
    # 未出现在本轮列表里的同题存档也能抵扣缺口。优先同端补位，一端耗尽后才从另一端补。
    high, low = candidates["H"], candidates["L"]
    count_h = min(needs["H"], max(gap - needs["L"], (gap + 1) // 2))
    count_h = min(len(high), max(gap - len(low), count_h))
    pending = high[:count_h] + low[:gap - count_h]
    if state["stop_reason"]:
        pending.clear()
    by_query = {}
    for x in pending:
        qs = x.get("queries") or []
        by_query.setdefault(qs[0] if qs else "(未标词)", []).append(x["id"])
    ids = [x["id"] for x in pending]
    progress = dict(
        target=2 * size, scored=len(scored), missing=gap, target_done=gap == 0,
        stopped=bool(state["stop_reason"]), skipped_ids=sorted(state["skipped"]),
        remaining_candidates=len(ids), remaining_ids=ids, remaining_by_query=by_query,
    )
    if queue:
        queue.update(pending_count=len(ids), pending_ids=ids, by_query=by_query, stopped=progress["stopped"])
        (wdir / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    (wdir / "pending.json").write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    return progress


def print_progress(info):
    print(f"可计分 {info['scored']}/{info['target']} 篇，待采 {info['remaining_candidates']} 篇。")
    if info["stopped"]:
        print("本轮已停止，仅处理本地资料，不再访问平台。")
    elif info["target_done"]:
        print("已达到有效样本目标，停止打开新笔记。")
    elif info["remaining_candidates"] < info["missing"]:
        print("候选不足，优先复用同题存档或已收集的列表，仍有缺口时按实际数量交付。")
    for q, ids in info["remaining_by_query"].items():
        print(f"  待采 [{q}] ({len(ids)} 篇): {json.dumps(ids, ensure_ascii=False)}")


def cmd_ingest(args):
    out_dir = Path(args.dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    wdir = work_dir_of(out_dir)
    raw_jsonl = wdir / "raw_notes.jsonl"

    state = load_state(wdir)
    if args.stop:
        state["stop_reason"] = args.stop
        persist_stop(wdir, state)
    incoming, rem_wave = read_input_records(args.inputs, state)
    persist_stop(wdir, state)
    for nid in args.skip_ids.split(","):
        if nid.strip():
            if not HEX24_RE.fullmatch(nid.strip()):
                sys.exit("--skip-ids 需传入逗号分隔的笔记 ID")
            state["skipped"].add(nid.strip())
    raw_map = seed_raw_from_sample(out_dir, load_raw_map(raw_jsonl))
    before = len(raw_map)
    for rec in incoming:
        nid = str(rec.get("id") or "").strip()
        if HEX24_RE.fullmatch(nid):
            raw_map[nid] = merge_raw_record(raw_map.get(nid), rec)

    save_raw_map(raw_jsonl, raw_map)
    qpath = wdir / "queue.json"
    queue = json.loads(qpath.read_text(encoding="utf-8-sig")) if qpath.is_file() else {}
    sample = build_clean_sample(
        out_dir, raw_map, topic=args.topic, scope=args.scope, tz=args.tz,
        size=args.size if args.size is not None else queue.get("requested_size"),
        metric=args.metric, days_window=queue.get("days_window"),
    )
    notes = sample["notes"]
    if queue.get("generated_at"):
        sample["window_at"] = queue["generated_at"]
    scored = scored_ids(sample, auto_metric=bool(queue))
    progress = refresh_pending_queue(wdir, queue, sample, state, scored)
    if notes:
        sample_path = out_dir / "样本.json"
        sample_path.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
    vids = sum(1 for n in notes if n.get("video"))
    covers = sum(1 for n in notes if n.get("cover"))
    print(f"本批净增 {len(notes) - before} 篇，累计 {len(notes)} 篇（视频 {vids} 篇，首图 {covers} 张），"
          f"计分方式 {sample.get('metric', 'weighted')}。")
    if rem_wave > 0:
        print(f"WARN：页面波次缓存尚余 {rem_wave} 条未导完，请再调一次 dumpWave(true) 并再次 ingest！")
    print_progress(progress)


def cmd_covers(args):
    """裁切已显示的页面截图，按视口比例换算高 DPI 截图坐标。"""
    from PIL import Image

    out_dir = Path(args.dir).resolve()
    target = out_dir / "首图"
    target.mkdir(parents=True, exist_ok=True)
    raw = sys.stdin.read() if args.rects == "-" else Path(args.rects).read_text(encoding="utf-8-sig")
    meta = json.loads(raw)
    if meta.get("blocked") or meta.get("circuitBreak"):
        sys.exit("页面提示异常，停止截图处理并用 ingest --stop 记录。")
    rows = meta.get("targets", [meta])
    saved = 0
    with Image.open(args.screenshot) as im:
        for item in rows:
            nid, rect = item.get("id", ""), item.get("coverRect")
            if not rect or not HEX24_RE.fullmatch(nid) or find_local_cover(target, nid):
                continue
            x, y, w, h, vw, vh = (rect[k] for k in ("x", "y", "width", "height", "viewportWidth", "viewportHeight"))
            if not (0 <= x < x + w <= vw and 0 <= y < y + h <= vh):
                sys.exit("首图区域超出视口，未裁切该图。")
            sx, sy = im.width / vw, im.height / vh
            if abs(sx / sy - 1) > 0.01:
                sys.exit("截图与视口比例不符，请使用同一时刻的网页可见区域截图。")
            box = (round(x * sx), round(y * sy), round((x + w) * sx), round((y + h) * sy))
            im.crop(box).save(target / f"{nid}.png")
            saved += 1
    print(f"从本地截图保存 {saved} 张首图，下一次 ingest 时关联到样本。")


def render_sheets_pil(src, groups, out_dir, cols):
    from PIL import Image, ImageDraw, ImageFont

    def load_font(sz):
        for name in (
            "msyh.ttc",
            "simhei.ttf",
            "PingFang.ttc",
            "STHeiti Light.ttc",
            "NotoSansCJK-Regular.ttc",
            "DejaVuSans.ttf",
        ):
            try:
                return ImageFont.truetype(name, sz)
            except Exception:
                continue
        return ImageFont.load_default()

    def fmt_short(v):
        if v is None:
            return "—"
        n = int(v)
        if n >= 10000:
            return f"{n / 10000:.1f}w"
        if n >= 1000:
            return f"{n / 1000:.1f}k"
        return str(n)

    font = load_font(14)
    font_sub = load_font(12)
    outputs = []
    for prefix, label, rows in groups:
        if not rows:
            continue
        cell_w, cell_h, pad, hdr = 220, 290, 12, 46
        nrows = (len(rows) + cols - 1) // cols
        w = cols * (cell_w + pad) + pad
        h = nrows * (cell_h + hdr + pad) + pad
        canvas = Image.new("RGB", (w, h), (245, 246, 248))
        draw = ImageDraw.Draw(canvas)
        for idx, r in enumerate(rows):
            ref = f"{prefix}{idx + 1:02d}"
            cx = pad + (idx % cols) * (cell_w + pad)
            cy = pad + (idx // cols) * (cell_h + hdr + pad)
            score_s = "—" if r["score"] is None else (f"{r['score']:.0f}" if r["score"] >= 100 else f"{r['score']:.1f}")
            st = "/".join(fmt_short(v) for v in r["stats"])
            tag = "[V] " if r.get("video") else ""
            draw.text((cx + 2, cy + 4), f"{ref} {tag}{score_s} ({st})", fill=(20, 24, 30), font=font)
            title_s = (r.get("title") or "").replace("\n", " ").strip()
            if len(title_s) > 15:
                title_s = title_s[:15] + "…"
            draw.text((cx + 2, cy + 24), title_s, fill=(90, 98, 110), font=font_sub)
            cp = (src.parent / r["cover"]).resolve() if r.get("cover") else None
            if cp and src.parent in cp.parents and cp.is_file():
                try:
                    im = Image.open(cp).convert("RGB")
                    im.thumbnail((cell_w, cell_h))
                    ox = cx + (cell_w - im.width) // 2
                    oy = cy + hdr + (cell_h - im.height) // 2
                    canvas.paste(im, (ox, oy))
                except Exception:
                    draw.text((cx + 12, cy + hdr + 20), "首图读取失败", fill=(160, 40, 40), font=font)
            else:
                draw.text((cx + 12, cy + hdr + 20), "首图缺失", fill=(120, 120, 130), font=font)
            draw.rectangle([cx, cy + hdr, cx + cell_w, cy + hdr + cell_h], outline=(204, 210, 218), width=1)
        out_path = out_dir / f"covers_{prefix}.png"
        canvas.save(out_path)
        outputs.append(out_path)
    return outputs


def cmd_sheets(args):
    out_dir = Path(args.dir).resolve()
    src = out_dir / "样本.json"
    if not src.is_file():
        sys.exit(f"找不到 {src}")
    sheet_dir = Path(args.out_dir).resolve() if args.out_dir else work_dir_of(out_dir)
    sheet_dir.mkdir(parents=True, exist_ok=True)

    try:
        import PIL  # noqa: F401
        has_pil = True
    except ImportError:
        has_pil = False

    if not has_pil and not args._no_uv:
        uv = shutil.which("uv")
        if not uv:
            cand = Path.home() / ".local" / "bin" / ("uv.exe" if sys.platform == "win32" else "uv")
            if cand.is_file():
                uv = str(cand)
        if uv:
            cmd = [
                uv, "run", "--with", "pillow", "python",
                str(Path(__file__).resolve()), "sheets",
                "--dir", str(out_dir),
                "--out-dir", str(sheet_dir),
                "--cols", str(args.cols),
                "--_no-uv",
            ]
            res = subprocess.run(cmd)
            if res.returncode == 0:
                return
            print("WARN: uv pillow 拼图失败，回退为离线 HTML 拼版", file=sys.stderr)

    data = json.loads(src.read_text(encoding="utf-8-sig"))
    groups, summary, _, _ = report.select(data)
    if has_pil:
        outs = render_sheets_pil(src, groups, sheet_dir, args.cols)
        print(f"已生成首图拼版（{summary}）：")
        for p in outs:
            print(" ", p)
        return

    # 无 PIL 且无 uv 时的纯标准库离线 HTML 拼版兜底
    cards = []
    for prefix, label, rows in groups:
        cards.append(f"<h2>{label} ({len(rows)} 篇)</h2><div class='g'>")
        for idx, r in enumerate(rows, 1):
            ref = f"{prefix}{idx:02d}"
            uri = report.embed(src.parent, r.get("cover"))
            img = f"<img src='{uri}'>" if uri else "<div class='miss'>无首图</div>"
            sc = "—" if r["score"] is None else f"{r['score']:.1f}"
            cards.append(f"<figure>{img}<figcaption>{ref} {sc} {escape(r['title'])}</figcaption></figure>")
        cards.append("</div>")
    html = (
        "<!doctype html><meta charset='utf-8'><style>"
        "body{font:14px sans-serif;margin:16px}.g{display:grid;grid-template-columns:repeat(6,1fr);gap:10px}"
        "figure{margin:0}img{width:100%;aspect-ratio:3/4;object-fit:contain;background:#f2f4f6}"
        "</style>" + "".join(cards)
    )
    fallback = sheet_dir / "covers_sheet.html"
    fallback.write_text(html, encoding="utf-8")
    print(f"未安装 Pillow，已生成离线首图拼版 HTML：{fallback}")


def cmd_patch_report(args):
    out_dir = Path(args.dir).resolve()
    src = out_dir / "样本.json"
    if not src.is_file():
        sys.exit(f"找不到 {src}")
    data = json.loads(src.read_text(encoding="utf-8-sig"))

    raw = sys.stdin.read() if args.report_file == "-" else Path(args.report_file).read_text(encoding="utf-8-sig")
    rep = json.loads(raw)
    if not isinstance(rep, dict) or not rep:
        sys.exit("report 必须是非空 JSON 对象 {\"结论小标题\": \"建议正文\"}")
    data["report"] = rep
    if args.topic is not None:
        data["topic"] = args.topic
    if args.scope is not None:
        data["scope"] = args.scope
    if args.size is not None:
        data["size"] = args.size
    if args.metric is not None:
        data["metric"] = args.metric

    src.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 report（{len(rep)} 节）-> {src}")
    if args.build:
        report.build(src)


def cmd_clean(args):
    wdir = Path(args.dir).resolve() / ".work"
    if wdir.exists():
        shutil.rmtree(wdir)
        print(f"已清理中间目录：{wdir}")
    else:
        print(f"无需清理（不存在）：{wdir}")


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="小红书同题调研采集与落盘配套脚本")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_helper = sub.add_parser("helper", help="打印只读页面助手 xhs_helper.js")
    p_helper.add_argument("--compact", action="store_true", help="输出去注释紧凑版")
    p_helper.set_defaults(func=cmd_helper)

    p_rank = sub.add_parser("rank", help="汇总多词列表并生成待采队列")
    p_rank.add_argument("inputs", nargs="+", help="列表导出文件（支持多个，或用 - 读 stdin）")
    p_rank.add_argument("--dir", required=True, help="同题调研输出目录")
    p_rank.add_argument("--exclude-author", default="", help="排除作者昵称（逗号分隔，用于剔除本人）")
    p_rank.add_argument("--exclude-words", default="", help="排除标题关键词（逗号分隔）")
    p_rank.add_argument("--exclude-ids", default="", help="排除指定笔记 ID（逗号分隔，剔除跑题样本）")
    p_rank.add_argument("--days", type=int, default=30, help="近 N 天窗口（默认 30，0 表示不限）")
    p_rank.add_argument("--size", type=int, default=30, help="每组目标篇数（默认 30）")
    p_rank.add_argument("--buffer", type=int, default=8, help="每端预留备用篇数（默认 8）")
    p_rank.add_argument("--strict-size", action="store_true", help=argparse.SUPPRESS)  # 兼容旧命令
    p_rank.add_argument("--show-titles", action="store_true", help="直接在终端打印队列标题清单")
    p_rank.add_argument("--now", default="", help="参考采集时间 ISO（默认当前北京时间）")
    p_rank.set_defaults(func=cmd_rank)

    p_ingest = sub.add_parser("ingest", help="增量合并波次样本到样本.json")
    p_ingest.add_argument("inputs", nargs="*", help="波次导出文件（支持多个，或用 - 读 stdin）")
    p_ingest.add_argument("--dir", required=True, help="同题调研输出目录")
    p_ingest.add_argument("--topic", default=None)
    p_ingest.add_argument("--scope", default=None)
    p_ingest.add_argument("--tz", default=None)
    p_ingest.add_argument("--size", type=int, default=None)
    p_ingest.add_argument("--metric", choices=["weighted", "likes"], default=None)
    p_ingest.add_argument("--skip-ids", default="", help="本轮已失效或空载的笔记 ID，逗号分隔")
    p_ingest.add_argument("--stop", help="记录停止原因代码，清空本轮待采队列，仅允许离线整理")
    p_ingest.set_defaults(func=cmd_ingest)

    p_covers = sub.add_parser("covers", help="从本地视口截图裁出首图（需要 Pillow）")
    p_covers.add_argument("--dir", required=True, help="同题调研输出目录")
    p_covers.add_argument("--screenshot", required=True, help="本地视口截图路径")
    p_covers.add_argument("--rects", required=True, help="visibleTargets 或 grab 的 JSON 文件，- 表示标准输入")
    p_covers.set_defaults(func=cmd_covers)

    p_sheets = sub.add_parser("sheets", help="生成高低两组首图拼版")
    p_sheets.add_argument("--dir", required=True, help="同题调研输出目录")
    p_sheets.add_argument("--out-dir", default="", help="拼版输出目录（默认 同题调研/.work）")
    p_sheets.add_argument("--cols", type=int, default=6, help="每行列数（默认 6）")
    p_sheets.add_argument("--_no-uv", action="store_true", help=argparse.SUPPRESS)
    p_sheets.set_defaults(func=cmd_sheets)

    p_patch = sub.add_parser("patch-report", help="安全写入 report 并可选生成离线 HTML")
    p_patch.add_argument("--dir", required=True, help="同题调研输出目录")
    p_patch.add_argument("--report-file", required=True, help="report JSON 文件或 -（stdin）")
    p_patch.add_argument("--topic", default=None)
    p_patch.add_argument("--scope", default=None)
    p_patch.add_argument("--size", type=int, default=None)
    p_patch.add_argument("--metric", choices=["weighted", "likes"], default=None)
    p_patch.add_argument("--build", action="store_true", help="写入后立即调用 report.py 生成同题调研.html")
    p_patch.set_defaults(func=cmd_patch_report)

    p_clean = sub.add_parser("clean", help="清理中间工作目录 .work/")
    p_clean.add_argument("--dir", required=True, help="同题调研输出目录")
    p_clean.set_defaults(func=cmd_clean)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

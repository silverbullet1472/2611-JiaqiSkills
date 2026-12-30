"""对照同题笔记并统计发布时间（周几与时段）。先打印分组和时间分布，输入含 report 时再生成离线 HTML。"""

import base64
import json
import math
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
SLOTS = (
    ("早间 06–11", 6, 11),
    ("午间 11–14", 11, 14),
    ("下午 14–18", 14, 18),
    ("晚间 18–21", 18, 21),
    ("夜间 21–24", 21, 24),
    ("凌晨 00–06", 0, 6),
)
MIN_BUCKET_N = 5
MIN_TOTAL = 15

TZ_ALIASES = {
    "UTC": (timezone.utc, "UTC"),
    "Z": (timezone.utc, "UTC"),
    "GMT": (timezone.utc, "UTC"),
    "ASIA/SHANGHAI": (timezone(timedelta(hours=8)), "北京时间 UTC+8"),
    "ASIA/CHONGQING": (timezone(timedelta(hours=8)), "北京时间 UTC+8"),
    "ASIA/HONG_KONG": (timezone(timedelta(hours=8)), "北京时间 UTC+8"),
    "ASIA/TAIPEI": (timezone(timedelta(hours=8)), "北京时间 UTC+8"),
    "ASIA/SINGAPORE": (timezone(timedelta(hours=8)), "北京时间 UTC+8"),
    "PRC": (timezone(timedelta(hours=8)), "北京时间 UTC+8"),
    "ASIA/TOKYO": (timezone(timedelta(hours=9)), "UTC+9"),
    "ASIA/SEOUL": (timezone(timedelta(hours=9)), "UTC+9"),
}
OFFSET_RE = re.compile(r"^(?:UTC)?([+-])(\d{1,2})(?::?(\d{2}))?$", re.I)
DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_DT_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|z|[+-]\d{2}:?\d{2})?$"
)
YMD_PREFIX_RE = re.compile(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:\s|$)")
DAY_HM_RE = re.compile(r"^(今天|昨天|前天)\s*(\d{1,2}):(\d{2})(?:\s|$)")
MIN_AGO_RE = re.compile(r"^(\d+)\s*分钟前(?:\s|$)")
HOUR_AGO_RE = re.compile(r"^(\d+)\s*小时前(?:\s|$)")
JUST_NOW_RE = re.compile(r"^刚刚(?:\s|$)")
REL_DAY_RE = re.compile(r"^(昨天|前天)(?:\s|$)")
COARSE_DATE_RE = re.compile(r"^(?:\d+\s*[天周月年]前|\d{1,2}[-./]\d{1,2})(?:\s|$)")


def number(value):
    if isinstance(value, str) and value.strip().isdecimal():
        value = int(value)
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return value
    return None


def parse_tz(spec):
    raw = "+08:00" if spec is None else str(spec).strip()
    if not raw:
        raw = "+08:00"
    if raw.upper() in TZ_ALIASES:
        return TZ_ALIASES[raw.upper()]
    m = OFFSET_RE.match(raw)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hh, mm = int(m.group(2)), int(m.group(3) or 0)
        if hh > 23 or mm > 59:
            raise ValueError(f"无效时区偏移：{spec}")
        tz = timezone(timedelta(hours=sign * hh, minutes=sign * mm))
        if sign == 1 and hh == 8 and mm == 0:
            return tz, "北京时间 UTC+8"
        label = f"UTC{m.group(1)}{hh}" + (f":{mm:02d}" if mm else "")
        return tz, label
    try:
        return ZoneInfo(raw), raw
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"无法识别时区 {spec}，请改用固定偏移（如 +08:00）") from exc


def slot_of(dt):
    hour = dt.hour
    for name, start, end in SLOTS:
        if start <= hour < end:
            return name
    raise AssertionError(hour)


def parse_iso(value, tz, field_name):
    if not isinstance(value, str):
        raise ValueError(f"{field_name} 应为 ISO 时间或日期字符串")
    s = value.strip()
    if DATE_ONLY_RE.match(s):
        try:
            return "date", date.fromisoformat(s), None
        except ValueError as exc:
            raise ValueError(f"{field_name} 日期无效：{value}") from exc
    m = ISO_DT_RE.match(s)
    if not m:
        raise ValueError(
            f"{field_name} 应为 ISO 时间或日期（如 2026-12-18T17:35+08:00 或 2026-12-18），"
            f"相对文本请放 date：{value}"
        )
    ymd, hms, offset = m.groups()
    if offset in ("Z", "z"):
        offset = "+00:00"
    elif offset and ":" not in offset:
        offset = offset[:3] + ":" + offset[3:]
    try:
        dt = datetime.fromisoformat(f"{ymd}T{hms}{offset or ''}")
    except ValueError as exc:
        raise ValueError(f"{field_name} 时间无效：{value}") from exc
    dt = dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)
    return "exact", dt.date(), dt


def fmt_pub(dt, collected_dt):
    day = dt.strftime("%m-%d") if collected_dt is not None and dt.year == collected_dt.year else dt.strftime("%Y-%m-%d")
    return f"{day} {WEEKDAYS[dt.weekday()]} {dt.strftime('%H:%M')}"


def interval_slot(lo, hi):
    same_day = lo.date() == hi.date()
    slot = slot_of(lo) if same_day and slot_of(lo) == slot_of(hi) else None
    pub_date = lo.date() if same_day else None
    return slot, pub_date


def resolve_publish(note, key, collected_dt, tz):
    pub_raw = note.get("published_at")
    if pub_raw is not None and (not isinstance(pub_raw, str) or pub_raw.strip()):
        kind, pub_date, pub_dt = parse_iso(pub_raw, tz, f"{key} 的 published_at")
        if kind == "exact":
            return dict(precision="exact", slot=slot_of(pub_dt), pub_date=pub_date,
                        pub_dt=pub_dt, pub=fmt_pub(pub_dt, collected_dt))
        return dict(precision="date", slot=None, pub_date=pub_date, pub_dt=None,
                    pub=f"{pub_date.isoformat()} {WEEKDAYS[pub_date.weekday()]}")

    text = (note.get("date") or "").strip()
    if bool(note.get("edited")) or "编辑" in text:
        return dict(precision="edited", slot=None, pub_date=None, pub_dt=None, pub="")
    if not text:
        return dict(precision="missing", slot=None, pub_date=None, pub_dt=None, pub="")

    if ISO_DT_RE.match(text):
        _, pub_date, pub_dt = parse_iso(text, tz, f"{key} 的 date")
        return dict(precision="exact", slot=slot_of(pub_dt), pub_date=pub_date,
                    pub_dt=pub_dt, pub=fmt_pub(pub_dt, collected_dt))

    m = YMD_PREFIX_RE.match(text)
    if m:
        try:
            pub_date = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pub_date = None
        return dict(precision="date", slot=None, pub_date=pub_date, pub_dt=None, pub="")

    m = DAY_HM_RE.match(text)
    if m:
        word, hh, mm = m.group(1), int(m.group(2)), int(m.group(3))
        if hh > 23 or mm > 59:
            return dict(precision="missing", slot=None, pub_date=None, pub_dt=None, pub="")
        if collected_dt is None:
            return dict(precision="unanchored", slot=None, pub_date=None, pub_dt=None, pub="")
        d = collected_dt.date() - timedelta(days={"今天": 0, "昨天": 1, "前天": 2}[word])
        dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
        if dt > collected_dt + timedelta(minutes=5):
            print(f"提示：{key} 的相对时间「{text}」晚于采集时间，未纳入时间统计", file=sys.stderr)
            return dict(precision="ambiguous", slot=None, pub_date=None, pub_dt=None, pub="")
        return dict(precision="relative", slot=slot_of(dt), pub_date=dt.date(),
                    pub_dt=dt, pub=fmt_pub(dt, collected_dt))

    if JUST_NOW_RE.match(text):
        if collected_dt is None:
            return dict(precision="unanchored", slot=None, pub_date=None, pub_dt=None, pub="")
        slot, pub_date = interval_slot(collected_dt - timedelta(minutes=5), collected_dt)
        return dict(precision="relative" if slot else "ambiguous", slot=slot,
                    pub_date=pub_date, pub_dt=None, pub="")

    m = MIN_AGO_RE.match(text)
    if m:
        mins = int(m.group(1))
        if mins < 1440:
            if collected_dt is None:
                return dict(precision="unanchored", slot=None, pub_date=None, pub_dt=None, pub="")
            slot, pub_date = interval_slot(
                collected_dt - timedelta(minutes=mins + 1),
                collected_dt - timedelta(minutes=mins),
            )
            return dict(precision="relative" if slot else "ambiguous", slot=slot,
                        pub_date=pub_date, pub_dt=None, pub="")
        return dict(precision="date", slot=None, pub_date=None, pub_dt=None, pub="")

    m = HOUR_AGO_RE.match(text)
    if m:
        hours = int(m.group(1))
        if hours <= 47:
            if collected_dt is None:
                return dict(precision="unanchored", slot=None, pub_date=None, pub_dt=None, pub="")
            slot, pub_date = interval_slot(
                collected_dt - timedelta(hours=hours + 1),
                collected_dt - timedelta(hours=hours),
            )
            return dict(precision="relative" if slot else "ambiguous", slot=slot,
                        pub_date=pub_date, pub_dt=None, pub="")
        return dict(precision="date", slot=None, pub_date=None, pub_dt=None, pub="")

    m = REL_DAY_RE.match(text)
    if m:
        offset_days = {"昨天": 1, "前天": 2}[m.group(1)]
        pub_date = collected_dt.date() - timedelta(days=offset_days) if collected_dt else None
        return dict(precision="date", slot=None, pub_date=pub_date, pub_dt=None, pub="")

    if COARSE_DATE_RE.match(text):
        return dict(precision="date", slot=None, pub_date=None, pub_dt=None, pub="")

    return dict(precision="missing", slot=None, pub_date=None, pub_dt=None, pub="")


def parse_collected_at(raw, tz, field_name):
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    kind, _, dt = parse_iso(raw, tz, field_name)
    return dt if kind == "exact" else None


def row_richness(row):
    prec_rank = 2 if row["_precision"] in ("exact", "relative") else (1 if row["_precision"] == "date" else 0)
    return (
        row["score"] is not None,
        prec_rank,
        bool(row.get("body") or row["video"]),
        row.get("tags") is not None,
        bool(row["cover"]),
    )


def should_replace(existing, candidate):
    old_r, new_r = row_richness(existing), row_richness(candidate)
    if new_r != old_r:
        return new_r > old_r
    old_c, new_c = existing["_collected_dt"], candidate["_collected_dt"]
    return new_c is not None and (old_c is None or new_c > old_c)


def note_url(note):
    """手工样本也只允许指向同一篇小红书笔记，校验后保留原串。"""
    url = note.get("note_url")
    if not isinstance(url, str) or re.search(r"[\s\x00-\x1f]", url):
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme != "https" or parts.netloc not in ("www.xiaohongshu.com", "xiaohongshu.com"):
        return ""
    match = re.fullmatch(r"/(?:explore|search_result|discovery/item)/([0-9a-fA-F]{24})/?", parts.path)
    if not match or match[1] != note["id"]:
        return ""
    return url if parse_qs(parts.query).get("xsec_token", [""])[0].strip() else ""


def rank_notes(data):
    """采集进度和报告使用同一套去重、发布时间与计分规则。"""
    size = data.get("size", 30)
    metric = data.get("metric", "weighted")
    if type(size) is not int or size < 1 or metric not in ("weighted", "likes"):
        raise ValueError("size 应为正整数，metric 只支持 weighted 或 likes")
    tz, tz_label = parse_tz(data.get("tz"))
    default_collected_dt = parse_collected_at(data.get("collected_at"), tz, "collected_at")
    window = data.get("days_window", 0)
    window_at = parse_collected_at(data.get("window_at"), tz, "window_at")

    unique = {}
    for note in data["notes"]:
        key = note["id"].strip()
        if not key:
            continue
        raw_collected = note.get("collected_at")
        has_note_collected = raw_collected is not None and (not isinstance(raw_collected, str) or raw_collected.strip())
        note_collected_dt = (
            parse_collected_at(raw_collected, tz, f"{key} 的 collected_at")
            if has_note_collected
            else default_collected_dt
        )
        pub_info = resolve_publish(note, key, note_collected_dt, tz)
        age = number(note.get("days"))
        if age is None and pub_info["pub_dt"] is not None and note_collected_dt is not None:
            diff_sec = (note_collected_dt - pub_info["pub_dt"]).total_seconds()
            if diff_sec < -300:
                raise ValueError(f"{key} 的 published_at 晚于 collected_at")
            age = round(max(0.0, diff_sec) / 86400, 4)
        elif age is not None and pub_info["pub_dt"] is not None and note_collected_dt is not None:
            derived = (note_collected_dt - pub_info["pub_dt"]).total_seconds() / 86400
            if derived >= 0 and abs(age - derived) >= 1.5:
                print(
                    f"提示：{key} 的 days={age} 与 published_at 间隔 {derived:.1f} 天差异较大，"
                    "请核对是否误用了编辑时间",
                    file=sys.stderr,
                )
        stats = [number(v) for v in note["stats"]]
        likes, saves, replies = stats
        total = likes
        if metric == "weighted":
            total = None if None in stats else likes + saves + 4 * replies
        score = total / max(1, age) if age is not None and total is not None else None
        if window > 0 and age is not None:
            # 存档的日均分沿用原快照，是否仍在本轮时间窗内则按本轮检索时间判断。
            window_age = age
            if window_at and note_collected_dt:
                window_age += max(0, (window_at - note_collected_dt).total_seconds() / 86400)
            if window_age > window:
                score = None
        weekday = WEEKDAYS[pub_info["pub_date"].weekday()] if pub_info["pub_date"] is not None else ""
        row = dict(
            id=key, days=age, stats=stats, score=score, video=bool(note.get("video")),
            pub=pub_info["pub"], weekday=weekday, slot=pub_info["slot"] or "",
            _precision=pub_info["precision"], _pub_date=pub_info["pub_date"],
            _collected_dt=note_collected_dt,
        )
        for field in ("author", "date", "cover"):
            row[field] = note.get(field) or ""
        row["title"] = note.get("title") or ""
        row["note_url"] = note_url(note)
        if not row["video"]:
            tags = note.get("tags")
            if tags is not None and (not isinstance(tags, list) or not all(isinstance(t, str) for t in tags)):
                raise ValueError(f"{key} 的 tags 应为字符串数组，未采集时省略")
            row.update(body=note.get("body"), comments=note.get("comments"), tags=tags)
        previous = unique.get(key)
        if previous:
            if not should_replace(previous, row):
                row, previous = previous, row
            row["note_url"] = row["note_url"] or previous["note_url"]
        unique[key] = row
    ranked = sorted((n for n in unique.values() if n["score"] is not None),
                    key=lambda n: n["score"], reverse=True)
    return unique, ranked, tz_label


def select(data):
    unique, ranked, tz_label = rank_notes(data)
    if not unique:
        raise ValueError("没有带笔记 ID 的样本")
    size = data.get("size", 30)
    metric = data.get("metric", "weighted")
    k = min(size, len(ranked) // 2)
    # 不把同分笔记硬分到高低两组。
    while k and ranked[k - 1]["score"] == ranked[-k]["score"]:
        k -= 1
    if k:
        groups = [("H", "较高组", ranked[:k]), ("L", "较低组", ranked[-k:])]
        # 保留因边界同分或奇数落单的结果，不把它们强行划进任一端。
        if k < size and len(ranked) > 2 * k:
            groups.append(("M", "中间样本", ranked[k:len(ranked) - k][:2 * (size - k)]))
        role_map = {n["id"]: "H" for n in ranked[:k]}
        role_map.update({n["id"]: "L" for n in ranked[-k:]})
        for n in ranked[k:len(ranked) - k]:
            role_map[n["id"]] = "M"
    else:
        cases = ranked + [n for n in unique.values() if n["score"] is None]
        groups = [("U", "仅供个案参考，未形成可比的两组", cases[:2 * size])]
        role_map = {n["id"]: "U" for n in ranked}
    summary = f"去重后 {len(unique)} 篇，{len(ranked)} 篇可计分"
    formula = "赞" if metric == "likes" else "（赞 + 藏 + 4 × 评）"
    rule = f"{formula} ÷ 发布天数。未满一天按一天计，缺项不计分。仅反映本批样本的相对表现。"
    timing = analyze_timing(ranked, role_map, tz_label)
    return groups, summary, rule, timing


def summarize_buckets(items, labels, key_fn, role_map, check_same_date=False):
    rows = []
    for label in labels:
        bucket = [r for r in items if key_fn(r) == label]
        n = len(bucket)
        med = round(median(r["score"] for r in bucket), 2) if n else None
        h_n = sum(1 for r in bucket if role_map.get(r["id"]) == "H")
        m_n = sum(1 for r in bucket if role_map.get(r["id"]) == "M")
        l_n = sum(1 for r in bucket if role_map.get(r["id"]) == "L")
        hints = []
        if 0 < n < MIN_BUCKET_N:
            hints.append(f"仅 {n} 篇，样本偏少")
        elif n >= MIN_BUCKET_N:
            if check_same_date:
                dates = Counter(r["_pub_date"] for r in bucket if r["_pub_date"] is not None)
                if dates:
                    top_d, top_c = dates.most_common(1)[0]
                    if len(dates) == 1 or (top_c >= MIN_BUCKET_N and top_c * 3 >= n * 2):
                        day_s = top_d.strftime("%m-%d")
                        hints.append(f"全部发在 {day_s} 同一天" if top_c == n else f"其中 {top_c} 篇发在 {day_s} 同一天")
            authors = Counter(r["author"].strip() for r in bucket if r["author"].strip())
            if authors:
                top_a, top_c = authors.most_common(1)[0]
                if top_c * 2 >= n:
                    hints.append(f"全部来自同一作者「{top_a}」" if top_c == n else f"其中 {top_c} 篇来自同一作者「{top_a}」")
                elif len(authors) <= 2:
                    hints.append(f"全部来自 {len(authors)} 位作者")
        new_n = sum(1 for r in bucket if r["days"] is not None and r["days"] < 1)
        if new_n:
            hints.append(f"含 {new_n} 篇未满 1 天新帖")
        rows.append(dict(name=label, n=n, median=med, h=h_n, m=m_n, l=l_n, _hints=hints))
    return rows


def analyze_timing(ranked, role_map, tz_label):
    total = len(ranked)
    dated = [r for r in ranked if r["weekday"]]
    timed = [r for r in ranked if r["slot"]]
    has_split = any(role_map.get(r["id"]) in ("H", "L") for r in ranked)
    total_m = sum(1 for r in ranked if role_map.get(r["id"]) == "M")
    active = dated if len(dated) >= len(timed) else timed
    act_h = sum(1 for r in active if role_map.get(r["id"]) == "H")
    act_m = sum(1 for r in active if role_map.get(r["id"]) == "M")
    act_l = sum(1 for r in active if role_map.get(r["id"]) == "L")

    weekdays = summarize_buckets(dated, WEEKDAYS, lambda r: r["weekday"], role_map, check_same_date=True)
    slots = summarize_buckets(timed, [name for name, _, _ in SLOTS], lambda r: r["slot"], role_map)

    excluded_counts = Counter(r["_precision"] for r in ranked if not r["slot"])
    reason_labels = (
        ("date", "仅日期/天数"),
        ("edited", "仅见编辑时间"),
        ("ambiguous", "跨时段相对时间"),
        ("unanchored", "缺采集时刻的相对时间"),
        ("missing", "缺发布时间"),
    )
    excluded_parts = [f"{label} {excluded_counts[code]} 篇"
                      for code, label in reason_labels if excluded_counts[code]]

    has_data = bool(dated or timed)
    day_enough = len(dated) >= MIN_TOTAL and sum(1 for w in weekdays if w["n"] >= MIN_BUCKET_N) >= 2
    slot_enough = len(timed) >= MIN_TOTAL and sum(1 for s in slots if s["n"] >= MIN_BUCKET_N) >= 2
    enough = day_enough or slot_enough
    show_middle = has_split and act_m > 0
    caveats = []

    if not has_data:
        basis = f"0 / {total} 篇可计分样本含准确发布时间"
        tail_biased = False
        caveats.append("缺少准确的发布日期和时刻，未做发布时间比较（仅有相对天数或月日的样本照常参加内容对照，不补成零点）。")
    else:
        if len(dated) == len(timed):
            count_text = f"{len(timed)} / {total} 篇"
        else:
            count_text = f"周几 {len(dated)} / {total} 篇、时段 {len(timed)} / {total} 篇"
        if not has_split:
            basis = f"未分组样本 {count_text}"
            tail_biased = False
            caveats.append("样本未形成可比的高低两组，上表仅供参考。")
        elif total_m > 0 and act_m * 2 >= total_m:
            basis = f"全量可计分候选 {count_text}（较高组 {act_h} · 中间候选 {act_m} · 较低组 {act_l}）"
            tail_biased = False
        elif total_m > 0:
            basis = f"有效样本 {count_text}（较高组 {act_h} · 中间候选 {act_m}/{total_m} · 较低组 {act_l}）"
            tail_biased = True
            caveats.append("中间候选大多缺少发布时间，上表主要统计了高低两组，不能据此推算爆款率。")
        else:
            basis = f"入选高低两组 {count_text}（较高组 {act_h} · 较低组 {act_l}）"
            tail_biased = True
            caveats.append("上表只统计了入选的高低两组，不能据此推算爆款率；只有高低两端时，篇数差一两篇就可能让中位数变化很大。")

        if not enough:
            caveats.append("带准确发布时间的样本偏少，暂不足以据此判断哪天或哪个时段更好。")
        if dated and not timed:
            caveats.append("本批样本只有发布日期、没有具体时刻，因此只列周几，未按一天中的时段统计（不补成零点）。")
        elif excluded_parts:
            caveats.append("未纳入时段：" + "、".join(excluded_parts) + "。")

    return dict(
        tz=tz_label, total=total, dated=len(dated), timed=len(timed),
        enough=enough, has_split=has_split, show_middle=show_middle,
        tail_biased=tail_biased, basis=basis,
        weekdays=weekdays, slots=slots, caveats=caveats,
    )


def print_bucket_table(title, rows, timing):
    print(title)
    for row in rows:
        med = "—" if row["median"] is None else f"{row['median']:.2f}"
        split = ""
        if timing["has_split"] and row["n"]:
            if timing["show_middle"]:
                split = f"  高 {row['h']} / 中 {row['m']} / 低 {row['l']}"
            else:
                split = f"  高 {row['h']} / 低 {row['l']}"
        hint = f"  （提示：{'；'.join(row['_hints'])}）" if row["_hints"] else ""
        print(f"  {row['name']:<8}  {row['n']:>3} 篇  中位数 {med:>8}{split}{hint}")


def print_timing(timing):
    print(f"发布时间（{timing['tz']}）｜{timing['basis']}")
    if timing["dated"]:
        print_bucket_table(f"按周几（{timing['dated']} 篇）", timing["weekdays"], timing)
    if timing["timed"]:
        print_bucket_table(f"按时段（{timing['timed']} 篇）", timing["slots"], timing)
    for note in timing["caveats"]:
        print("  说明：" + note)


def clean_timing(timing):
    cleaned = dict(timing)
    cleaned["weekdays"] = [{k: v for k, v in r.items() if not k.startswith("_")} for r in timing["weekdays"]]
    cleaned["slots"] = [{k: v for k, v in r.items() if not k.startswith("_")} for r in timing["slots"]]
    return cleaned


def embed(root, name):
    if not name:
        return ""
    path = (root / name).resolve()
    mime = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp", ".avif": "avif"}
    kind = mime.get(path.suffix.lower())
    if not kind or root not in path.parents or not path.is_file():
        print(f"首图不可用，请检查路径或格式：{name}", file=sys.stderr)
        return ""
    return f"data:image/{kind};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def clean_row(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


def build(source):
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    groups, summary, rule, timing = select(data)
    print(summary, rule)
    columns, counts, names = [], [], {}
    for prefix, label, rows in groups:
        freq, known = Counter(), 0
        scores = [row["score"] for row in rows if row["score"] is not None]
        mid = f" · 中位数 {median(scores):.2f}" if scores else ""
        heading = f"{label} {len(rows)} 篇{mid}"
        print(heading)
        for i, row in enumerate(rows, 1):
            row["ref"] = f"{prefix}{i:02d}"
            score = "未计分" if row["score"] is None else f'{row["score"]:.2f}'
            when_parts = [p for p in (row["weekday"], row["slot"]) if p]
            when_hint = f" [{' '.join(when_parts)}]" if when_parts else ""
            print(row["ref"], score, row["id"] + when_hint, row["title"])
            if row.get("tags") is not None:
                known += 1
                tags = {t.strip().lstrip("#＃").strip() for t in row["tags"]}
                for tag in sorted(tags):
                    if tag:
                        names.setdefault(tag.casefold(), "#" + tag)
                freq.update({t.casefold() for t in tags if t})
        columns.append(dict(heading=heading, rows=[clean_row(r) for r in rows], known=known))
        counts.append(freq)
    tags = [[label, *(c[key] for c in counts)] for key, label in names.items()]
    tags.sort(key=lambda item: -sum(item[1:]))
    print("标签按篇去重，已知标签的图文篇数", [c["known"] for c in columns])
    for tag in tags:
        print(*tag)
    print_timing(timing)

    if not data.get("report"):
        return
    report = data["report"]
    refs = {r["ref"] for col in columns for r in col["rows"]}
    cited = re.findall(r"(?<![a-zA-Z0-9])[HLMU]\d{2}(?![a-zA-Z0-9])", "\n".join(report.values()))
    if set(cited) - refs:
        raise ValueError(f"报告引用的编号不存在：{sorted(set(cited) - refs)}")
    for col in columns:
        for row in col["rows"]:
            row["cover"] = embed(source.parent, row["cover"])
    label = "日均赞" if data.get("metric") == "likes" else "日均加权分"
    payload = dict(topic=data["topic"], scope=data["scope"], report=report, columns=columns, label=label,
                   summary=summary, rule=rule, tags=tags, timing=clean_timing(timing), cited=cited)
    # 外部笔记作为纯数据嵌入，避免正文里的结束标签截断脚本。
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).resolve().parents[1] / "assets" / "report.html"
    output = source.with_name("同题调研.html")
    output.write_text(template.read_text(encoding="utf-8").replace("__DATA__", raw), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法：python report.py 样本.json")
    build(Path(sys.argv[1]).resolve())

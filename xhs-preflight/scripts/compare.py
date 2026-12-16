"""对照同账号、同系列、同龄笔记。只读 CSV，按独立选题汇总，不输出限流标签。"""

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

KEYS = ("account", "series", "topic", "note", "hours")
COUNTS = ("impressions", "views")
RATES = ("ctr", "nonfan_share", "retention_5s")


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        if not set(KEYS) <= set(columns) or not set(COUNTS + RATES) & set(columns):
            raise ValueError("缺少账号、系列、选题、笔记、观察小时或指标列")
        if len(columns) != len(set(columns)):
            raise ValueError("表头重复")
        seen = set()
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"第 {reader.line_num} 行列数不符")
            row = {k: v.strip() for k, v in row.items()}
            if not all(row[key] for key in KEYS):
                raise ValueError(f"第 {reader.line_num} 行缺关键字段")
            for key in ("hours", *COUNTS, *RATES):
                value = row.get(key)
                if not value and key != "hours":
                    row[key] = None
                    continue
                try:
                    number = int(value) if key in COUNTS else float(value)
                except ValueError:
                    raise ValueError(f"第 {reader.line_num} 行 {key} 需为数值") from None
                if (not math.isfinite(number) or number < 0 or
                        (key == "hours" and number == 0) or (key in RATES and number > 1)):
                    raise ValueError(f"第 {reader.line_num} 行 {key} 超出范围")
                row[key] = number
            identity = row["account"], row["note"], row["hours"]
            if identity in seen:
                raise ValueError(f"第 {reader.line_num} 行重复登记同一笔记的同龄数据")
            seen.add(identity)
            yield row


def compare(rows, account, note, hours):
    # 文件按实际发布时间从早到晚排列，同一笔记可有多个观察时点。
    history = []
    for row in rows:
        if row["account"] != account or row["hours"] != hours:
            continue
        if row["note"] == note:
            current = row
            break
        history.append(row)
    else:
        raise ValueError("没有匹配目标账号、笔记和时长的记录")

    peers = [r for r in history if r["series"] == current["series"]
             and r["topic"] != current["topic"]]
    metrics = {}
    for key in COUNTS + RATES:
        value = current[key]
        if value is None:
            continue
        groups = defaultdict(list)
        for r in peers:
            if r[key] is not None:
                groups[r["topic"]].append(r[key])
        baseline = statistics.median(statistics.median(g) for g in groups.values()) if groups else None
        item = dict(current=value, topics=len(groups),
                    median=round(baseline, 8) if baseline is not None else None)
        if key in RATES:
            item["delta_pp"] = None if baseline is None else round((value - baseline) * 100, 3)
        else:
            item["ratio"] = round(value / baseline, 4) if baseline else None
        metrics[key] = item
    if not metrics:
        raise ValueError("目标笔记没有填写任何指标")
    return dict(hours=hours, peer_notes=len(peers), metrics=metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--account", required=True)
    parser.add_argument("--note", required=True)
    parser.add_argument("--hours", type=float, required=True)
    args = parser.parse_args()
    try:
        result = compare(list(read_rows(args.csv)), args.account, args.note, args.hours)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

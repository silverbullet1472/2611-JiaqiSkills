"""通过思源 Kernel API 读取、预览和更新资产负债快照。"""
import argparse
import datetime as dt
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sys
import urllib.request

NAMES = ('微信', '支付宝', '银行', '股票', '花呗', '白条')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def checked_float(raw):
    value = float(raw)
    require(Decimal(raw) == Decimal(str(value)), '小数转换会丢失精度')
    return value


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'JSON 对象包含重复字段')
    return result


DECODER = json.JSONDecoder(parse_float=checked_float, object_pairs_hook=unique_fields)


def money(value):
    require(type(value) in (int, float), '金额必须是数值')
    number = Decimal(str(value))
    require(number.is_finite() and number == number.quantize(Decimal('0.01')), '金额须为有限数且最多两位小数')
    return value


def date_key(value):
    require(isinstance(value, str), '日期必须是字符串')
    parts = value.split('-')
    require(len(parts) == 3, '日期格式无效')
    year, month, day = map(int, parts)
    return dt.date(year + 2000 if year < 100 else year, month, day)


def code_body(markdown):
    match = re.fullmatch(r'```echarts\s*\n([\s\S]*?)\n```(?:\s*\{:[^\n]*\})?\s*', markdown)
    require(match is not None, '不是预期的单个 ECharts 代码块')
    return match.group(1)


def parse(markdown):
    code = code_body(markdown)
    base = list(re.finditer(r'const\s+baseSeries\s*=\s*', code))
    axis = list(re.finditer(r'"xAxis"\s*:\s*\{[^{}]*?"data"\s*:\s*', code))
    require(len(base) == len(axis) == 1, '图表结构不受支持：需要唯一 baseSeries 和 xAxis.data')
    require(re.search(r'baseSeries\s*\.\s*reduce\s*\(', code) and '"结余"' in code,
            '未找到预期的动态结余结构')
    series, end_s = DECODER.raw_decode(code[base[0].end():])
    labels, end_a = DECODER.raw_decode(code[axis[0].end():])
    require(isinstance(series, list) and len(series) == 6, '基础账户应为六项')
    require(all(isinstance(s, dict) for s in series), '账户结构无效')
    require({s.get('name') for s in series} == set(NAMES), '账户名缺失、重复或改变')
    require(isinstance(labels, list) and len(labels) > 0, '日期数组为空或无效')
    dates = [date_key(x) for x in labels]
    require(len(set(dates)) == len(dates) and dates == sorted(dates), '历史日期重复或乱序')
    for s in series:
        require(isinstance(s.get('data'), list) and len(s['data']) == len(labels), '账户与日期长度不一致')
        for value in s['data']:
            money(value)
            require(value <= 0 if s['name'] in NAMES[4:] else value >= 0, '历史金额正负号异常')
    return code, series, labels, [(base[0].end(), base[0].end()+end_s), (axis[0].end(), axis[0].end()+end_a)]


def summary(series, labels, index=-1):
    values = {s['name']: s['data'][index] for s in series}
    net = sum((Decimal(str(v)) for v in values.values()), Decimal(0))
    return {'date': labels[index], 'values': values, 'net': float(net), 'periods': len(labels)}


def transform(markdown, entry):
    require(isinstance(entry, dict), '输入应为 JSON 对象')
    require(set(entry) <= {'date', 'mode', 'values', 'carry_forward'}, '输入包含未知字段')
    require(re.fullmatch(r'\d{4}-\d{2}-\d{2}', entry.get('date', '')) is not None, '输入日期须为 YYYY-MM-DD')
    target = dt.date.fromisoformat(entry['date'])
    require(2000 <= target.year <= 2099, '两位年份的图表仅支持 2000 至 2099 年')
    mode = entry.get('mode', 'append')
    require(mode in ('append', 'correct'), 'mode 只能是 append 或 correct')
    named = entry.get('values')
    require(isinstance(named, dict) and named and set(named) <= set(NAMES), '金额须为非空账户映射，不能有未知账户')
    require(type(entry.get('carry_forward', True)) is bool, 'carry_forward 必须是布尔值')
    code, series, labels, spans = parse(markdown)
    dates = [date_key(x) for x in labels]
    if mode == 'append':
        require(target not in dates, '该日期已存在；明确修正时使用 correct')
        require(target > dates[-1], '新增日期必须晚于最后一期')
        require(set(named) == set(NAMES) or entry.get('carry_forward', True) is True, '已禁用沿用时必须提供全部账户金额')
        index = len(labels)
        labels.append(target.strftime('%y-%m-%d'))
        for s in series:
            s['data'].append(s['data'][-1])
    else:
        require(target in dates, '要修正的日期不存在')
        index = dates.index(target)
    for s in series:
        name = s['name']
        if name in named:
            value = money(named[name])
            if name in NAMES[4:]:
                value = -abs(value)
            else:
                require(value >= 0, '资产金额不能为负数')
            s['data'][index] = value
    for (start, end), value in sorted(zip(spans, (series, labels)), reverse=True):
        code = code[:start] + dump(value) + code[end:]
    # 沿用原围栏和块属性，只替换代码正文。
    result = markdown.replace(code_body(markdown), code, 1)
    parse(result)
    report = summary(series, labels, index)
    report['unchanged_accounts'] = [n for n in NAMES if n not in named]
    return result, report


class Client:
    def __init__(self, port):
        require(1 <= port <= 65535, '端口无效')
        self.port = port

    def post(self, endpoint, payload):
        headers = {'Content-Type': 'application/json'}
        token = os.environ.get('SIYUAN_API_TOKEN')
        if token:
            headers['Authorization'] = 'Token ' + token
        request = urllib.request.Request(f'http://127.0.0.1:{self.port}/api/{endpoint}', data=dump(payload).encode('utf-8'), headers=headers)
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
        require(result.get('code') == 0, f"思源接口 {endpoint} 失败：{result.get('msg')}")
        return result['data']

    def read(self, doc):
        require(re.fullmatch(r'\d{14}-[a-z0-9]{7}', doc) is not None, '文档 ID 无效')
        rows = self.post('query/sql', {'stmt': f"select id,type,count(*) over() as total from blocks where root_id='{doc}' and type in ('d','c')"})
        require(any(b['id'] == doc and b['type'] == 'd' for b in rows), '目标文档不存在')
        require(len(rows) == int(rows[0]['total']), '查询结果被截断，无法确认图表唯一性')
        charts = []
        for row in rows:
            if row['type'] == 'c':
                text = self.post('block/getBlockKramdown', {'id': row['id']})['kramdown']
                if text.startswith('```echarts'):
                    charts.append((row['id'], text))
        require(len(charts) == 1, '需要唯一的 ECharts 图表，请检查目标文档')
        parse(charts[0][1])
        return charts[0]


def apply_plan(client, doc, plan, backup_dir):
    require(plan['doc'] == doc and plan['port'] == client.port, '计划目标与当前连接不一致')
    after, report = transform(plan['before'], plan['entry'])
    block, before = client.read(doc)
    require(block == plan['block'] and before == plan['before'], '图表已变化，请重新预览')
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / (block + '-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.json')
    backup.write_text(dump({'doc': doc, 'block': block, 'before': before, 'after': after}), encoding='utf-8')
    try:
        client.post('block/updateBlock', {'id': block, 'dataType': 'markdown', 'data': after})
        new_block, actual = client.read(doc)
        require(new_block == block and code_body(actual) == code_body(after), '写后核验失败：代码或块 ID 不一致')
    except Exception as error:
        raise RuntimeError(f'写入结果未确认，停止重试；先重新读取。备份：{backup}；原因：{error}') from error
    return {**report, 'verified': True, 'backup': str(backup), 'url': f'siyuan://blocks/{doc}'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=6806)
    parser.add_argument('--doc', help='覆盖本机配置的账本文档 ID')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('read')
    prepare = sub.add_parser('prepare')
    prepare.add_argument('--input', required=True)
    prepare.add_argument('--plan', required=True)
    apply = sub.add_parser('apply')
    apply.add_argument('--plan', required=True)
    args = parser.parse_args()
    if args.doc is None:
        config = Path.home()/'.config'/'siyuan'/'ledger-doc-id'
        require(config.is_file(), '请用 --doc 指定已确认的账本文档 ID，或配置 ~/.config/siyuan/ledger-doc-id')
        args.doc = config.read_text(encoding='utf-8-sig').strip()
    client = Client(args.port)
    if args.command == 'apply':
        plan = DECODER.decode(Path(args.plan).read_text(encoding='utf-8-sig'))
        print(dump(apply_plan(client, args.doc, plan, Path.home()/'.codex'/'siyuan-backups')))
        return
    block, before = client.read(args.doc)
    if args.command == 'read':
        _, series, labels, _ = parse(before)
        print(dump({'doc': args.doc, 'block': block, 'dates': labels, **summary(series, labels)}))
        return
    entry = DECODER.decode(Path(args.input).read_text(encoding='utf-8-sig'))
    _, report = transform(before, entry)
    plan = {'port': args.port, 'doc': args.doc, 'block': block, 'before': before, 'entry': entry}
    path = Path(args.plan)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(plan), encoding='utf-8')
    print(dump({**report, 'written_to_siyuan': False, 'plan': str(path.resolve())}))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    try:
        main()
    except Exception as error:
        print(f'错误：{error}', file=sys.stderr)
        sys.exit(1)

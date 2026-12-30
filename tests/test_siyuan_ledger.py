"""虚构的双期快照。所有内核请求均由模拟对象处理。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from siyuan.scripts import ledger


DOC = '20260101000000-doc0001'
BLOCK = '20260101000001-abc0001'
FORMULA = 'const net = baseSeries[0].data.map((_, i) => baseSeries.reduce((v, s) => v + s.data[i], 0));'
CHART = '''```echarts
const baseSeries = [
  {"name":"微信","data":[1,10],"itemStyle":{"color":"red"}},
  {"name":"支付宝","data":[2,20]},
  {"name":"银行","data":[3,30]},
  {"name":"股票","data":[4,40]},
  {"name":"花呗","data":[-5,-50]},
  {"name":"白条","data":[-6,-60]}
];
''' + FORMULA + '''
option = {"xAxis":{"data":["26-01-01","26-01-02"]},"series":[...baseSeries,{"name":"结余","data":net}]};
```
{: id="''' + BLOCK + '''"}'''
ENTRY = {'date': '2026-01-03', 'values': {'微信': 0.1, '花呗': 0.2, '白条': -0.03}}


class SnapshotTests(unittest.TestCase):
    def test_append(self):
        after, report = ledger.transform(CHART, ENTRY)
        self.assertEqual(report['values'], {'微信': 0.1, '支付宝': 20, '银行': 30,
                                            '股票': 40, '花呗': -0.2, '白条': -0.03})
        self.assertEqual(report['net'], 89.87)
        self.assertCountEqual(report['unchanged_accounts'], ['支付宝', '银行', '股票'])
        _, series, dates, _ = ledger.parse(after)
        self.assertEqual(dates, ['26-01-01', '26-01-02', '26-01-03'])
        self.assertEqual(series[0]['itemStyle'], {'color': 'red'})
        self.assertIn(FORMULA, after)
        self.assertTrue(after.endswith('{: id="' + BLOCK + '"}'))

    def test_ambiguous_json(self):
        for raw in ['{"微信":1,"微信":2}', '{"银行":0.10000000000000001}']:
            with self.assertRaises(ValueError):
                ledger.DECODER.decode(raw)

    def test_correct_history(self):
        after, report = ledger.transform(CHART, {
            'mode': 'correct', 'date': '2026-01-01', 'values': {'微信': 1.01}})
        self.assertEqual(report['net'], -0.99)
        _, series, dates, _ = ledger.parse(after)
        self.assertEqual(len(dates), 2)
        self.assertEqual([s['data'] for s in series],
                         [[1.01, 10], [2, 20], [3, 30], [4, 40], [-5, -50], [-6, -60]])

    def test_reject_invalid_entries(self):
        for change in ({'date': '2026-01-02'}, {'mode': 'correct'}, {'carry_forward': False},
                       {'values': {'银行': -1}}, {'values': {'白条': 1.001}},
                       {'values': {'股票': True}}, {'values': {'微信': float('nan')}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ledger.transform(CHART, {**ENTRY, **change})

    def test_reject_invalid_chart(self):
        for old, new in [('26-01-02', '26-01-01'), ('[1,10]', '[1]'), ('股票', '银行'),
                         ('[-5,-50]', '[-5,50]'), ('xAxis', 'yAxis'), (FORMULA, '')]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                ledger.transform(CHART.replace(old, new), ENTRY)

    def test_reject_multiple_charts(self):
        client = ledger.Client(6806)
        client.post = Mock(side_effect=[
            [{'id': DOC, 'type': 'd', 'total': 3}, {'id': BLOCK, 'type': 'c'},
             {'id': '20260101000002-abc0002', 'type': 'c'}],
            {'kramdown': CHART}, {'kramdown': CHART}])
        with self.assertRaises(ValueError):
            client.read(DOC)


class WriteTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.backups = Path(temp.name)
        self.client = Mock(port=6806)
        self.plan = {'port': 6806, 'doc': DOC, 'block': BLOCK, 'before': CHART, 'entry': ENTRY}

    def apply(self):
        return ledger.apply_plan(self.client, DOC, self.plan, self.backups)

    def test_stale_plan(self):
        for current in [(BLOCK, CHART.replace('red', 'blue')), ('20260101000002-abc0002', CHART)]:
            self.client.read.return_value = current
            with self.assertRaises(ValueError):
                self.apply()
            self.client.post.assert_not_called()

    def test_backup_and_verify(self):
        after, _ = ledger.transform(CHART, ENTRY)
        self.client.read.side_effect = [(BLOCK, CHART), (BLOCK, after)]

        def update(endpoint, payload):
            self.assertEqual(endpoint, 'block/updateBlock')
            self.assertEqual(payload['id'], BLOCK)
            self.assertEqual(payload['data'], after)
            backup, = self.backups.glob('*.json')
            self.assertEqual(json.loads(backup.read_text(encoding='utf-8'))['before'], CHART)

        self.client.post.side_effect = update
        report = self.apply()
        self.assertTrue(report['verified'])
        self.assertEqual(self.client.read.call_count, 2)
        self.client.post.assert_called_once()

    def test_unchanged_readback_is_failure(self):
        self.client.read.return_value = (BLOCK, CHART)
        with self.assertRaises(RuntimeError):
            self.apply()
        self.client.post.assert_called_once()

    def test_timeout_never_resubmits(self):
        self.client.read.return_value = (BLOCK, CHART)
        self.client.post.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            self.apply()
        self.client.post.assert_called_once()


if __name__ == '__main__':
    unittest.main()

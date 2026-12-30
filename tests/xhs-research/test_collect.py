"""离线回归，运行 uv run --offline --with pillow python -B tests/xhs-research/test_collect.py。"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "xhs-research" / "scripts" / "collect.py"


def nid(i):
    return f"{i:024x}"


def note(i, **changes):
    return dict({"id": nid(i), "title": f"样本 {i}", "author": "作者", "stats": [i, 0, 0],
                 "published_at": "2026-12-24T11:00+08:00", "collected_at": "2026-12-25T11:00+08:00"}, **changes)


class Collection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)

    def cli(self, cmd, *args, payload=None):
        call = [sys.executable, "-B", "-X", "utf8", str(SCRIPT), cmd, "--dir", str(self.out), *args]
        if payload is not None:
            call.append("-")
        result = subprocess.run(call, input=json.dumps(payload), capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def read(self, name=".work/pending.json"):
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def rank(self, count=100):
        self.cli("rank", "--now", "2026-12-26T12:00+08:00",
                 payload=[{"id": nid(i), "likes": i, "query": "主题"} for i in range(count)])
        return self.read()["remaining_ids"]

    def build(self, refs):
        path = self.out / "report.json"
        path.write_text(json.dumps({"结论": refs}), encoding="utf-8")
        self.cli("patch-report", "--report-file", str(path), "--build")
        html = (self.out / "同题调研.html").read_text(encoding="utf-8")
        return json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])

    def test_queue_and_report(self):
        ids = self.rank()
        self.assertEqual(ids, [nid(i) for i in [*range(99, 69, -1), *range(30)]])
        self.cli("ingest", payload=[note(i) for i in [*range(99, 70, -1), *range(29), 1]])
        self.assertEqual(self.read()["remaining_ids"], [nid(70), nid(29)])
        self.cli("ingest", payload={"notes": [note(70), note(29)]})
        self.assertTrue(self.read()["target_done"])
        self.assertEqual(self.rank(), [])
        self.assertEqual([len(c["rows"]) for c in self.build("H30 L30")["columns"]], [30, 30])

    def test_failures_and_reserves(self):
        self.rank()
        self.cli("ingest", payload={"empty_ids": [nid(0)], "notes": [
            note(99, published_at=None), note(98, days=35, published_at=None), note(1, stats=[None, 0, 0])]})
        remaining = self.rank()
        self.assertEqual(len(remaining), 60)
        self.assertEqual(set(remaining), {nid(i) for i in [*range(68, 98), *range(2, 32)]})
        self.cli("ingest", "--skip-ids", nid(97))
        self.assertIn(nid(67), self.read()["remaining_ids"])
        self.assertNotIn(nid(97), self.rank())

    def test_missing_saves_and_ties(self):
        self.assertEqual(len(self.rank(60)), 60)
        notes = [note(i) for i in range(60)]
        notes[30]["stats"] = [29, None, 0]
        self.cli("ingest", payload=notes)
        self.assertEqual(self.read("样本.json")["metric"], "likes")
        self.assertEqual(self.read()["scored"], 60)
        data = self.build("M01 H29 L29")
        self.assertEqual([len(c["rows"]) for c in data["columns"]], [29, 29, 2])
        self.assertEqual(len({r["id"] for c in data["columns"] for r in c["rows"]}), 60)

    def test_shortage_and_existing_sample(self):
        self.assertEqual(len(self.rank(59)), 59)
        self.cli("ingest", payload=[note(i) for i in range(59)])
        self.assertFalse(self.read()["target_done"])
        self.assertEqual(self.read()["missing"], 1)
        self.assertEqual(len(self.rank(100)), 1)
        self.cli("ingest", payload=[note(123)])
        self.assertEqual(self.rank(100), [])

    def test_stop_survives_cleanup(self):
        self.rank()
        self.cli("ingest", payload={"value": {"stop_reason": "rate_limited", "notes": [note(1)]}})
        self.assertEqual(self.read()["remaining_ids"], [])
        self.assertEqual(self.read("采集停止.json")["reason"], "rate_limited")
        self.assertEqual(self.read("样本.json")["notes"][0]["id"], nid(1))
        self.cli("clean")
        self.assertEqual(self.rank(), [])
        self.assertTrue(self.read()["stopped"])

    def test_archive_window_and_explicit_metric(self):
        self.rank()
        self.cli("ingest", "--metric", "weighted", payload=[
            note(1, stats=[1, None, 2]),
            note(2, published_at="2026-10-11T11:00+08:00", collected_at="2026-10-12T11:00+08:00"),
            note(3)])
        self.assertEqual(self.read()["scored"], 1)
        self.assertEqual(len(self.rank()), 59)
        self.assertEqual(self.read("样本.json")["metric"], "weighted")

    def test_reuse_list_after_skips(self):
        self.rank()
        self.cli("ingest", "--skip-ids", ",".join(nid(i) for i in range(20)))
        self.assertFalse(self.read()["target_done"])
        self.assertEqual(len(self.rank()), 60)

    def test_stop_before_any_detail(self):
        self.cli("ingest", "--stop", "blocked")
        self.assertFalse((self.out / "样本.json").exists())
        self.assertEqual(self.rank(), [])

    def test_covers_to_html(self):
        from PIL import Image
        self.rank(60)
        screen = self.out / "view.png"
        img = Image.new("RGB", (1200, 800), "white")
        img.paste("blue", (100, 80, 500, 680))
        img.save(screen)
        rect = dict(x=50, y=40, width=200, height=300, viewportWidth=600, viewportHeight=400)
        positions = {"targets": [dict(id=nid(59), coverRect=rect), dict(id=nid(1), coverRect=None)]}
        meta = self.out / "targets.json"
        meta.write_text(json.dumps(positions), encoding="utf-8")
        self.cli("covers", "--screenshot", str(screen), "--rects", str(meta))
        with Image.open(self.out / "首图" / f"{nid(59)}.png") as cover:
            self.assertEqual(cover.size, (400, 600))
            self.assertEqual(cover.getcolors(), [(240000, (0, 0, 255))])
        url = "https://www.xiaohongshu.com/explore/" + nid(59) + "?xsec_token=test&xsec_source=test"
        self.cli("ingest", payload=[note(i) for i in range(59)] + [note(59, note_url=url)])
        self.cli("sheets")
        for group in "HL":
            self.assertTrue((self.out / ".work" / f"covers_{group}.png").is_file())
        first = self.build("H01 L01")["columns"][0]["rows"][0]
        self.assertTrue(first["cover"].startswith("data:image/png;base64,"))
        self.assertEqual(first["note_url"], url)


if __name__ == "__main__":
    unittest.main()

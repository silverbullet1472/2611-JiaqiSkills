"""将自带全部页面样式的 2.1 自由画布稿转换为同目录副本。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v2_runtime.render_html.canvas_assembler import reject_legacy_placeholders


def migrate(source: Path) -> Path:
    deck = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(deck, dict) or deck.get("schema_version") != "2.1":
        raise ValueError("只接受 Schema 2.1 自由画布稿。")
    slides = deck.get("slides")
    if not isinstance(slides, list) or not slides:
        raise ValueError("稿件缺少页面。")
    for page, slide in enumerate(slides, 1):
        if not isinstance(slide, dict) or not isinstance(slide.get("body_html", ""), str):
            raise ValueError(f"第 {page} 页结构无效。")
        if slide.pop("tools", {}) != {}:
            raise ValueError(f"第 {page} 页包含旧 tools 数据，需先改写为自由画布。")
        try:
            reject_legacy_placeholders(slide.get("body_html", ""))
        except ValueError as exc:
            raise ValueError(f"第 {page} 页：{exc}") from exc
    deck["schema_version"] = "2.2"
    target = source.with_name(source.stem + ".2.2.json")
    with target.open("x", encoding="utf-8") as out:
        json.dump(deck, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    try:
        target = migrate(args.source)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"已写入 {target}。请运行 validate 并预览，核对页内 CSS 是否完整。")

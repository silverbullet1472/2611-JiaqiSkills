"""用随包 Three.js 和本地 Chromium 将制作阶段的独立场景渲染为 PNG。"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from PIL import Image

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS.parent))
from v2_runtime.core.env_check import find_browser_executable  # noqa: E402


def module_url(source: bytes) -> str:
    return "data:text/javascript;base64," + base64.b64encode(source).decode("ascii")


def scene_page(scene: Path, width: int, height: int) -> str:
    # 用内嵌模块解决 file:// 的跨文件导入限制，无需服务器或放宽浏览器安全选项。
    lib = TOOLS / "three"
    core = module_url((lib / "three.core.min.js").read_bytes())
    module = (lib / "three.module.min.js").read_bytes()
    three = module_url(module.replace(b"./three.core.min.js", core.encode("ascii")))
    model = module_url(scene.read_bytes())
    return f"""<!doctype html><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-local' data:; img-src data: blob:">
<pre id="result"></pre><script type="module" nonce="local">
const report = document.getElementById('result');
try {{
  const THREE = await import('{three}');
  const {{default: build}} = await import('{model}');
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('webgl2', {{alpha:true, antialias:true, preserveDrawingBuffer:true}});
  if (!context) throw Error('浏览器不支持或未启用 WebGL 2');
  const renderer = new THREE.WebGLRenderer({{canvas, context, alpha:true}});
  renderer.setSize({width}, {height}, false);
  const scene = new THREE.Scene();
  const camera = await build(THREE, scene, renderer);
  if (!camera?.isCamera) throw Error('场景函数应返回相机');
  renderer.render(scene, camera);
  const png = canvas.toDataURL('image/png');
  if (context.isContextLost()) throw Error('渲染上下文丢失，请降低分辨率后重试');
  report.textContent = JSON.stringify({{png}});
}} catch (err) {{
  report.textContent = JSON.stringify({{error:String(err)}});
}}
document.querySelector('script').remove();
</script>"""


def render(scene: Path, output: Path, width: int, height: int) -> None:
    if output.suffix.lower() != ".png" or output.resolve() == scene.resolve():
        raise ValueError("请将结果另存为 PNG 文件")
    if not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > 16777216:
        raise ValueError("宽高各限 1–8192 像素，总像素数不超过 16777216")
    browser = find_browser_executable()
    if not browser:
        raise RuntimeError("未找到支持 WebGL 2 的 Chromium 浏览器")
    with tempfile.TemporaryDirectory(prefix="ppt_three_") as folder:
        page = Path(folder) / "render.html"
        page.write_text(scene_page(scene, width, height), encoding="utf-8")
        run = subprocess.run(
            [browser, "--headless=new", f"--user-data-dir={folder}/profile",
             "--disable-background-networking", "--virtual-time-budget=5000", "--dump-dom", page.as_uri()],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
        )
    match = re.search(r'<pre id="result">(.+?)</pre>', run.stdout, re.S)
    if run.returncode or not match:
        raise RuntimeError(f"浏览器未返回渲染结果（{run.returncode}）{run.stderr[-350:]}")
    result = json.loads(html.unescape(match[1]))
    if "error" in result:
        raise RuntimeError(result["error"])
    image = base64.b64decode(result["png"].removeprefix("data:image/png;base64,"), validate=True)
    with Image.open(io.BytesIO(image)) as im:
        if im.format != "PNG" or im.size != (width, height) or not im.getbbox():
            raise ValueError("画面为空或尺寸不符，请检查物体、相机和画幅")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path, help="本次绘制的可信 JS 模块")
    parser.add_argument("output", type=Path, help="输出 PNG 路径")
    parser.add_argument("--width", type=int, default=2400)
    parser.add_argument("--height", type=int, default=1350)
    args = parser.parse_args()
    try:
        render(args.scene, args.output, args.width, args.height)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Three.js 渲染失败：{exc}\n")
    print(args.output)

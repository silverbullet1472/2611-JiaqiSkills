# -*- coding: utf-8 -*-
"""网信中心 PPT Skill · 统一命令行入口（`cli.py`）。

6 个标准子命令（沿用 v1 统一入口，内核全面升级至 v2 自由画布 + 双层硬门禁 + 档位 2 原生混合编译）：
  1. `python cli.py init [--no-download] [--profiles-dir <dir>] [--json]`
  2. `python cli.py ingest [<input_paths...>] --out <work_dir> [--template <tpl.pptx>] [--school <name>] [--no-profile] [--json]`
  3. `python cli.py profile <list|show|save|set-default|delete> [...]`
  4. `python cli.py lint <storyline.md> [--base-dir <dir>] [--lang zh|en|bilingual] [--json]`
  5. `python cli.py validate <deck.json> [--no-edge | --render-dir <dir>] [--navs 1] [--json]`
  6. `python cli.py export <deck.json> --out <output_dir> [--formats all|html,native_pptx,image_pptx,word] [--image-res 4k|2k] [--no-embed-fonts] [--json]`
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

SKILL_ROOT = pathlib.Path(__file__).resolve().parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))


def _maybe_reexec_in_venv() -> None:
    """若当前 Python 缺少核心依赖，自动切换到本地 / v1 共享 / 用户缓存隔离 `.venv`。"""
    if os.environ.get("LINPING_UNI_PPT_REEXEC") == "1" or os.environ.get("ACADEMIC_PPT_REEXEC") == "1":
        return
    from v2_runtime.core.env_check import REQUIRED_PACKAGES

    if all(importlib.util.find_spec(mod) is not None for mod, _ in REQUIRED_PACKAGES):
        return

    candidates: List[pathlib.Path] = []
    env_py = (os.environ.get("LINPING_UNI_PPT_PYTHON") or os.environ.get("ACADEMIC_PPT_PYTHON") or "").strip()
    if env_py:
        candidates.append(pathlib.Path(env_py))

    venv_roots = (
        SKILL_ROOT / ".venv",
        pathlib.Path.home() / ".wangxin-presentation" / ".venv",
        pathlib.Path.home() / ".linping-uni-ppt" / ".venv",
        pathlib.Path.home() / ".academic-ppt-skill" / ".venv",
    )
    for base in venv_roots:
        candidates.append(base / "Scripts" / "python.exe")
        candidates.append(base / "bin" / "python")

    cur_exe = pathlib.Path(sys.executable).resolve()
    for cand in candidates:
        if cand.exists() and cand.resolve() != cur_exe:
            env = dict(os.environ)
            env["LINPING_UNI_PPT_REEXEC"] = "1"
            rc = subprocess.run(
                [str(cand), str(pathlib.Path(__file__).resolve()), *sys.argv[1:]],
                env=env,
            )
            raise SystemExit(rc.returncode)


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _print_json(data: Dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _parse_navs(raw: str) -> Tuple[int, ...]:
    out: List[int] = []
    for tok in str(raw or "1").split(","):
        tok = tok.strip()
        if not tok:
            continue
        val = int(tok)
        if val != 1:
            raise ValueError(f"v2 导航条仅保留 Nav-1（1），收到 {val}")
        if val not in out:
            out.append(val)
    return tuple(out) if out else (1,)


def _cmd_init(args: argparse.Namespace) -> int:
    from v2_runtime import __version__
    from v2_runtime.core import env_check as EC

    report = EC.run_env_check(ensure_fonts=False)
    report["skill_version"] = __version__
    if report["missing_packages"]:
        if args.json:
            _print_json(report)
        else:
            print("[init] " + "；".join(report["blocking_issues"]))
        return 1

    from v2_runtime.core import font_manager as FM
    from v2_runtime.core.schema_v2 import WX_UNIT, WX_COLOR

    try:
        font_res = FM.ensure_static_fonts(allow_download=not args.no_download)
    except Exception as exc:
        font_res = {"available": False, "partial": False, "errors": [str(exc)]}
    report["fonts"] = font_res

    report["brand_profiles"] = {
        "profiles_dir": "", "count": 0, "default_profile": "",
        "default_school_name": WX_UNIT, "default_cover_tier": "L1",
    }

    if args.json:
        _print_json(report)
    else:
        status = "就绪" if report["ok"] else "存在缺项"
        print(f"[init] 网信中心 v{__version__} 环境体检：{status}（Python {report['python_version']}）")
        print("  - 核心 Python 依赖：全部就绪")
        print(f"  - 浏览器（Chromium 内核）：{report['browser_path'] or '未检测到'}")
        if not report.get("browser_available"):
            guide = report.get("browser_setup_guide") or {}
            if guide.get("summary"):
                print(f"    ! {guide['summary']}")
            if report.get("degraded_capabilities"):
                print(f"    ! 受影响功能：{'；'.join(report['degraded_capabilities'])}")
            for opt in guide.get("install_options") or []:
                print(f"    * 安装方式：{opt}")
            if guide.get("agent_prompt"):
                print(f"    * 可复制发给 Agent 的提示词：{guide['agent_prompt']}")
            if guide.get("fallback_option"):
                print(f"    * 兜底选项：{guide['fallback_option']}")
        print(f"  - PowerPoint COM：{'可用' if report['powerpoint_com_available'] else '未检测到'}")
        f_avail = font_res.get("available", False)
        print(
            f"  - 思源静态字体缓存：{'已就绪 (4/4)' if f_avail else '未完整缓存（导出时自动平滑降级）'} "
            f"-> {font_res.get('cache_dir', '')}"
        )
        print(f"  - 固定外壳：{WX_UNIT}（{WX_COLOR}）")

    return 0 if report["ok"] else 1


def _cmd_ingest(args: argparse.Namespace) -> int:
    from v2_runtime import ingest as ING
    from v2_runtime.core.schema_v2 import WX_UNIT, WX_COLOR

    work_dir = pathlib.Path(args.out).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    manifest = ING.ingest_inputs(list(args.input_paths or []), work_dir)
    # 模板只作为本次汇报的材料，不读写院校档案。
    if args.template:
        tpl_path = pathlib.Path(args.template)
        if not tpl_path.exists():
            err = {"ok": False, "error": f"模板文件不存在: {tpl_path}"}
            if args.json:
                _print_json(err)
            else:
                print(f"[ingest] 错误：{err['error']}", file=sys.stderr)
            return 1
        tpl_dir = work_dir / "assets" / "template_theme"
        tpl_theme = ING.extract_template_theme(tpl_path, tpl_dir)
        manifest["template_theme"] = tpl_theme
        manifest.setdefault("template_themes", []).append(tpl_theme)

    manifest["brand_assets"] = {
        "source": "wangxin-presentation", "school_name": WX_UNIT,
        "school_color": WX_COLOR, "color_family": "blue", "cover_tier": "L1",
    }
    manifest["default_school_name"] = WX_UNIT
    manifest["ok"] = not manifest["missing_paths"] and not manifest["input_errors"]

    manifest_path = work_dir / "ingest_manifest.json"
    manifest["manifest_path"] = str(manifest_path)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        _print_json(manifest)
    else:
        summ = manifest.get("summary", {})
        print(f"[ingest] 材料摄取完成 -> {manifest_path}")
        print(
            f"  - 来源文件：{summ.get('total_sources', 0)} 个 | 图片：{summ.get('total_images', 0)} 张 | "
            f"表格：{summ.get('total_tables', 0)} 张 | 含逐页稿：{'是' if summ.get('has_storyline') else '否'}"
        )
        if manifest.get("template_theme"):
            tt = manifest["template_theme"]
            print(f"  - 参考模板提色：{tt.get('brand_color')}（{tt.get('color_family')}），模板素材档位 {tt.get('cover_tier')}")
        print(f"  - 固定外壳：{WX_UNIT}（{WX_COLOR}）")
        if manifest.get("missing_paths"):
            print(f"  - 缺失路径：{', '.join(manifest['missing_paths'])}", file=sys.stderr)
        for item in manifest["input_errors"]:
            print(f"  - 未读入 {item['path']}：{item['reason']}", file=sys.stderr)

    return 0 if manifest["ok"] else 1


def _cmd_profile(args: argparse.Namespace) -> int:
    from v2_runtime.ingest import brand_profile as BP

    pdir = getattr(args, "profiles_dir", None)
    act = args.profile_action

    if act == "list":
        res = BP.list_profiles(profiles_dir=pdir)
        res["ok"] = True
        if args.json:
            _print_json(res)
        else:
            print(f"[profile] 本机品牌资产档案（{res['count']} 个）-> {res['profiles_dir']}")
            for prof in res["profiles"]:
                mark = " *默认" if prof.get("is_default") else ""
                print(
                    f"  - {prof['id']} | {prof.get('school_name')} ({prof.get('name_en') or '-'}) | "
                    f"{prof.get('brand_color')} | 档位 {prof.get('cover_tier')}{mark}"
                )
        return 0

    if act == "show":
        prof = (
            BP.get_profile(args.school, profiles_dir=pdir)
            if args.school
            else BP.get_default_profile(profiles_dir=pdir)
        )
        if prof is None:
            out = {"ok": False, "error": "未找到匹配的所属院校档案"}
            _print_json(out) if args.json else print(f"[profile] {out['error']}", file=sys.stderr)
            return 1
        out = {"ok": True, "profile": prof}
        if args.json:
            _print_json(out)
        else:
            print(f"[profile] {prof.get('school_name')}（{prof['id']}）档位 {prof.get('cover_tier')} | 校色 {prof.get('brand_color')}")
            print(f"  - 浅底校徽：{prof.get('school_logo_on_light') or '无'}")
            print(f"  - 深底校徽：{prof.get('school_logo_on_dark') or '无'}")
            print(f"  - 浅底标准字：{prof.get('school_wordmark_on_light') or '无'}")
            print(f"  - 深底标准字：{prof.get('school_wordmark_on_dark') or '无'}")
            print(f"  - 校园封面：{prof.get('cover_photo') or '无'}")
        return 0

    if act == "save":
        if not args.school:
            out = {"ok": False, "error": "profile save 必须提供 --school"}
            _print_json(out) if args.json else print(f"[profile] 错误：{out['error']}", file=sys.stderr)
            return 1
        prof = BP.save_profile(
            args.school,
            name_en=args.name_en or "",
            brand_color=args.color or "",
            logo_raw=args.logo,
            wordmark_raw=args.wordmark,
            campus_raw=args.campus,
            make_default=not bool(args.no_default),
            profiles_dir=pdir,
        )
        ok = True
        if args.logo and prof.get("logo_report") and not prof["logo_report"].get("accepted"):
            ok = False
        if args.wordmark and prof.get("wordmark_report") and not prof["wordmark_report"].get("accepted"):
            ok = False
        if args.campus and prof.get("campus_report") and not prof["campus_report"].get("accepted"):
            ok = False
        out = {"ok": ok, "profile": prof}
        if args.json:
            _print_json(out)
        else:
            print(
                f"[profile] 已保存「{prof.get('school_name')}」-> {prof.get('profile_dir')} "
                f"（档位 {prof.get('cover_tier')}，{'设为默认' if prof.get('is_default') else '非默认'}）"
            )
            for w in prof.get("warnings") or []:
                print(f"  [提示] {w}", file=sys.stderr)
        return 0 if ok else 2

    if act == "set-default":
        if not args.school:
            out = {"ok": False, "error": "profile set-default 必须提供 --school"}
            _print_json(out) if args.json else print(f"[profile] 错误：{out['error']}", file=sys.stderr)
            return 1
        prof = BP.set_default_profile(args.school, profiles_dir=pdir)
        if prof is None:
            out = {"ok": False, "error": f"未找到档案: {args.school}"}
            _print_json(out) if args.json else print(f"[profile] 错误：{out['error']}", file=sys.stderr)
            return 1
        out = {"ok": True, "profile": prof}
        if args.json:
            _print_json(out)
        else:
            print(f"[profile] 已将默认所属院校切换为「{prof.get('school_name')}」")
        return 0

    if act == "delete":
        if not args.school:
            out = {"ok": False, "error": "profile delete 必须提供 --school"}
            _print_json(out) if args.json else print(f"[profile] 错误：{out['error']}", file=sys.stderr)
            return 1
        deleted = BP.delete_profile(args.school, profiles_dir=pdir)
        out = {"ok": deleted, "school": args.school}
        if args.json:
            _print_json(out)
        else:
            print(f"[profile] {'已删除' if deleted else '未找到档案'}：{args.school}")
        return 0 if deleted else 1

    return 1


def _cmd_lint(args: argparse.Namespace) -> int:
    from v2_runtime import ingest as ING
    src = pathlib.Path(args.storyline).resolve()
    if not src.is_file():
        err = {"ok": False, "error": f"逐页稿文件不存在: {src}"}
        if args.json:
            _print_json(err)
        else:
            print(f"[lint] 错误：{err['error']}", file=sys.stderr)
        return 1

    base_dir = pathlib.Path(args.base_dir).resolve() if args.base_dir else src.parent
    md_text = src.read_text(encoding="utf-8")
    report = ING.lint_storyline(md_text, base_dir=base_dir, language=args.lang)
    report["source_path"] = str(src)

    if args.json:
        _print_json(report)
    else:
        verdict = "通过" if report["ok"] else "存在阻断项"
        print(
            f"[lint] 逐页稿体检：{verdict}（共 {report['slide_count']} 页 / "
            f"{report['section_count']} 章 / 阻断项 {len(report['blocking_errors'])} / 建议项 {len(report['suggestions'])}）"
        )
        for item in report["blocking_errors"]:
            pg = f"P{item['slide']:02d}" if item.get("slide") else "全局"
            print(f"  [阻断] {pg} {item['code']}: {item['message']}")
        for item in report["suggestions"]:
            pg = f"P{item['slide']:02d}" if item.get("slide") else "全局"
            print(f"  [建议] {pg} {item['code']}: {item['message']}")
        for gap in report["material_gaps"]:
            pages = "、".join(f"P{page:02d}" for page in gap["slides"])
            print(f"  [需补素材] {pages} {gap['description']}")

    return 0 if report["ok"] else 2


def _cmd_validate(args: argparse.Namespace) -> int:
    from v2_runtime.audit import audit_deck_v2

    src = pathlib.Path(args.deck_json).resolve()
    if not src.exists():
        err = {"ok": False, "error": f"deck.json 不存在: {src}"}
        if args.json:
            _print_json(err)
        else:
            print(f"[validate] 错误：{err['error']}", file=sys.stderr)
        return 1

    try:
        raw_deck = json.loads(src.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        err = {"ok": False, "error": f"JSON 解析失败: {exc}"}
        if args.json:
            _print_json(err)
        else:
            print(f"[validate] 错误：{err['error']}", file=sys.stderr)
        return 1

    try:
        check_navs = _parse_navs(args.navs)
    except ValueError as exc:
        err = {"ok": False, "error": str(exc)}
        if args.json:
            _print_json(err)
        else:
            print(f"[validate] 错误：{err['error']}", file=sys.stderr)
        return 1

    report = audit_deck_v2(
        raw_deck,
        base_dir=src.parent,
        check_navs=check_navs,
        run_edge=not args.no_edge,
    )
    payload = dict(report)
    payload["source_path"] = str(src)
    if args.render_dir and report.get("ok"):
        from v2_runtime.exporters import capture_v2_slides_png

        try:
            pages = capture_v2_slides_png(
                raw_deck, args.render_dir, base_dir=src.parent, width=1280, height=720
            )
            payload["rendered_pages"] = [str(path) for path in pages]
        except Exception as exc:
            payload.update(ok=False, error=f"成页截图失败：{exc}")
            if args.json:
                _print_json(payload)
            else:
                print(f"[validate] {payload['error']}", file=sys.stderr)
            return 1

    if args.json:
        _print_json(payload)
    else:
        hard_errors = list(payload.get("hard_errors") or [])
        soft_warnings = list(payload.get("soft_warnings") or [])
        verdict = "通过" if payload.get("ok") else "拦截"
        mode_lbl = "静态校验" if args.no_edge else f"静态 + 无头 Edge（Nav-{','.join(str(n) for n in check_navs)}）"
        print(
            f"[validate] v2 双层门禁：{verdict}（{mode_lbl} | "
            f"硬错误 {len(hard_errors)} / 软告警 {len(soft_warnings)}）"
        )
        if payload.get("rendered_pages"):
            print(f"  已生成 {len(pages)} 张成页截图：{pages[0].parent}")
        speech = payload["metrics"].get("speech")
        if speech:
            print(f"  讲稿预计 {speech['total_seconds']} 秒，按文本粗估 {speech['text_estimate_seconds']} 秒")
            if speech["missing_pages"]:
                print(f"  未填讲词的页码：{speech['missing_pages']}")
            if speech["backcover_transition_pages"]:
                print(f"  封底仍有过渡语：{speech['backcover_transition_pages']}")
        for item in hard_errors:
            if isinstance(item, dict):
                pg = f"P{int(item['page']):02d}" if item.get("page") else "全局"
                code = item.get("code", "HARD_ERROR")
                msg = item.get("message", "")
                hint = item.get("hint") or item.get("fix_hint") or ""
                print(f"  [硬拦截] {pg} {code}: {msg}")
                if hint:
                    print(f"           整改建议：{hint}")
            else:
                print(f"  [硬拦截] {item}")
        for w in soft_warnings:
            if isinstance(w, dict):
                pg = f"P{int(w['page']):02d}" if w.get("page") else "全本"
                code = w.get("code", "SOFT_WARN")
                msg = w.get("message", "")
                print(f"  [软告警] {pg} {code}: {msg}")
            else:
                print(f"  [软告警] {w}")

    return 0 if payload.get("ok") else 2


def _cmd_export(args: argparse.Namespace) -> int:
    from v2_runtime.exporters import export_all_four_v2

    src = pathlib.Path(args.deck_json).resolve()
    if not src.exists():
        err = {"ok": False, "error": f"deck.json 不存在: {src}"}
        if args.json:
            _print_json(err)
        else:
            print(f"[export] 错误：{err['error']}", file=sys.stderr)
        return 1

    try:
        deck = json.loads(src.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        err = {"ok": False, "error": f"JSON 解析失败: {exc}"}
        if args.json:
            _print_json(err)
        else:
            print(f"[export] 错误：{err['error']}", file=sys.stderr)
        return 1

    raw_fmts = [x.strip() for x in str(args.formats or "all").split(",") if x.strip()]
    embed_fonts = False if args.no_embed_fonts else None

    result = export_all_four_v2(
        deck,
        args.out,
        formats=raw_fmts,
        base_dir=src.parent,
        embed_fonts=embed_fonts,
        image_res=str(args.image_res or "4k"),
        workers=int(args.workers),
    )

    if args.json:
        _print_json(result)
    else:
        if result.get("blocked_by_gate"):
            print(f"[export] 导出已阻断：{result.get('error', '硬门禁未通过')}", file=sys.stderr)
        else:
            status = "全部成功" if result.get("ok") else "部分失败"
            print(
                f"[export] v2 四件套导出：{status}（{result.get('slide_count', 0)} 页，"
                f"总耗时 {result.get('total_elapsed_sec', 0)}s）"
            )
            for fmt, info in (result.get("artifacts") or {}).items():
                if info.get("ok"):
                    kb = round(int(info.get("file_size_bytes", 0)) / 1024.0, 1)
                    print(f"  [OK]   {fmt:11s} -> {info.get('path')} ({kb} KB, {info.get('elapsed_sec', 0)}s)")
                else:
                    print(f"  [FAIL] {fmt:11s} -> {info.get('error', '导出失败')}", file=sys.stderr)
                for warning in info.get("warnings") or []:
                    print(f"  [提示] {fmt}：{warning}", file=sys.stderr)
            for warning in result.get("audit", {}).get("soft_warnings", []):
                print(f"  [提示] {warning['message']}", file=sys.stderr)
            if result.get("manifest_path"):
                print(f"  - 清单文件：{result['manifest_path']}")

    if result.get("ok"):
        return 0
    return 2 if result.get("blocked_by_gate") else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="网信中心 PPT Skill 统一命令行工具（初始化 / 备料摄取 / 兼容档案 / 逐页稿体检 / 双层门禁 / 四件套导出）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. init
    p_init = sub.add_parser("init", help="运行环境体检、思源字体缓存检查与固定外壳信息")
    p_init.add_argument("--no-download", action="store_true", help="仅检测本机字体，不联网下载")
    p_init.add_argument("--profiles-dir", default=None, help=argparse.SUPPRESS)
    p_init.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_init.set_defaults(func=_cmd_init)

    # 2. ingest
    p_ing = sub.add_parser("ingest", help="多源材料摄取与参考模板解析")
    p_ing.add_argument("input_paths", nargs="*", help="零个或多个输入文件或文件夹路径")
    p_ing.add_argument("--out", required=True, help="输出工作目录（生成 ingest_manifest.json 与 assets/）")
    p_ing.add_argument("--template", default=None, help="可选：参考模板 .pptx 路径，不改变固定外壳")
    p_ing.add_argument("--school", default=None, help=argparse.SUPPRESS)
    p_ing.add_argument("--no-profile", action="store_true", help=argparse.SUPPRESS)
    p_ing.add_argument("--repo-dir", default=None, help=argparse.SUPPRESS)
    p_ing.add_argument("--profiles-dir", default=None, help=argparse.SUPPRESS)
    p_ing.add_argument("--allow-network", action="store_true", help=argparse.SUPPRESS)
    p_ing.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_ing.set_defaults(func=_cmd_ingest)

    # 3. profile
    p_prof = sub.add_parser("profile", help="管理专版独立档案（不影响固定外壳）")
    p_prof.add_argument(
        "profile_action",
        choices=("list", "show", "save", "set-default", "delete"),
        help="子动作：list | show | save | set-default | delete",
    )
    p_prof.add_argument("--school", default=None, help="所属院校名称或档案 ID")
    p_prof.add_argument("--name-en", default=None, help="可选：英文校名（覆盖 116 校索引）")
    p_prof.add_argument("--color", default=None, help="可选：主品牌色 Hex")
    p_prof.add_argument("--logo", default=None, help="可选：原始校徽路径（SVG/PNG/JPG），自动清洗并生成深浅双版")
    p_prof.add_argument("--wordmark", default=None, help="可选：原始纯中文书法校名标准字路径（SVG/PNG/JPG），自动生成深浅双版")
    p_prof.add_argument("--campus", default=None, help="可选：原始校园实景照路径，保留原比例，宽度超过 1920 像素时等比缩小")
    p_prof.add_argument("--no-default", action="store_true", help="保存但不切换为本机默认院校（仅当已有默认档案时生效）")
    p_prof.add_argument("--profiles-dir", default=None, help="可选：覆盖本机品牌资产档案目录")
    p_prof.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_prof.set_defaults(func=_cmd_profile)

    # 4. lint
    p_lint = sub.add_parser("lint", help="逐页稿（storyline.md）强制量化体检")
    p_lint.add_argument("storyline", help="Markdown 逐页稿路径")
    p_lint.add_argument("--base-dir", default=None, help="相对图片路径解析基准目录（默认取逐页稿所在目录）")
    p_lint.add_argument("--lang", choices=("zh", "en", "bilingual"), default="zh", help="汇报主语言")
    p_lint.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_lint.set_defaults(func=_cmd_lint)

    # 5. validate
    p_val = sub.add_parser("validate", help="运行 v2 双层规范门禁（静态 + 无头 Edge 计算样式与安全区溢出校验）")
    p_val.add_argument("deck_json", help="deck.json 文件路径")
    mode = p_val.add_mutually_exclusive_group()
    mode.add_argument("--no-edge", action="store_true", help="仅运行静态门禁，跳过无头 Edge DOM 实测")
    mode.add_argument("--render-dir", help="校验通过后输出供模型查看的逐页 PNG（1280×720），请使用独立工作目录")
    p_val.add_argument("--navs", default="1", help="导航校验档位（v2 仅保留 Nav-1，默认 1）")
    p_val.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_val.set_defaults(func=_cmd_validate)

    # 6. export
    p_exp = sub.add_parser("export", help="先过双层硬门禁，再一键同源导出四件套")
    p_exp.add_argument("deck_json", help="deck.json 文件路径")
    p_exp.add_argument("--out", required=True, help="导出产物输出目录")
    p_exp.add_argument(
        "--formats",
        default="all",
        help="导出格式：all 或逗号分隔的 html,native_pptx,image_pptx,word（默认 all）",
    )
    p_exp.add_argument(
        "--image-res",
        choices=("4k", "2k"),
        default="4k",
        help="全图防乱版 PPTX 抓拍分辨率：4k (3840×2160，默认) 或 2k (2560×1440)",
    )
    p_exp.add_argument("--no-embed-fonts", action="store_true", help="关闭 HTML WOFF2 与可编辑 PPTX 字体嵌入")
    p_exp.add_argument("--workers", type=int, default=4, help="无头 Edge 并发抓拍线程数（默认 4）")
    p_exp.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_exp.set_defaults(func=_cmd_export)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _ensure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        # 保持机器调用的错误输出可解析。交互调试仍保留原始堆栈。
        if not args.json:
            raise
        _print_json({"ok": False, "error": str(exc), "error_type": type(exc).__name__})
        return 1


if __name__ == "__main__":
    _maybe_reexec_in_venv()
    raise SystemExit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台自动化测试（纯标准库，不需要联网、不碰真实 SD 卡、不改用户配置）。

本机 Windows 跑：验证 Windows 行为无回归 + 模拟 macOS 卷目录逻辑。
Mac runner 跑：验证真实 macOS 下导入、烘焙 S5L、系统语言、HTTP API 全链路。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _make_test_cube(path: Path, size: int = 17) -> None:
    lines = [
        'TITLE "CI Test LUT"',
        f"LUT_3D_SIZE {size}",
        'DOMAIN_MIN 0.0 0.0 0.0',
        'DOMAIN_MAX 1.0 1.0 1.0',
    ]
    # .cube 数据顺序：R 变化最快，然后 G，最后 B
    for b in range(size):
        for g in range(size):
            for r in range(size):
                lines.append(f"{r/(size-1):.4f} {g/(size-1):.4f} {b/(size-1):.4f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    results = []

    def check(name: str, cond: bool, detail=""):
        results.append({"name": name, "ok": bool(cond), "detail": str(detail)})
        status = "PASS" if cond else "FAIL"
        print(f"[{status}] {name}" + (f" — {detail}" if detail else ""), flush=True)

    with tempfile.TemporaryDirectory(prefix="lumix_test_") as td:
        tdir = Path(td)
        os.environ["LUMIX_DATA_DIR"] = str(tdir / "appdata")
        # 避免测试脚本 import server 时触发自动联网同步
        os.environ["LUMIX_SKIP_AUTOSYNC"] = "1"
        sys.path.insert(0, str(SRC))

        import compat
        import app_main
        import server
        import cardio
        import lab_extra
        import native_pick  # noqa: F401  在非 Windows 上 import 不应再因 ctypes.windll 崩溃

        check("import all modules", True, f"platform={sys.platform}")
        bake = app_main.bake_script()
        check("locate bake_s5l.py", bake is not None and bake.is_file(), str(bake))

        # 1. 烘焙测试（--input 真实 .cube 文件）
        import subprocess
        for grid, expected_size in ((17, 22660), (33, 146756)):
            cube = tdir / f"test_{grid}.cube"
            out_s5l = tdir / f"out_{grid}.S5L"
            _make_test_cube(cube, grid)
            cmd = [sys.executable, str(bake), "--input", str(cube),
                   "--out", str(out_s5l), "--size", str(grid), "--title", f"CI-G{grid}"]
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            check(f"bake grid {grid} exit code", cp.returncode == 0,
                  (cp.stdout + cp.stderr)[-300:])
            if out_s5l.is_file():
                info = server.s5l_read(out_s5l)
                check(f"bake grid {grid} container valid",
                      info["size"] == expected_size and info["crc_ok"] and info["title"] == f"CI-G{grid}",
                      json.dumps(info, ensure_ascii=False))

        # 2. 模拟挂载根目录（Windows 本机与 Mac runner 都跑，验证卷扫描纯逻辑）
        vol_root = tdir / "Volumes"
        (vol_root / "SD_CARD" / "LUT").mkdir(parents=True)
        (vol_root / "USB_READER").mkdir(parents=True)
        (vol_root / ".HiddenVol").mkdir()
        (vol_root / "Macintosh HD").mkdir()
        vols = compat.mac_list_volumes(volumes_root=str(vol_root))
        vol_names = sorted(v["label"] for v in vols)
        check("mac_list_volumes filters system/hidden",
              vol_names == ["SD_CARD", "USB_READER"], vol_names)
        check("mac_list_volumes marks removable",
              all(v["type"] == 2 for v in vols), json.dumps(vols))

        # 用模拟卷替换 list_drives 检查 _drive_rows 排序（优先有 LUT 的可用卷）
        orig_list_drives = server.list_drives
        server.list_drives = lambda: compat.mac_list_volumes(volumes_root=str(vol_root))
        try:
            rows = server._drive_rows()
            check("_drive_rows prefers card with LUT",
                  bool(rows) and rows[0]["label"] == "SD_CARD" and rows[0]["removable"] and rows[0]["has_lut"],
                  json.dumps([{k: r[k] for k in ("label", "removable", "has_lut")} for r in rows]))
        finally:
            server.list_drives = orig_list_drives

        # 3. 平台分支差异断言
        state = server.state_payload()
        if sys.platform == "win32":
            check("Windows platform tag", state.get("platform") == "win32")
            hist = lab_extra.settings().get("lut_dir_history") or []
            check("Windows default DaVinci LUT dir still preserved",
                  any("ProgramData\\Blackmagic Design" in h for h in hist), str(hist))
            check("Windows list_drives works on real OS", len(server.list_drives()) > 0)
        elif sys.platform == "darwin":
            check("macOS platform tag", state.get("platform") == "darwin")
            check("macOS real list_drives does not raise", isinstance(server.list_drives(), list))
            lang = server._system_lang()
            check("macOS system lang in UI_LANGS", lang in server.UI_LANGS, lang)
            try:
                server.run_action("audit", str(tdir))
                check("macOS blocks WinUSB-only maintenance action", False)
            except ValueError as exc:
                check("macOS blocks WinUSB-only maintenance action", "Windows" in str(exc), str(exc))
            # 测试 pickdir 的 fake 注入链路
            os.environ["LUMIX_FAKE_PICK"] = json.dumps([str(vol_root / "SD_CARD")])
            try:
                got = server.pick_dir(str(vol_root))
                check("macOS pick_dir routing works", got == str(vol_root / "SD_CARD"), got)
            finally:
                os.environ.pop("LUMIX_FAKE_PICK", None)

        # 3.5 核心业务功能端到端测试（临时 LUT 目录 + 假 SD 卡，全部隔离）
        import catalog
        import cardio
        lut = tdir / "my_luts"
        lut.mkdir(exist_ok=True)
        server._state["dir"] = str(lut)
        try:
            s5l = lut / "001.S5L"
            s5l.write_bytes(out_s5l.read_bytes())
            server.s5l_write_title(s5l, "CI-Title")
            info = server.s5l_read(s5l)
            check("S5L title rewrite & CRC", info["title"] == "CI-Title" and info["crc_ok"], json.dumps(info))
            server.map_write(lut, {"001.S5L": {"machine_name": "CI-Title"}})
            m = server.map_read(lut)
            check("_MAP.TXT read/write", m.get("001.S5L", {}).get("machine_name") == "CI-Title", str(m))
            ir = server.import_lut_keep([str(cube)], d=lut)
            check("import_lut_keep .cube", bool(ir.get("ok", True)) and (lut / cube.name).is_file(), str(ir)[:200])
            server.apply_order(lut, ["001.S5L"])
            check("S5L.TXT rebuild", (lut / "S5L.TXT").is_file(), str(server.lut_rows())[:200])
            check("catalog query interface", isinstance(catalog.query(catalog.Filter()), list))
            card1, card2 = tdir / "SD1", tdir / "SD2"
            (card1 / "LUT").mkdir(parents=True)
            (card1 / "MODS").mkdir(exist_ok=True)
            (card1 / "LUT" / "001.S5L").write_bytes(s5l.read_bytes())
            (card2 / "LUT").mkdir(parents=True)
            bk = cardio.backup(target=str(card1), lut=str(card1 / "LUT"))
            check("SD card backup", bk.get("ok"), str(bk.get("id")))
            rs = cardio.restore(bk["id"], str(card2), parts=["LUT"])
            check("SD card restore to another mount",
                  rs.get("ok") and (card2 / "LUT" / "001.S5L").is_file(), str(rs)[:200])
            lab_extra.save_settings(ui_lang="yue")
            check("settings persistence", lab_extra.settings().get("ui_lang") == "yue", str(lab_extra.settings().get("ui_lang")))
        except Exception as exc:
            check("business functions end-to-end", False, f"{type(exc).__name__}: {exc}")

        # 4. HTTP API 冒烟测试（本机回环端口）
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/api/state", timeout=10) as r:
                j = json.loads(r.read().decode("utf-8"))
            check("HTTP GET /api/state ok", isinstance(j, dict) and "rows" in j,
                  f"platform={j.get('platform')}")
            with urllib.request.urlopen(base + "/", timeout=10) as r:
                html = r.read().decode("utf-8", errors="replace")
            check("HTTP GET / serves app.html", "LUMIX LUT Manager" in html and len(html) > 50000,
                  f"html_len={len(html)}")
            req = urllib.request.Request(base + "/api/drives", data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                dj = json.loads(r.read().decode("utf-8"))
            check("HTTP POST /api/drives ok", dj.get("ok") is True and "drives" in dj)
        finally:
            srv.shutdown()

    out_file = os.environ.get("LUMIX_TEST_REPORT", "").strip()
    if out_file:
        Path(out_file).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [r for r in results if not r["ok"]]
    print(f"\nSUMMARY: {len(results) - len(failed)}/{len(results)} passed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

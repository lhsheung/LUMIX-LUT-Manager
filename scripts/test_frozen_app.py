#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 PyInstaller 打包后的 macOS 可执行文件（.app 内 binary）真实可用。

测试范围：
1. frozen 二进制 `--bake` 子模式（验证 .app 内 bake_s5l.py 资源定位与子进程调用）
2. frozen 二进制真实启动窗口 + 后端 HTTP 服务（验证无 windll 残留崩溃、设置/缓存目录可写）
3. 模拟 macOS 挂载卷目录下的 SD 卡识别（验证 list_drives 的 macOS 分支）
4. 窗口截图取证（尽力而为，不阻断）+ frozen_report.json 报告
"""
from __future__ import annotations

import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from pathlib import Path


def s5l_ok(p: Path, title: str, size: int) -> bool:
    if not p.is_file() or p.stat().st_size != size:
        return False
    raw = p.read_bytes()
    magic = struct.unpack_from("<I", raw, 0)[0]
    crc = struct.unpack_from("<I", raw, 12)[0]
    tb = raw[16:40].split(b"\x00", 1)[0].decode("utf-8", "replace")
    return magic == 0x314C3553 and tb == title and (zlib.crc32(raw[64:]) & 0xFFFFFFFF) == crc


def make_cube(path: Path) -> None:
    lines = ['TITLE "Frozen Test"', "LUT_3D_SIZE 17"]
    for b in range(17):
        for g in range(17):
            for r in range(17):
                lines.append(f"{r/16:.3f} {g/16:.3f} {b/16:.3f}")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    bin_path = Path(sys.argv[1]).resolve()
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"bin": str(bin_path), "checks": {}}

    def check(name, ok, detail=""):
        report["checks"][name] = {"ok": bool(ok), "detail": str(detail)}
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}", flush=True)

    with tempfile.TemporaryDirectory(prefix="lumix_frozen_") as td:
        tdir = Path(td)
        cube = tdir / "t.cube"
        make_cube(cube)
        s5l_out = tdir / "FROZEN.S5L"
        cp = subprocess.run([str(bin_path), "--bake", "--input", str(cube),
                             "--out", str(s5l_out), "--size", "17", "--title", "FROZEN"],
                            capture_output=True, text=True, timeout=120)
        check("frozen --bake exit", cp.returncode == 0, (cp.stdout + cp.stderr)[-400:])
        check("frozen --bake S5L valid", s5l_ok(s5l_out, "FROZEN", 22660), str(s5l_out))

        vols = tdir / "Volumes"
        (vols / "SD_CARD" / "LUT").mkdir(parents=True)
        (vols / "Macintosh HD").mkdir()
        appdata = tdir / "appdata"
        lut_dir = tdir / "my_luts"
        lut_dir.mkdir()

        env = dict(os.environ)
        env["LUMIX_DATA_DIR"] = str(appdata)
        env["LUMIX_VOLUMES_DIR"] = str(vols)
        env["LUMIX_SKIP_AUTOSYNC"] = "1"
        env["LUMIX_FAKE_PICK"] = json.dumps([str(lut_dir)])

        log_file = open(out_dir / "frozen_app_stdout.log", "w", encoding="utf-8")
        proc = subprocess.Popen([str(bin_path)], cwd=str(tdir), env=env,
                                stdout=log_file, stderr=subprocess.STDOUT)
        try:
            up = False
            for i in range(60):
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen("http://127.0.0.1:4577/api/state", timeout=2) as r:
                        j = json.loads(r.read().decode("utf-8"))
                    up = True
                    break
                except Exception:
                    time.sleep(1.0)
            check("frozen app HTTP server up on 4577", up,
                  f"poll={proc.poll()}, waited_sec={i+1}")

            if up:
                check("frozen /api/state platform=darwin",
                      j.get("platform") == "darwin", f"platform={j.get('platform')}")
                time.sleep(6)   # 给 WKWebView 足够时间渲染窗口
                req = urllib.request.Request("http://127.0.0.1:4577/api/drives", data=b"{}",
                                             method="POST", headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    dj = json.loads(r.read().decode("utf-8"))
                labels = [d.get("label") for d in dj.get("drives", [])]
                check("frozen /api/drives finds simulated SD_CARD",
                      "SD_CARD" in labels and "Macintosh HD" not in labels, str(labels))

                req2 = urllib.request.Request("http://127.0.0.1:4577/api/pickdir",
                                              data=b'{"kind":"download"}', method="POST",
                                              headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req2, timeout=30) as r:
                    pj = json.loads(r.read().decode("utf-8"))
                check("frozen /api/pickdir route", pj.get("ok") is True and pj.get("path") == str(lut_dir), str(pj))

            shot = out_dir / "frozen-window.png"
            # 只截本应用窗口（排除 macOS 系统「允许查找本地网络」权限弹窗覆盖层）
            wid = None
            try:
                import Quartz
                opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
                wins = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
                cands = []
                for w in wins:
                    if w.get("kCGWindowOwnerPID") != proc.pid:
                        continue
                    b = w.get("kCGWindowBounds") or {}
                    ww, hh = int(b.get("Width") or 0), int(b.get("Height") or 0)
                    if ww >= 800 and hh >= 500:
                        cands.append((ww * hh, int(w.get("kCGWindowNumber") or 0)))
                if cands:
                    cands.sort(reverse=True)
                    wid = cands[0][1]
            except Exception:
                pass
            if wid:
                sc = subprocess.run(["screencapture", "-x", "-l", str(wid), str(shot)], capture_output=True, text=True, timeout=20)
                if sc.returncode != 0 or not shot.is_file() or shot.stat().st_size < 10000:
                    sc = subprocess.run(["screencapture", "-x", str(shot)], capture_output=True, text=True, timeout=20)
            else:
                sc = subprocess.run(["screencapture", "-x", str(shot)], capture_output=True, text=True, timeout=20)
            report["screenshot"] = str(shot) if shot.is_file() else ""
            report["screencapture_rc"] = sc.returncode
            report["screenshot_mode"] = f"window-id({wid})" if wid else "full-screen"
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            log_file.close()

    (out_dir / "frozen_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [k for k, v in report["checks"].items() if not v["ok"]]
    print("FROZEN SUMMARY failed:", failed, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

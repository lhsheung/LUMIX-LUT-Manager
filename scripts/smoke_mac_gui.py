#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""macOS GUI 冒烟测试（在 GitHub Actions Mac runner 上真实启动 WKWebView 窗口并截图）。

运行方式：
  1) 源码模式：python3 scripts/smoke_mac_gui.py
  2) 验证打包后的 .app（推荐）：由调用方启动 .app 二进制后，本脚本也支持通过 --external-http 连已起的窗口？
     简单起见：本脚本用 app_main 的真实 webview 启动路径起窗口，注入 JS 错误监听，检查 DOM，
     并用 macOS 自带 screencapture 截取全屏（窗口在最前）保存 PNG。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))


def main() -> int:
    out_dir = Path(os.environ.get("LUMIX_GUI_REPORT_DIR") or (ROOT / "ci-reports"))
    out_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("LUMIX_DATA_DIR", str(out_dir / "appdata"))
    os.environ["LUMIX_SKIP_AUTOSYNC"] = "1"

    import app_main
    import server
    import webview

    port = app_main._start_server(0)
    url = f"http://127.0.0.1:{port}/"
    print("server started at", url, flush=True)

    report = {"url": url, "checks": {}, "js_errors": [], "screenshot": ""}
    win = webview.create_window("LUMIX LUT Manager", url=url, width=1600, height=1050,
                                min_size=(920, 600), background_color="#f5f6f8")

    def probe():
        # 给 WKWebView 足够时间渲染页面与拉取本地设置/状态
        ready = False
        for i in range(40):
            time.sleep(1.0)
            try:
                n = win.evaluate_js("(document.body && document.body.innerText || '').length")
                if n and int(n) > 50:
                    ready = True
                    report["checks"]["dom_text_len_after_sec"] = i + 1
                    time.sleep(3.0)      # 等初始化 IIFE 拉完 /api/state 并隐藏 install tab
                    break
            except Exception as exc:
                print("probe eval err:", exc, flush=True)
        report["checks"]["dom_ready"] = ready

        # 注入 JS 错误捕获并检查关键 UI 结构
        js_check = """
        (function(){
          window.__lumixErrors = [];
          window.addEventListener('error', function(e){ window.__lumixErrors.push(String(e.message || e)); });
          var tabs = Array.from(document.querySelectorAll('.tabs .tab')).map(function(t){
            return {tab: t.dataset.tab, visible: t.style.display !== 'none', text: t.textContent.trim()};
          });
          var installTab = document.querySelector('.tab[data-tab="install"]');
          return {
            title: document.title,
            textLen: (document.body.innerText || '').length,
            platformTabs: tabs,
            installHidden: installTab ? (installTab.style.display === 'none') : true,
            hasLabContent: !!document.getElementById('page-lab') || !!document.querySelector('.labrow, .card, #page-lab'),
            bodySample: (document.body.innerText || '').slice(0, 220)
          };
        })()
        """
        try:
            report["checks"]["dom"] = win.evaluate_js(js_check)
        except Exception as exc:
            report["checks"]["dom_error"] = f"{type(exc).__name__}: {exc}"

        # 切到「LUT 管理」与「设置」页让前端跑一遍主要渲染函数，并抓截图
        for tab_name in ("lut", "settings", "lab"):
            try:
                win.evaluate_js(f"var t=document.querySelector('.tab[data-tab=\"{tab_name}\"]'); if(t) t.click(); true")
                time.sleep(1.5)
            except Exception as exc:
                report["checks"][f"click_{tab_name}_err"] = str(exc)

        # 截图（macOS 自带 screencapture；CI runner 有虚拟显示会话）
        shot = out_dir / "mac-window.png"
        try:
            # 用 osascript 把窗口提到最前再截屏
            subprocess.run(["osascript", "-e",
                            'tell application "System Events" to tell (first process whose name contains "python" or name contains "LUMIX") to set frontmost to true'],
                           capture_output=True, timeout=10)
        except Exception:
            pass
        time.sleep(0.8)
        cp = subprocess.run(["screencapture", "-x", str(shot)], capture_output=True, text=True, timeout=30)
        report["screenshot"] = str(shot) if shot.is_file() else ""
        report["checks"]["screencapture_rc"] = cp.returncode

        try:
            errs = win.evaluate_js("window.__lumixErrors || []")
            report["js_errors"] = errs or []
        except Exception as exc:
            report["checks"]["read_js_errors_err"] = str(exc)

        (out_dir / "gui_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("GUI_REPORT:", json.dumps(report, ensure_ascii=False), flush=True)
        dom = report["checks"].get("dom") or {}
        ok = bool(report["checks"].get("dom_ready")) and int(dom.get("textLen") or 0) > 50 and bool(dom.get("installHidden"))
        report["passed"] = ok
        (out_dir / "gui_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        time.sleep(0.5)
        os._exit(0 if ok else 1)

    threading.Thread(target=probe, daemon=True).start()
    webview.start(debug=False, private_mode=False, storage_path=str(out_dir / "wv_profile"))
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())

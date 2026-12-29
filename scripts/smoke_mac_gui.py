#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""macOS GUI 严格渲染验收（在 GitHub Actions Mac runner 上真实启动 WKWebView 窗口）。

相较早期版本改进：
- 用 Quartz 找到本进程窗口 CGWindowID，再用 `screencapture -x -l <id>` 只截应用窗口本身，
  彻底排除 macOS 系统 TCC 权限弹窗（如「允许查找本地网络上的设备」）遮挡，虹膜验证界面真实渲染。
- 不止检查 innerText，还检查可见 page 的真实宽高、样式表数量、计算样式、逐页签切换后的内容。
- 输出 mac-window.png（社区页）、mac-window-lut.png、mac-window-settings.png 与 gui_report.json。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))


def capture_app_window(out_path: Path) -> dict:
    """仅截本进程应用窗口（排除系统 TCC 弹窗覆盖层）。"""
    wid = None
    try:
        import Quartz
        opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
        wins = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
        pid = os.getpid()
        cands = []
        for w in wins:
            if w.get("kCGWindowOwnerPID") != pid:
                continue
            b = w.get("kCGWindowBounds") or {}
            width, height = int(b.get("Width") or 0), int(b.get("Height") or 0)
            if width >= 800 and height >= 500:
                cands.append((width * height, int(w.get("kCGWindowNumber") or 0),
                              w.get("kCGWindowName") or "", width, height))
        if cands:
            cands.sort(reverse=True)
            wid = cands[0][1]
    except Exception as exc:
        print("Quartz window lookup failed:", type(exc).__name__, str(exc)[:120], flush=True)

    rc = -1
    mode = "none"
    if wid:
        cp = subprocess.run(["screencapture", "-x", "-l", str(wid), str(out_path)],
                            capture_output=True, text=True, timeout=30)
        rc = cp.returncode
        mode = f"window-id({wid})"
        if rc != 0 or not out_path.is_file() or out_path.stat().st_size < 10000:
            print(f"screencapture -l {wid} failed (rc={rc}), fallback to full screen", flush=True)
            wid = None
    if not wid:
        cp = subprocess.run(["screencapture", "-x", str(out_path)], capture_output=True, text=True, timeout=30)
        rc = cp.returncode
        mode = "full-screen"
    return {"rc": rc, "mode": mode, "size": out_path.stat().st_size if out_path.is_file() else 0}


def main() -> int:
    out_dir = Path(os.environ.get("LUMIX_GUI_REPORT_DIR") or (ROOT / "ci-reports"))
    out_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("LUMIX_DATA_DIR", str(out_dir / "appdata"))
    os.environ["LUMIX_SKIP_AUTOSYNC"] = "1"

    import app_main
    import webview

    port = app_main._start_server(0)
    url = f"http://127.0.0.1:{port}/"
    print("server started at", url, flush=True)

    report: dict = {"url": url, "checks": {}, "js_errors": [], "screenshots": []}
    win = webview.create_window("LUMIX LUT Manager", url=url, width=1600, height=1050,
                                min_size=(920, 600), background_color="#f5f6f8")

    RENDER_JS = r"""
    (function(){
      window.__lumixErrors = window.__lumixErrors || [];
      window.addEventListener('error', function(e){ window.__lumixErrors.push(String(e.message || e)); });
      var pages = Array.from(document.querySelectorAll('.page, .look')).map(function(p){
        var cs = getComputedStyle(p); var r = p.getBoundingClientRect();
        return {id: p.id, display: cs.display, w: Math.round(r.width), h: Math.round(r.height),
                textLen: (p.innerText || '').length,
                visible: cs.display !== 'none' && r.width > 400 && r.height > 300};
      });
      var tabs = Array.from(document.querySelectorAll('.tabs .tab')).map(function(t){
        var r = t.getBoundingClientRect();
        return {tab: t.dataset.tab, visible: t.style.display !== 'none' && r.width > 0 && r.height > 0,
                on: t.classList.contains('on'), text: t.textContent.trim()};
      });
      var bs = getComputedStyle(document.body);
      return {
        title: document.title,
        textLen: (document.body.innerText || '').length,
        styleSheets: document.styleSheets.length,
        bodyBg: bs.backgroundColor,
        bodyColor: bs.color,
        pages: pages,
        tabs: tabs,
        installHidden: (function(){ var t = document.querySelector('.tab[data-tab="install"]'); return !t || t.style.display === 'none'; })(),
        bodySample: (document.body.innerText || '').slice(0, 240)
      };
    })()
    """

    def has_visible_content(dom: dict) -> bool:
        if not isinstance(dom, dict):
            return False
        vis = [p for p in dom.get("pages", []) if p.get("visible") and p.get("textLen", 0) > 100]
        return bool(vis) and int(dom.get("styleSheets") or 0) >= 1 and bool(dom.get("installHidden"))

    def probe():
        ready = False
        for i in range(45):
            time.sleep(1.0)
            try:
                n = win.evaluate_js("(document.body && document.body.innerText || '').length")
                if n and int(n) > 50:
                    ready = True
                    report["checks"]["dom_text_len_after_sec"] = i + 1
                    time.sleep(3.0)
                    break
            except Exception as exc:
                report["checks"]["probe_eval_err"] = str(exc)[:200]
        report["checks"]["dom_ready"] = ready

        try:
            dom = win.evaluate_js(RENDER_JS)
            report["checks"]["dom"] = dom
            report["checks"]["render_ok"] = has_visible_content(dom)
        except Exception as exc:
            report["checks"]["dom_error"] = f"{type(exc).__name__}: {exc}"
            report["checks"]["render_ok"] = False

        # 在线同步 + 列表渲染实测（证明社区数据拉取与列表显示链路在 Mac 上真正工作）
        try:
            import urllib.request
            base_url = f"http://127.0.0.1:{port}"
            def post_api(path):
                req = urllib.request.Request(base_url + path, data=b"{}", method="POST",
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.loads(r.read().decode("utf-8"))
            started = post_api("/api/lab/sync")
            report["checks"]["live_sync_start"] = started
            synced = False
            for _ in range(120):
                time.sleep(1.5)
                st = post_api("/api/lab/syncstate")
                report["checks"]["live_sync_state"] = st
                # 目录同步完成即可浏览/下载；enrich（补风格标签）是后台渐进任务，不阻断主流程
                if not st.get("running"):
                    synced = True
                    break
            report["checks"]["live_sync_finished"] = synced
            if synced:
                # 重载页面让前端从本地目录库重新渲染完整社区列表
                win.evaluate_js("location.reload()")
                time.sleep(4.0)
                live_js = r"""(function(){
                  var cards = document.querySelectorAll('#labCards .hotcard, .hotcard').length;
                  var txt = document.body.innerText || '';
                  var m = txt.match(/All\s+(\d+)/);
                  return {cards: cards, allCount: m ? parseInt(m[1], 10) : 0,
                          textLen: txt.length, hasEmptyHint: txt.indexOf('Sync index first') >= 0,
                          sample: txt.slice(0, 320)};
                })()"""
                report["checks"]["live_dom"] = win.evaluate_js(live_js)
                report["checks"]["live_rows_ok"] = (int(report["checks"]["live_dom"].get("cards") or 0) > 0
                                                    or int(report["checks"]["live_dom"].get("allCount") or 0) > 0)
                live_shot = out_dir / "mac-window-live.png"
                cap = capture_app_window(live_shot)
                report["screenshots"].append({"name": "mac-window-live.png", **cap})
                print("LIVE SYNC DOM:", report["checks"]["live_dom"], flush=True)
        except Exception as exc:
            report["checks"]["live_sync_err"] = f"{type(exc).__name__}: {str(exc)[:250]}"

        # 逐页签切换并验证真实内容渲染，分别截纯净窗口图
        for tab_name, shot_name in (("lab", "mac-window.png"),
                                    ("lut", "mac-window-lut.png"),
                                    ("settings", "mac-window-settings.png")):
            try:
                win.evaluate_js(f"var t=document.querySelector('.tab[data-tab=\"{tab_name}\"]'); if(t) t.click(); true")
                time.sleep(1.8)
                d = win.evaluate_js(RENDER_JS)
                report["checks"][f"tab_{tab_name}"] = d
                visible = [p for p in d.get("pages", []) if p.get("visible") and p.get("textLen", 0) > 50]
                report["checks"][f"tab_{tab_name}_ok"] = bool(visible)
            except Exception as exc:
                report["checks"][f"tab_{tab_name}_err"] = str(exc)[:200]
                report["checks"][f"tab_{tab_name}_ok"] = False

            shot = out_dir / shot_name
            try:
                subprocess.run(["osascript", "-e", 'tell application "System Events" to set frontmost of (first process whose frontmost is true) to true'],
                               capture_output=True, timeout=8)
            except Exception:
                pass
            time.sleep(0.4)
            cap = capture_app_window(shot)
            report["screenshots"].append({"name": shot_name, **cap})
            print("screenshot:", shot_name, cap, flush=True)

        # 最后切回社区页作为主图
        try:
            win.evaluate_js('var t=document.querySelector(".tab[data-tab=\\"lab\\"]"); if(t) t.click(); true')
            time.sleep(0.8)
            cap = capture_app_window(out_dir / "mac-window.png")
            print("final lab screenshot:", cap, flush=True)
        except Exception:
            pass

        try:
            errs = win.evaluate_js("window.__lumixErrors || []")
            report["js_errors"] = errs or []
        except Exception as exc:
            report["checks"]["read_js_errors_err"] = str(exc)[:200]

        ok = (bool(report["checks"].get("dom_ready"))
              and bool(report["checks"].get("render_ok"))
              and bool(report["checks"].get("live_rows_ok"))
              and all(bool(report["checks"].get(f"tab_{t}_ok")) for t in ("lab", "lut", "settings"))
              and not report["js_errors"]
              and any(s.get("size", 0) > 10000 for s in report["screenshots"]))
        report["passed"] = ok
        (out_dir / "gui_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("GUI_REPORT:", json.dumps(report, ensure_ascii=False)[:2500], flush=True)
        time.sleep(0.5)
        os._exit(0 if ok else 1)

    threading.Thread(target=probe, daemon=True).start()
    webview.start(debug=False, private_mode=False, storage_path=str(out_dir / "wv_profile"))
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())

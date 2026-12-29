#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LUMIX LUT Manager · 单文件入口（开发态 + PyInstaller 打包都用它）。

架构：
  本地后端（127.0.0.1，纯标准库 ThreadingHTTPServer）
  + pywebview 原生窗口（WebView2 引擎，真正的桌面窗口，不是浏览器）

--bake：打包后没有独立 Python，转换脚本由自己以该模式执行（供 server 内部调用）。
"""
from __future__ import annotations

import ctypes
import os
import runpy
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import compat

APP_TITLE = "LUMIX LUT Manager"
FIXED_PORT = 4577          # 先试它；被占用就退回随机端口（允许开多个实例也不炸）
_ERROR_ALREADY_EXISTS = 183
_mutex_handle = None       # 保活：命名互斥体句柄，GC 掉就失效

# 调试版（exe 文件名带 debug）用自己的互斥体与端口，可以和正式版同时开着对照测试
_IS_DEBUG_BUILD = "debug" in Path(sys.executable).stem.lower()
_MUTEX_NAME = ("Global\\LUMIX_LUT_Manager_SingleInstance"
               + ("_DEBUG" if _IS_DEBUG_BUILD else ""))
if _IS_DEBUG_BUILD:
    FIXED_PORT = 4578

def _has_app_window() -> bool:
    """是否已经存在一个真正可见的 LUMIX LUT Manager 窗口。"""
    if os.name != "nt":
        return False
    try:
        u32 = ctypes.windll.user32
        found = []

        def _cb(hwnd, _):
            if not u32.IsWindowVisible(hwnd):
                return True
            n = u32.GetWindowTextLengthW(hwnd)
            if not n:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.strip() == APP_TITLE:
                found.append(hwnd)
            return True

        u32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                           ctypes.c_void_p)(_cb), 0)
        return bool(found)
    except Exception:
        return False


def _acquire_single_instance() -> bool:
    """命名互斥体：进程退出自动释放。True=可以启动。

    互斥体还在、但系统里找不到本程序的窗口 —— 说明是上次没退干净的僵尸进程，
    这时不能再说「已经在运行」（用户会看不到窗口也开不了新的），直接放行。
    """
    global _mutex_handle
    if os.name != "nt":
        try:
            import fcntl
            lock_path = compat.data_dir() / "single_instance.lock"
            f = open(lock_path, "w", encoding="utf-8")
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            _mutex_handle = f          # 保活，进程退出自动释放
            return True
        except Exception:
            return True
    try:
        k32 = ctypes.windll.kernel32
        _mutex_handle = k32.CreateMutexW(None, False, _MUTEX_NAME)
        if k32.GetLastError() != _ERROR_ALREADY_EXISTS:
            return True                      # 首个实例
        if _has_app_window():
            return False                     # 真的有一个在跑
        return True                          # 僵尸残留，继续启动
    except Exception:
        return True


def _info(msg: str) -> None:
    if sys.platform == "darwin":
        compat.mac_alert(APP_TITLE, msg)
        return
    try:
        ctypes.windll.user32.MessageBoxW(None, msg, APP_TITLE, 0x40)
    except Exception:
        pass


def here() -> Path:
    return Path(__file__).resolve().parent


def bake_script() -> Path | None:
    """定位 bake_s5l.py。

    依次找：打包进 exe 的那份 → exe 旁边的外置工具链 → 开发态项目根。
    （之前只找 _MEIPASS/tools/，跟实际打包位置对不上，转换一律失败。）
    """
    rel = Path("luminol-build") / "Luminol" / "tools" / "bake_s5l.py"
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        roots.append(Path(meipass))
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent)
    roots.append(here().parent)      # 开发态：项目根
    roots.append(here())             # 与入口同目录
    for r in roots:
        for p in (r / rel, r / "tools" / "bake_s5l.py", r / "bake_s5l.py"):
            if p.is_file():
                return p
    return compat.find_bake_s5l()


def run_bake(argv: list[str]) -> int:
    src = bake_script()
    if src is None:
        return 2
    sys.argv = [str(src)] + argv
    runpy.run_path(str(src), run_name="__main__")
    return 0


def _pid_alive(pid: int) -> bool:
    try:
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        k32.CloseHandle(h)
        return True
    except Exception:
        return True                                # 不确定就当活着，不乱删


def _try_clean(d: Path) -> bool:
    """删除死进程遗留的 webview2_<pid> 目录。

    注意：这台机器装了「批量删除保护」——一次删超过 50 个文件会被直接拦下，
    连进程都会被终止（表现为启动一秒就退出、窗口不出现）。
    WebView2 的 profile 目录动辄上百个文件，所以先数一下，超阈值就跳过，
    宁可留点垃圾也不能让程序起不来。
    """
    try:
        n = sum(1 for _ in d.rglob("*"))
    except OSError:
        return False
    if n > 40:
        return False
    try:
        shutil.rmtree(d, ignore_errors=True)
        return True
    except Exception:
        return False


def _storage_dir() -> Path:
    """WebView2 用户数据目录按进程唯一，避免上一次异常退出残留锁把这次顶掉。"""
    root = compat.data_dir() if os.name != "nt" else (Path(os.environ.get("LOCALAPPDATA") or str(here())) / "LuminolAssistant")
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError:
        return Path(tempfile.mkdtemp(prefix="lumix-wv-"))
    # 清理死进程遗留的 webview2_<pid>，以及旧版共享的 webview2
    try:
        for d in root.glob("webview2*"):
            if d.name == "webview2":
                _try_clean(d)
                continue
            try:
                pid = int(d.name.rsplit("_", 1)[1])
            except (IndexError, ValueError):
                continue
            if not _pid_alive(pid):
                _try_clean(d)
    except OSError:
        pass
    d = root / f"webview2_{os.getpid()}"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        d = Path(tempfile.mkdtemp(prefix="lumix-wv-"))
    return d


def _start_server(port: int) -> int:
    sys.path.insert(0, str(here()))
    import server
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # 关键：这里直接建 server，绕过了 server.main()，所以必须手动起「启动自动同步」，
    # 否则程序永远不去连 LUMIX Lab 拉目录 → 格调/搜索全空。
    if os.environ.get("LUMIX_SKIP_AUTOSYNC") != "1":
        threading.Thread(target=server._auto_sync_start, daemon=True).start()
    return srv.server_address[1]


def _fatal(msg: str) -> None:
    """没有 WebView2 之类致命错误时，用系统消息框提示，而不是静默退出。"""
    if sys.platform == "darwin":
        compat.mac_alert(APP_TITLE, msg)
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, APP_TITLE, 0x10)
    except Exception:
        pass


def _patch_webview_browser_args() -> None:
    """让 pywebview 合并 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS，而不是覆盖。

    源码运行时修 site-packages；打包版在构建前已经调用过同一函数，
    exe 内部没有可写的 site-packages，所以 frozen 时直接跳过。
    带 .lumix-orig 备份、语法校验失败自动回滚、幂等。
    """
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    try:
        import py_compile
        from webview.platforms import edgechromium
        p = Path(edgechromium.__file__)
        original = p.read_text(encoding="utf-8")
        if "LUMIX_PATCH_GPU_ARGS" in original:
            return
        needle = "props.AdditionalBrowserArguments = '--disable-features=ElasticOverscroll'"
        if needle not in original:
            return
        extra = needle + """
        # LUMIX_PATCH_GPU_ARGS: 合并环境变量，别让上游赋值把 --disable-gpu 覆盖掉
        _extra_browser_args = os.environ.get(
            'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '').strip()
        if _extra_browser_args:
            props.AdditionalBrowserArguments += ' ' + _extra_browser_args"""
        patched = original.replace(needle, extra, 1)
        bak = p.with_name(p.name + ".lumix-orig")
        if not bak.exists():
            bak.write_text(original, encoding="utf-8")
        try:
            p.write_text(patched, encoding="utf-8")
            py_compile.compile(str(p), doraise=True)
        except Exception:
            p.write_text(original, encoding="utf-8")       # 校验失败自动回滚
            raise
    except Exception:
        pass          # 补丁失败不挡启动；下面的白屏检查会负责人话提示


def _white_check(win) -> None:
    """启动 7 秒后探一次页面；再过 3 秒复查仍为空，就弹人话提示。"""
    if sys.platform != "win32":
        return
    import time as _t
    _t.sleep(7)
    for _ in range(2):
        try:
            n = win.evaluate_js("(document.body && document.body.innerText || '').length")
            if n and int(n) > 5:
                return
        except Exception:
            pass
        _t.sleep(3)
    try:
        ctypes.windll.user32.MessageBoxW(
            None,
            "界面未能正常显示。\n\n"
            "请关闭本程序，改用 --enable-gpu 参数重新启动；"
            "若仍无法正常显示，请恢复默认的关闭显卡加速模式。",
            APP_TITLE, 0x40)
    except Exception:
        pass


def main() -> int:
    if "--bake" in sys.argv:
        return run_bake(sys.argv[sys.argv.index("--bake") + 1:])

    # WebView2 在部分显卡 / 远程桌面 / 多显示器缩放环境下会白屏，或渲染进程直接崩
    # （「msedgewebview2 has stopped working」，窗口消失）。
    # 默认关闭 GPU 加速与沙箱；想要硬件加速就加 --enable-gpu 启动。
    #
    # 注意：pywebview 6.2.1 会给 CoreWebView2CreationProperties.AdditionalBrowserArguments
    # 直接赋值，原生覆盖这个环境变量 —— 所以启动时用 _patch_webview_browser_args()
    # 给它打补丁让它合并（带备份、幂等、失败回滚）。只设环境变量是不够的。
    if sys.platform == "win32":
        GPU_ARGS = ("--disable-gpu --disable-gpu-compositing "
                    "--disable-features=UseOzonePlatform --no-sandbox")
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
            "" if "--enable-gpu" in sys.argv else GPU_ARGS)
        _patch_webview_browser_args()   # 源码运行时补丁；打包版在构建前已经打过

    if not _acquire_single_instance():
        _info("LUMIX LUT Manager 已经在运行。")
        return 0

    try:
        port = _start_server(FIXED_PORT)
    except OSError:
        port = _start_server(0)
    url = f"http://127.0.0.1:{port}/"

    try:
        import webview
    except Exception as exc:                                   # 极端情况：依赖没打进去
        _fatal(f"界面引擎加载失败：{exc}")
        return 2

    # 排障用：设 LUMIX_DUMP_DOM=<文件路径>，启动 4 秒后把页面里的关键信息写进去。
    # WebView2 不支持 --remote-debugging-port，白屏时只能靠这个确认页面到底渲染了什么。
    _dump_dom = os.environ.get("LUMIX_DUMP_DOM", "").strip()

    icon = None
    for c in ([Path(getattr(sys, "_MEIPASS", "")) / "app.ico"] if getattr(sys, "_MEIPASS", "") else []) + [here() / "app.ico"]:
        if c.is_file():
            icon = c
            break
    # 窗口尺寸：默认 1600×1050（用户指定）；之后按上次关窗时记住的大小打开。
    # 读设置失败绝不影响启动，单独兜底，不放进下面窗口创建的 try 里。
    _w, _h = 1600, 1050
    _cfg = None
    try:
        sys.path.insert(0, str(here()))
        import lab_extra as _cfg          # server.py 里的 X 就是它
        _st = _cfg.settings()
        _mw = int(_st.get("win_w") or 0)
        _mh = int(_st.get("win_h") or 0)
        if _mw >= 900 and _mh >= 620:     # 用户手动调过才沿用
            _w, _h = _mw, _mh
    except Exception:
        _cfg = None
    try:
        win = webview.create_window(APP_TITLE, url=url, width=_w, height=_h,
                                    min_size=(920, 600),
                                    background_color="#f5f6f8")

        def _remember_size():
            """关窗时记住尺寸，然后彻底退出进程。

            只靠 webview.start() 返回并不保险：WebView2 / 后台线程偶尔会拖住
            解释器，进程留在后台占着单实例互斥体，下次启动就提示「已在运行」却
            看不到窗口。所以这里存完尺寸后主动结束进程。
            """
            try:
                if _cfg is not None:
                    _cfg.save_settings(win_w=int(win.width), win_h=int(win.height))
            except Exception:
                pass

            def _bye():
                import time as _t
                _t.sleep(0.35)               # 留一点时间让 WebView2 收尾
                try:
                    os._exit(0)
                except Exception:
                    pass

            threading.Thread(target=_bye, daemon=True).start()

        try:
            win.events.closed += _remember_size
        except Exception:
            pass
        def _dom_probe():
            if not _dump_dom:
                return
            import time as _t
            _t.sleep(4)
            try:
                txt = win.evaluate_js(
                    "JSON.stringify({len:(document.body.innerText||'').length,"
                    "title:document.title,"
                    "tabs:[...document.querySelectorAll('.tabs .tab')]"
                    ".map(t=>[t.dataset.tab,t.textContent.trim(),t.classList.contains('on')]),"
                    "sig:((document.querySelector('.sig')||{}).textContent||'').trim()})")
            except Exception as exc:
                txt = f"ERR {type(exc).__name__}: {exc}"
            try:
                Path(_dump_dom).write_text(str(txt), encoding="utf-8")
            except OSError:
                pass

        if sys.platform == "win32":
            threading.Thread(target=_white_check, args=(win,), daemon=True).start()
            webview.start(_dom_probe, gui="edgechromium", debug=False,
                          private_mode=False,
                          storage_path=str(_storage_dir()),
                          icon=str(icon) if icon else None)
        else:
            # macOS：走系统默认 cocoa (WKWebView) 后端，不指定 edgechromium、不需要关 GPU 参数
            webview.start(_dom_probe, debug=False,
                          private_mode=False,
                          storage_path=str(_storage_dir()))
    except Exception as exc:
        _fatal(("无法启动窗口（通常是缺少 Microsoft Edge WebView2 运行时）：\n\n" if sys.platform == "win32"
                else "无法启动原生窗口（WKWebView）：\n\n")
               + f"{type(exc).__name__}: {exc}")
        return 3

    # 关窗后强制退出：pythonnet / WebView2 会留下非守护线程把进程吊住
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())

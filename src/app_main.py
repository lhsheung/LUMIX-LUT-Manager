#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LUMIX LUT Manager · 单文件入口（开发态 + PyInstaller 打包都用它）。

架构：
  本地后端（127.0.0.1，纯标准库 ThreadingHTTPServer）
  + pywebview 原生窗口（WebView2 引擎，真正的桌面窗口，不是浏览器）

--bake：打包后没有独立 Python，烘焙脚本由自己以该模式执行（供 server 内部调用）。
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

APP_TITLE = "LUMIX LUT Manager"
FIXED_PORT = 4577          # 先试它；被占用就退回随机端口（允许开多个实例也不炸）
_ERROR_ALREADY_EXISTS = 183
_mutex_handle = None       # 保活：命名互斥体句柄，GC 掉就失效

def _acquire_single_instance() -> bool:
    """命名互斥体：进程退出自动释放（含崩溃），不留死锁。True=首个实例。"""
    global _mutex_handle
    try:
        k32 = ctypes.windll.kernel32
        _mutex_handle = k32.CreateMutexW(None, False, "Global\\LUMIX_LUT_Manager_SingleInstance")
        return k32.GetLastError() != _ERROR_ALREADY_EXISTS
    except Exception:
        return True


def _info(msg: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, msg, APP_TITLE, 0x40)
    except Exception:
        pass


def here() -> Path:
    return Path(__file__).resolve().parent


def bake_script() -> Path | None:
    cands = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        cands.append(Path(meipass) / "tools" / "bake_s5l.py")
    cands.append(here().parent / "luminol-build" / "Luminol" / "tools" / "bake_s5l.py")
    cands.append(here() / "bake_s5l.py")
    for c in cands:
        if c.is_file():
            return c
    return None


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


def _storage_dir() -> Path:
    """WebView2 用户数据目录按进程唯一，避免上一次异常退出残留锁把这次顶掉。"""
    root = Path(os.environ.get("LOCALAPPDATA") or str(here())) / "LuminolAssistant"
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError:
        return Path(tempfile.mkdtemp(prefix="lumix-wv-"))
    # 清理死进程遗留的 webview2_<pid>，以及旧版共享的 webview2
    try:
        for d in root.glob("webview2*"):
            if d.name == "webview2":
                shutil.rmtree(d, ignore_errors=True)
                continue
            try:
                pid = int(d.name.rsplit("_", 1)[1])
            except (IndexError, ValueError):
                continue
            if not _pid_alive(pid):
                shutil.rmtree(d, ignore_errors=True)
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
    threading.Thread(target=server._auto_sync_start, daemon=True).start()
    return srv.server_address[1]


def _fatal(msg: str) -> None:
    """没有 WebView2 之类致命错误时，用系统消息框提示，而不是静默退出。"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, APP_TITLE, 0x10)
    except Exception:
        pass


def main() -> int:
    if "--bake" in sys.argv:
        return run_bake(sys.argv[sys.argv.index("--bake") + 1:])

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

    icon = None
    for c in ([Path(getattr(sys, "_MEIPASS", "")) / "app.ico"] if getattr(sys, "_MEIPASS", "") else []) + [here() / "app.ico"]:
        if c.is_file():
            icon = c
            break
    try:
        webview.create_window(APP_TITLE, url=url, width=1280, height=840)
        webview.start(gui="edgechromium", debug=False,
                      private_mode=False,
                      storage_path=str(_storage_dir()),
                      icon=str(icon) if icon else None)
    except Exception as exc:
        _fatal("无法启动窗口（通常是缺少 Microsoft Edge WebView2 运行时）：\n\n"
               f"{type(exc).__name__}: {exc}")
        return 3

    # 关窗后强制退出：pythonnet / WebView2 会留下非守护线程把进程吊住
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())

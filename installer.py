# -*- coding: utf-8 -*-
"""LUMIX LUT Manager 安装器 / 卸载器。

打包：PyInstaller --onefile --noconsole --name "LUMIX-LUT-Manager-setup" \
        --icon src/app.ico --add-data "payload;payload" installer.py

安装：把 payload/ 完整复制到 %LOCALAPPDATA%\\Programs\\LUMIX LUT Manager，
      建桌面/开始菜单快捷方式，写「应用和功能」卸载项，装完启动。
      同时把自身复制为 Uninstall.exe，注册表 UninstallString 指向它。
卸载：Uninstall.exe --go <安装目录>（由 Uninstall.exe 自复制启动，或由
      旧版 Uninstall.cmd 转调）；弹原生复选框窗口，按需清除缓存与产出。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

APP_NAME = "LUMIX LUT Manager"
APP_VERSION = "1.5.4"
PUBLISHER = "lhsheung"
URL = "https://github.com/lhsheung/LUMIX-LUT-Manager"
EXE_NAME = "LUMIX LUT Manager.exe"
UNINST_EXE = "Uninstall.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LUMIXLUTManager"

# 自定义 cache_dir 在应用数据目录之外时，只清这几个固定缓存项，不碰同目录其它文件
CACHE_ENTRIES = ("catalog.db", "gh_index.json", "sy_index.json", "thumbs")


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)          # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def target_dir() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / APP_NAME


def data_dir() -> Path:
    """程序设置、缓存、备份的根目录（安装版固定位置）。"""
    return Path(os.environ["LOCALAPPDATA"]) / "LuminolAssistant"


def exe_path() -> Path:
    """当前运行中的 exe 本体；frozen 时 sys.executable 不是 sys._MEIPASS。"""
    return Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__).resolve()


def msg(text: str, title: str = APP_NAME, icon: int = 0x40) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, icon)
    except Exception:
        pass


def make_shortcut(lnk: Path, target: Path) -> None:
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('" + str(lnk) + "');"
        "$s.TargetPath='" + str(target) + "';"
        "$s.WorkingDirectory='" + str(target.parent) + "';"
        "$s.IconLocation='" + str(target) + ",0';"
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   creationflags=0x08000000)


# ────────────────────────── 卸载清理项扫描 ──────────────────────────

def _fmt_size(n: int) -> str:
    if n <= 0:
        return "空"
    units = ("B", "KB", "MB", "GB", "TB")
    v, i = float(n), 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024.0
        i += 1
    return f"{v:.0f} {units[i]}" if i == 0 else f"{v:.1f} {units[i]}"


def _stat_paths(paths: list[Path]) -> tuple[int, int]:
    """统计一组路径占用字节数与文件数；不存在的路径计 0。"""
    total, files = 0, 0
    seen: set[str] = set()
    for p in paths:
        try:
            key = str(p).lower()
            if key in seen:
                continue
            seen.add(key)
            if p.is_file():
                total += p.stat().st_size
                files += 1
            elif p.is_dir():
                for dp, _dn, fn in os.walk(p):
                    for f in fn:
                        try:
                            total += os.stat(os.path.join(dp, f)).st_size
                            files += 1
                        except OSError:
                            pass
        except OSError:
            pass
    return total, files


def _cache_paths(la: Path, settings: dict) -> list[Path]:
    """默认缓存目录整个清理；自定义外部目录只清固定缓存项。"""
    out: list[Path] = []
    default = la / "cache"
    if default.is_dir():
        out.append(default)
    custom = str(settings.get("cache_dir") or "").strip()
    if custom:
        cp = Path(custom)
        if cp.is_dir() and str(cp).strip("\\/").lower() != str(default).strip("\\/").lower():
            if cp.parent == la:
                out.append(cp)
            else:
                for name in CACHE_ENTRIES:
                    q = cp / name
                    if q.exists():
                        out.append(q)
    # 兼容旧版放在 exe 同级的 cache/
    for base in (target_dir(), exe_path().parent):
        legacy = base / "cache"
        if legacy.is_dir() and legacy not in out:
            out.append(legacy)
    return out


def scan_cleanup_items() -> list[dict]:
    """返回可勾选的清理项（key / 标题 / 路径列表 / 体积 / 文件数）。"""
    la = data_dir()
    try:
        settings = json.loads((la / "settings.json").read_text(encoding="utf-8")) or {}
    except Exception:
        settings = {}
    webview = sorted(p for p in la.glob("webview2*") if p.is_dir())
    raw: list[tuple[str, str, list[Path]]] = [
        ("cache", "清除应用缓存（预览图、社区索引、目录数据库）", _cache_paths(la, settings)),
        ("webview", "清除 WebView2 运行缓存（webview2_*）", webview),
        ("backups", "清除 SD 卡备份库（sd_backups）", [la / "sd_backups"]),
        ("settings", "清除设置（settings.json）", [la / "settings.json"]),
    ]
    items = []
    for key, label, paths in raw:
        size, files = _stat_paths(paths)
        items.append({"key": key, "label": label, "paths": paths,
                      "size": size, "files": files})
    return items


def delete_paths(paths: list[Path]) -> tuple[int, int]:
    """删除给定路径，返回 (清理字节数, 清理文件数)。逐路径容错。"""
    size, files = _stat_paths(paths)
    for p in paths:
        try:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists() or p.is_symlink():
                p.unlink()
        except OSError:
            pass
    return size, files


def _close_running_app() -> bool:
    """礼貌请求主程序退出；返回 True 表示已退出或本就未运行。"""
    if os.environ.get("LUMIX_UNINSTALL_TEST") == "1":
        return True
    u = ctypes.windll.user32
    WM_CLOSE = 0x0010
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _lparam):
        if u.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, buf, 256)
            if buf.value == APP_NAME:
                found.append(hwnd)
        return True

    try:
        u.EnumWindows(cb, 0)
        for h in found:
            u.PostMessageW(h, WM_CLOSE, 0, 0)
        for _ in range(20):
            alive = [h for h in found if u.IsWindow(h)]
            if not alive:
                return True
            time.sleep(0.3)
    except Exception:
        return True
    return False


# ────────────────────────── Win32 卸载选项窗口 ──────────────────────────
# 自绘界面，设计 token 对齐 src/web/app.html :root：
# 浅灰底 #f7f8fa / 白卡片 #fff / 细线 #e6e8ec / 主色 #0b63c5 / 12px 系统字体 / 4~8px 圆角

_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HANDLE), ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE), ("hBrush", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
    ]


class _PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", wt.HDC), ("fErase", wt.BOOL), ("rcPaint", wt.RECT),
                ("fRestore", wt.BOOL), ("fIncUpdate", wt.BOOL),
                ("rgbReserved", ctypes.c_ubyte * 32)]


def _rgb(h: str) -> int:
    h = h.lstrip("#")
    return int(h[4:6] + h[2:4] + h[0:2], 16)   # COLORREF = 0x00BBGGRR


_T = {k: _rgb(v) for k, v in {
    "bg": "#f7f8fa", "panel": "#ffffff", "chrome": "#fafbfc",
    "line": "#e6e8ec", "soft": "#f0f2f5", "btnline": "#d8dce3",
    "ink": "#14171c", "ink2": "#3d444d", "muted": "#6b7280", "faint": "#9aa1ab",
    "accent": "#0b63c5", "accent_h": "#0a57ac", "accent_soft": "#e8f1fd",
    "accent_ink": "#0a4a94", "hover": "#f2f4f7", "row_on": "#f5f9ff",
}.items()}


def ask_uninstall_items(items: list[dict]) -> dict[str, bool] | None:
    """弹出与主程序同设计语言的卸载窗口；取消返回 None。"""
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p]
    u.CreateWindowExW.restype = wt.HWND
    u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u.DefWindowProcW.restype = ctypes.c_ssize_t
    u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u.SendMessageW.restype = ctypes.c_ssize_t
    u.DestroyIcon.argtypes = [wt.HANDLE]
    g.CreateFontW.restype = wt.HFONT
    g.CreateFontW.argtypes = [ctypes.c_int] * 13 + [wt.LPCWSTR]
    g.CreateSolidBrush.restype = wt.HBRUSH
    g.CreateSolidBrush.argtypes = [wt.COLORREF]
    g.CreatePen.restype = wt.HPEN
    g.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wt.COLORREF]
    g.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
    g.SelectObject.restype = wt.HANDLE
    g.GetStockObject.argtypes = [ctypes.c_int]
    g.GetStockObject.restype = wt.HANDLE
    g.DeleteObject.argtypes = [wt.HANDLE]
    g.SetTextColor.argtypes = [wt.HDC, wt.COLORREF]
    g.SetBkMode.argtypes = [wt.HDC, ctypes.c_int]
    g.RoundRect.argtypes = [wt.HDC] + [ctypes.c_int] * 6
    g.Rectangle.argtypes = [wt.HDC] + [ctypes.c_int] * 4
    u.DrawTextW.argtypes = [wt.HDC, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.RECT), wt.UINT]
    u.BeginPaint.argtypes = [wt.HWND, ctypes.POINTER(_PAINTSTRUCT)]
    u.BeginPaint.restype = wt.HDC
    u.EndPaint.argtypes = [wt.HWND, ctypes.POINTER(_PAINTSTRUCT)]
    u.AdjustWindowRectEx.argtypes = [ctypes.POINTER(wt.RECT), wt.DWORD, wt.BOOL, wt.DWORD]
    ctypes.windll.shell32.ExtractIconW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, ctypes.c_int]
    ctypes.windll.shell32.ExtractIconW.restype = wt.HANDLE
    u.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
    u.LoadCursorW.restype = wt.HANDLE
    u.SetCursor.argtypes = [wt.HANDLE]
    g.MoveToEx.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    g.LineTo.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]

    WS_CAPTION, WS_SYSMENU = 0x00C00000, 0x00080000
    WM_PAINT, WM_CLOSE, WM_DESTROY, WM_COMMAND = 0x000F, 0x0010, 0x0002, 0x0111
    WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_KEYDOWN = 0x0201, 0x0202, 0x0200, 0x0100
    WM_SETICON = 0x0080
    DT_VCENTER, DT_SINGLELINE, DT_CENTER, DT_LEFT, DT_RIGHT, DT_END_ELLIPSIS = (
        0x0004, 0x0020, 0x0001, 0x0000, 0x0002, 0x8000)
    ID_ALL, ID_SELECT, ID_DESELECT, IDOK, IDCANCEL = 100, 200, 201, 1, 2

    try:
        u.SetProcessDPIAware()
    except Exception:
        pass
    dpi = u.GetDpiForSystem() if hasattr(u, "GetDpiForSystem") else 96
    s = max(1.0, dpi / 96.0)
    S = lambda v: int(round(v * s))

    W = 560
    pad, card_x, card_w = 22, 22, 516
    card_y = 20
    title_y = card_y + 16
    desc_y = card_y + 56
    all_y, all_h = card_y + 104, 44
    row_y, row_h = card_y + 158, 38
    card_bottom = row_y + row_h * len(items) + 12
    foot_y = card_bottom + 16
    H = foot_y + 30 + 18

    # 命中区（逻辑坐标，绘制时统一乘 s）
    hits: list[tuple[str, tuple[int, int, int, int]]] = []
    hits.append(("all", (card_x + 12, all_y, card_x + card_w - 12, all_y + all_h)))
    for it in items:
        hits.append((it["key"], (card_x + 12, row_y, card_x + card_w - 12, row_y + row_h)))
        row_y += row_h
    row_y = card_y + 158
    hits += [
        ("select", (pad, foot_y, pad + 64, foot_y + 30)),
        ("deselect", (pad + 72, foot_y, pad + 144, foot_y + 30)),
        ("cancel", (W - pad - 166, foot_y, W - pad - 90, foot_y + 30)),
        ("ok", (W - pad - 82, foot_y, W - pad, foot_y + 30)),
    ]

    state: dict = {"result": None, "checks": {it["key"]: False for it in items},
                   "all": False, "hover": "", "down": ""}

    def sync_all(v: bool):
        state["all"] = v
        for k in state["checks"]:
            state["checks"][k] = v

    def hit(px: int, py: int) -> str:
        x, y = px / s, py / s
        for name, (l, t, r, b) in hits:
            if l <= x <= r and t <= y <= b:
                return name
        return ""

    def font(px: float, weight: int = 400):
        return g.CreateFontW(-S(px), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0,
                             "Microsoft YaHei UI")

    def rrect(hdc, box, fill, stroke=None, radius=6, width=1.0):
        l, t, r, b = [S(v) for v in box]
        br = g.CreateSolidBrush(fill)
        old_b = g.SelectObject(hdc, br)
        pn = g.CreatePen(0, max(1, S(width)), stroke) if stroke is not None else None
        old_p = g.SelectObject(hdc, pn if pn else g.GetStockObject(8))  # NULL_PEN
        if radius > 0:
            g.RoundRect(hdc, l, t, r, b, S(radius * 2), S(radius * 2))
        else:
            g.Rectangle(hdc, l, t, r, b)
        g.SelectObject(hdc, old_b)
        g.SelectObject(hdc, old_p)
        if pn:
            g.DeleteObject(pn)
        g.DeleteObject(br)

    def text(hdc, box, sval, color, px=12, weight=400, align=DT_LEFT | DT_VCENTER | DT_SINGLELINE):
        f = font(px, weight)
        old = g.SelectObject(hdc, f)
        g.SetTextColor(hdc, color)
        g.SetBkMode(hdc, 1)   # TRANSPARENT
        rc = wt.RECT(*[S(v) for v in box])
        u.DrawTextW(hdc, sval, -1, ctypes.byref(rc), align | DT_END_ELLIPSIS)
        g.SelectObject(hdc, old)
        g.DeleteObject(f)

    def checkbox(hdc, x: float, y: float, on: bool):
        rrect(hdc, (x, y, x + 14, y + 14),
              _T["accent"] if on else _T["panel"],
              _T["accent"] if on else _T["btnline"], radius=3)
        if on:
            pn = g.CreatePen(0, max(1, S(1.6)), _T["panel"])
            old = g.SelectObject(hdc, pn)
            g.MoveToEx(hdc, S(x + 3.0), S(y + 7.2), None)
            g.LineTo(hdc, S(x + 5.8), S(y + 10.2))
            g.LineTo(hdc, S(x + 11.2), S(y + 4.0))
            g.SelectObject(hdc, old)
            g.DeleteObject(pn)

    def button(hdc, box, label, primary=False, hover=False):
        if primary:
            rrect(hdc, box, _T["accent_h"] if hover else _T["accent"], radius=5)
            color, weight = _T["panel"], 600
        else:
            rrect(hdc, box, _T["hover"] if hover else _T["panel"], _T["btnline"], radius=5)
            color, weight = _T["ink2"], 400
        text(hdc, box, label, color, 12, weight, DT_CENTER | DT_VCENTER | DT_SINGLELINE)

    def paint(hwnd):
        ps = _PAINTSTRUCT()
        hdc = u.BeginPaint(hwnd, ctypes.byref(ps))
        rrect(hdc, (0, 0, W, H), _T["bg"], radius=0)
        # 白色卡片
        rrect(hdc, (card_x, card_y, card_x + card_w, card_bottom),
              _T["panel"], _T["line"], radius=8)
        # 标题 + 版本
        text(hdc, (card_x + 18, title_y, card_x + card_w - 90, title_y + 30),
             f"卸载 {APP_NAME}", _T["ink"], 16, 600)
        text(hdc, (card_x + card_w - 96, title_y + 6, card_x + card_w - 18, title_y + 26),
             f"v{APP_VERSION}", _T["faint"], 11, 400, DT_RIGHT | DT_VCENTER | DT_SINGLELINE)
        # 说明
        text(hdc, (card_x + 18, desc_y, card_x + card_w - 18, desc_y + 20),
             "选择卸载时要一并清除的内容", _T["muted"], 11.5)
        text(hdc, (card_x + 18, desc_y + 20, card_x + card_w - 18, desc_y + 40),
             "默认仅卸载程序本体；不会删除你自己 LUT 目录里的文件。", _T["faint"], 11)
        # 主开关
        ab = (card_x + 12, all_y, card_x + card_w - 12, all_y + all_h)
        on = state["all"]
        rrect(hdc, ab, _T["accent_soft"] if on else _T["chrome"],
              None if on else _T["line"], radius=6)
        if on:
            rrect(hdc, (ab[0], ab[1] + 6, ab[0] + 3, ab[3] - 6), _T["accent"], radius=0)
        checkbox(hdc, ab[0] + 14, all_y + 15, on)
        text(hdc, (ab[0] + 38, all_y, ab[2] - 14, all_y + all_h),
             "清除所有缓存及产出（缓存、WebView2、备份、设置）",
             _T["accent_ink"] if on else _T["ink2"], 12, 600)
        # 细分项
        ry = row_y
        for i, it in enumerate(items):
            k, checked = it["key"], state["checks"][it["key"]]
            hov = state["hover"] == k
            if checked or hov:
                rrect(hdc, (card_x + 12, ry, card_x + card_w - 12, ry + row_h),
                      _T["row_on"] if checked else _T["hover"], radius=4)
            if i:
                pn = g.CreatePen(0, 1, _T["soft"])
                old_p = g.SelectObject(hdc, pn)
                g.MoveToEx(hdc, S(card_x + 18), S(ry), None)
                g.LineTo(hdc, S(card_x + card_w - 18), S(ry))
                g.SelectObject(hdc, old_p)
                g.DeleteObject(pn)
            checkbox(hdc, card_x + 28, ry + 12, checked)
            tag = f"{_fmt_size(it['size'])} · {it['files']} 个文件" if it["paths"] else "空"
            text(hdc, (card_x + 52, ry, card_x + card_w - 160, ry + row_h),
                 it["label"], _T["ink"] if checked else _T["ink2"], 11.5)
            text(hdc, (card_x + card_w - 158, ry, card_x + card_w - 18, ry + row_h),
                 tag, _T["muted"] if it["paths"] else _T["faint"], 11, 400,
                 DT_RIGHT | DT_VCENTER | DT_SINGLELINE)
            ry += row_h
        # 底部操作条
        button(hdc, hits[1 + len(items)][1], "全选", hover=state["hover"] == "select")
        button(hdc, hits[2 + len(items)][1], "全不选", hover=state["hover"] == "deselect")
        button(hdc, hits[3 + len(items)][1], "取消", hover=state["hover"] == "cancel")
        button(hdc, hits[4 + len(items)][1], "卸载", primary=True, hover=state["hover"] == "ok")
        u.EndPaint(hwnd, ctypes.byref(ps))

    def finish(hwnd, ok: bool):
        state["result"] = dict(state["checks"]) if ok else None
        u.DestroyWindow(hwnd)

    def action(name: str, hwnd):
        if name == "all":
            sync_all(not state["all"])
            u.InvalidateRect(hwnd, None, 0)
        elif name in state["checks"]:
            state["checks"][name] = not state["checks"][name]
            state["all"] = all(state["checks"].values())
            u.InvalidateRect(hwnd, None, 0)
        elif name == "select":
            sync_all(True); u.InvalidateRect(hwnd, None, 0)
        elif name == "deselect":
            sync_all(False); u.InvalidateRect(hwnd, None, 0)
        elif name == "ok":
            finish(hwnd, True)
        elif name == "cancel":
            finish(hwnd, False)

    def wndproc(hwnd, message, wparam, lparam):
        if message == WM_PAINT:
            try:
                paint(hwnd)
            except Exception:
                import traceback
                traceback.print_exc()
            return 0
        if message == WM_LBUTTONDOWN:
            state["down"] = hit(lparam & 0xFFFF, (lparam >> 16) & 0x7FFF)
            return 0
        if message == WM_LBUTTONUP:
            name = hit(lparam & 0xFFFF, (lparam >> 16) & 0x7FFF)
            down = state["down"]; state["down"] = ""
            if name and name == down:
                action(name, hwnd)
            return 0
        if message == WM_MOUSEMOVE:
            name = hit(lparam & 0xFFFF, (lparam >> 16) & 0x7FFF)
            if name != state["hover"]:
                state["hover"] = name
                u.InvalidateRect(hwnd, None, 0)
            u.SetCursor(u.LoadCursorW(None, ctypes.c_void_p(32649 if name else 32512)))  # HAND / ARROW
            return 0
        if message == WM_KEYDOWN:
            if wparam in (0x1B, 0x0D):    # ESC / Enter
                finish(hwnd, wparam == 0x0D)
            return 0
        if message == WM_COMMAND:         # 兼容自动化测试的发送方式
            cid = wparam & 0xFFFF
            if cid == IDOK:
                finish(hwnd, True)
            elif cid == IDCANCEL:
                finish(hwnd, False)
            elif cid == ID_SELECT:
                sync_all(True); u.InvalidateRect(hwnd, None, 0)
            elif cid == ID_DESELECT:
                sync_all(False); u.InvalidateRect(hwnd, None, 0)
            elif cid == ID_ALL:
                action("all", hwnd)
            return 0
        if message == WM_CLOSE:
            finish(hwnd, False); return 0
        if message == WM_DESTROY:
            u.PostQuitMessage(0); return 0
        return u.DefWindowProcW(hwnd, message, wparam, lparam)

    # PyInstaller onefile 解包后的模块不带图标资源，标题栏会退回系统默认图标；
    # 从外层 exe（带 app.ico）显式取图标并设给窗口类与标题栏。
    hicon = None
    try:
        hicon = ctypes.windll.shell32.ExtractIconW(
            ctypes.windll.kernel32.GetModuleHandleW(None), str(exe_path()), 0)
    except Exception:
        pass

    wc = _WNDCLASSW()
    wc.lpfnWndProc = _WNDPROC(wndproc)
    wc.hInstance = ctypes.windll.kernel32.GetModuleHandleW(None)
    wc.hIcon = hicon
    wc.lpszClassName = "LumixLutUninstallDlg"
    u.RegisterClassW(ctypes.byref(wc))
    proc = wc.lpfnWndProc  # 保活

    style = WS_CAPTION | WS_SYSMENU
    rc = wt.RECT(0, 0, S(W), S(H))
    u.AdjustWindowRectEx(ctypes.byref(rc), style, False, 0)
    outer_w, outer_h = rc.right - rc.left, rc.bottom - rc.top
    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    hwnd = u.CreateWindowExW(0, wc.lpszClassName, f"卸载 {APP_NAME}",
                             style,
                             max(0, (sw - outer_w) // 2), max(0, (sh - outer_h) // 2),
                             outer_w, outer_h, None, None, None, None)
    if not hwnd:
        return None
    if hicon:
        u.SendMessageW(hwnd, WM_SETICON, 1, hicon)   # ICON_BIG
        u.SendMessageW(hwnd, WM_SETICON, 0, hicon)   # ICON_SMALL
    # 蓝色标题栏与主程序一致（Win11 支持，Win10 自动忽略）
    try:
        dwm = ctypes.windll.dwmapi
        cap, txt = ctypes.c_uint(_T["accent"]), ctypes.c_uint(_T["panel"])
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), 4)
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(txt), 4)
    except Exception:
        pass
    u.ShowWindow(hwnd, 1)
    u.SetForegroundWindow(hwnd)

    m = wt.MSG()
    while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(m))
        u.DispatchMessageW(ctypes.byref(m))
    if hicon:
        u.DestroyIcon(hicon)
    _ = proc
    return state["result"]


# ────────────────────────── 安装 / 卸载 ──────────────────────────

def write_uninstall_cmd(tgt: Path) -> Path:
    """兼容旧入口：若存在 Uninstall.exe 则转调新卸载界面，否则走传统批处理。"""
    cmd = tgt / "Uninstall.cmd"
    new = tgt / UNINST_EXE
    if new.is_file():
        script = (
            "@echo off\r\n"
            f'start "" "{new}" --go "{tgt}"\r\n'
        )
    else:
        script = (
            "@echo off\r\n"
            "if not \"%~1\"==\"--go\" (\r\n"
            "  copy /Y \"%~f0\" \"%TEMP%\\lumix_lut_uninstall.cmd\" >nul\r\n"
            "  start \"\" /min cmd /c \"\"%TEMP%\\lumix_lut_uninstall.cmd\" --go\"\r\n"
            "  exit /b\r\n"
            ")\r\n"
            "reg delete \"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LUMIXLUTManager\" /f >nul 2>nul\r\n"
            "del \"%USERPROFILE%\\Desktop\\LUMIX LUT Manager.lnk\" >nul 2>nul\r\n"
            "del \"%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\LUMIX LUT Manager.lnk\" >nul 2>nul\r\n"
            "rmdir /S /Q \"%LOCALAPPDATA%\\Programs\\LUMIX LUT Manager\"\r\n"
            "del \"%TEMP%\\lumix_lut_uninstall.cmd\" >nul 2>nul\r\n"
        )
    cmd.write_text(script, encoding="mbcs", errors="replace")
    return cmd


def write_registry(tgt: Path, uninst: Path) -> None:
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY)
    for name, val, typ in [
        ("DisplayName", APP_NAME, winreg.REG_SZ),
        ("DisplayVersion", APP_VERSION, winreg.REG_SZ),
        ("Publisher", PUBLISHER, winreg.REG_SZ),
        ("URLInfoAbout", URL, winreg.REG_SZ),
        ("DisplayIcon", str(tgt / EXE_NAME), winreg.REG_SZ),
        ("InstallLocation", str(tgt), winreg.REG_SZ),
        ("UninstallString", f'"{uninst}" --go "{tgt}"', winreg.REG_SZ),
        ("NoModify", 1, winreg.REG_DWORD),
        ("NoRepair", 1, winreg.REG_DWORD),
    ]:
        winreg.SetValueEx(key, name, 0, typ, val)
    winreg.CloseKey(key)


def install() -> int:
    tgt = target_dir()
    payload = app_dir() / "payload"
    if not (payload / EXE_NAME).is_file():
        msg("安装包损坏：缺少程序文件。", icon=0x10)
        return 1
    try:
        tgt.mkdir(parents=True, exist_ok=True)
        for item in payload.iterdir():
            dst = tgt / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)

        # 把安装器自身放进安装目录作为卸载器，避免额外打一个 exe
        src_exe = exe_path()
        if src_exe.is_file():
            shutil.copy2(src_exe, tgt / UNINST_EXE)

        exe = tgt / EXE_NAME
        make_shortcut(Path(os.environ["USERPROFILE"]) / "Desktop" / f"{APP_NAME}.lnk", exe)
        make_shortcut(Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk", exe)
        write_uninstall_cmd(tgt)
        write_registry(tgt, tgt / UNINST_EXE)

        subprocess.Popen([str(exe)], cwd=str(tgt))
        return 0
    except Exception as e:
        msg(f"安装失败：{e}", icon=0x10)
        return 1


def _inside(path: Path, folder: Path) -> bool:
    try:
        p = str(path.resolve()).lower()
        d = str(folder.resolve()).lower().rstrip("\\/") + "\\"
        return p.startswith(d)
    except OSError:
        return False


def _self_copy_to_temp(tgt: Path) -> bool:
    """从安装目录启动时，把卸载器复制到 TEMP 再跑，以便删掉安装目录。"""
    try:
        src = exe_path()
        name = f"lumix_lut_uninstall_{os.getpid()}_{int(time.time())}.exe"
        dst = Path(os.environ.get("TEMP") or tempfile.gettempdir()) / name
        shutil.copy2(src, dst)
        subprocess.Popen([str(dst), "--go", str(tgt)], cwd=str(dst.parent))
        return True
    except Exception:
        return False


def uninstall(tgt: Path | None = None, selections: dict[str, bool] | None = None) -> int:
    """执行卸载。selections 为 None 时弹交互窗口；测试可注入字典。"""
    tgt = Path(tgt) if tgt else target_dir()
    temp_root = Path(os.environ.get("TEMP") or tempfile.gettempdir())
    # 还在安装目录内运行 → 先复制到 TEMP 重启，避免 Windows 文件占用导致删不掉自己
    if selections is None and _inside(exe_path(), tgt) and not _inside(exe_path(), temp_root):
        if not _self_copy_to_temp(tgt):
            msg("无法启动卸载程序，请手动删除安装目录。", icon=0x10)
            return 1
        return 0

    try:
        if not _close_running_app():
            msg("程序仍在运行，请先关闭 LUMIX LUT Manager 再重试卸载。", icon=0x10)
            return 1

        items = scan_cleanup_items()
        if selections is None:
            selections = ask_uninstall_items(items)
            if selections is None:
                return 0                      # 用户取消

        # 先注销卸载项与快捷方式，再清数据，最后删安装目录
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
        except OSError:
            pass
        for lnk in [
            Path(os.environ["USERPROFILE"]) / "Desktop" / f"{APP_NAME}.lnk",
            Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk",
        ]:
            try:
                lnk.unlink()
            except OSError:
                pass

        cleared, freed_files = [], 0
        freed_bytes = 0
        by_key = {it["key"]: it for it in items}
        for key, on in selections.items():
            if not on or key not in by_key:
                continue
            b, f = delete_paths(by_key[key]["paths"])
            freed_bytes += b
            freed_files += f
            cleared.append(f"{by_key[key]['label']}（{_fmt_size(b)}）")

        if tgt.exists():
            shutil.rmtree(tgt, ignore_errors=True)

        if cleared:
            detail = "\n".join("· " + s for s in cleared)
            msg(f"已卸载 {APP_NAME}，并清除所选内容：\n{detail}\n\n共释放约 {_fmt_size(freed_bytes)}（{freed_files} 个文件）。")
        else:
            msg(f"已卸载 {APP_NAME}。\n设置、缓存与备份均保留在 %LOCALAPPDATA%\\LuminolAssistant。")
        return 0
    except Exception as e:
        msg(f"卸载失败：{e}", icon=0x10)
        return 1


def main() -> int:
    if "--uninstall" in sys.argv or "--go" in sys.argv:
        args = sys.argv[sys.argv.index("--go") + 1:] if "--go" in sys.argv else []
        return uninstall(Path(args[0]) if args else None)
    return install()


if __name__ == "__main__":
    sys.exit(main())

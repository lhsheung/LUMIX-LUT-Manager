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

_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HANDLE), ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE), ("hBrush", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
    ]


def ask_uninstall_items(items: list[dict]) -> dict[str, bool] | None:
    """弹原生窗口让用户选择要清除的项目；取消返回 None。"""
    u = ctypes.windll.user32
    g = ctypes.windll.gdi32
    u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p]
    u.CreateWindowExW.restype = wt.HWND
    u.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u.DefWindowProcW.restype = ctypes.c_ssize_t
    u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u.SendMessageW.restype = ctypes.c_ssize_t

    W = 520
    row_h = 30
    H = 196 + row_h * len(items)
    ID_ALL, ID_SELECT, ID_DESELECT = 100, 200, 201
    IDOK, IDCANCEL = 1, 2
    BS_AUTOCHECKBOX = 0x00000003
    BS_PUSHBUTTON = 0x00000000
    WS_CHILD, WS_VISIBLE = 0x40000000, 0x10000000
    WS_CAPTION, WS_SYSMENU = 0x00C00000, 0x00080000
    BM_GETCHECK, BM_SETCHECK = 0x00F0, 0x00F1
    BST_UNCHECKED, BST_CHECKED = 0, 1
    WM_SETFONT, WM_COMMAND, WM_CLOSE, WM_DESTROY = 0x0030, 0x0111, 0x0010, 0x0002
    WM_CTLCOLORBTN, WM_CTLCOLORSTATIC = 0x0135, 0x0138
    DEFAULT_GUI_FONT, COLOR_BTNFACE = 17, 15
    face_brush = u.GetSysColorBrush(COLOR_BTNFACE)
    font = g.GetStockObject(DEFAULT_GUI_FONT)

    state: dict = {"result": None, "all": 0, "boxes": {}}

    def add(parent, cls, text, style, x, y, w, h, cid):
        hwnd = u.CreateWindowExW(0, cls, text, style | WS_CHILD | WS_VISIBLE,
                                 x, y, w, h, parent, cid, None, None)
        if hwnd and font:
            u.SendMessageW(hwnd, WM_SETFONT, font, 0)
        return hwnd

    def sync_targets(checked: bool):
        v = BST_CHECKED if checked else BST_UNCHECKED
        u.SendMessageW(state["all"], BM_SETCHECK, v, 0)
        for b in state["boxes"].values():
            u.SendMessageW(b, BM_SETCHECK, v, 0)

    def wndproc(hwnd, message, wparam, _lparam):
        if message == WM_COMMAND:
            cid = wparam & 0xFFFF
            if cid == IDOK:
                state["result"] = {
                    key: u.SendMessageW(box, BM_GETCHECK, 0, 0) == BST_CHECKED
                    for key, box in state["boxes"].items()
                }
                u.DestroyWindow(hwnd)
                return 0
            if cid == IDCANCEL:
                state["result"] = None
                u.DestroyWindow(hwnd)
                return 0
            if cid == ID_SELECT:
                sync_targets(True)
                return 0
            if cid == ID_DESELECT:
                sync_targets(False)
                return 0
            if cid == ID_ALL:
                on = u.SendMessageW(state["all"], BM_GETCHECK, 0, 0) == BST_CHECKED
                for b in state["boxes"].values():
                    u.SendMessageW(b, BM_SETCHECK,
                                   BST_CHECKED if on else BST_UNCHECKED, 0)
                return 0
        elif message == WM_CLOSE:
            state["result"] = None
            u.DestroyWindow(hwnd)
            return 0
        elif message in (WM_CTLCOLORBTN, WM_CTLCOLORSTATIC):
            return face_brush
        elif message == WM_DESTROY:
            u.PostQuitMessage(0)
            return 0
        return u.DefWindowProcW(hwnd, message, wparam, _lparam)

    wc = _WNDCLASSW()
    wc.lpfnWndProc = _WNDPROC(wndproc)
    wc.hInstance = ctypes.windll.kernel32.GetModuleHandleW(None)
    wc.lpszClassName = "LumixLutUninstallDlg"
    u.RegisterClassW(ctypes.byref(wc))
    proc = wc.lpfnWndProc  # 保活

    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    hwnd = u.CreateWindowExW(0, wc.lpszClassName, f"卸载 {APP_NAME}",
                             WS_CAPTION | WS_SYSMENU,
                             max(0, (sw - W) // 2), max(0, (sh - H) // 2),
                             W, H, None, None, None, None)
    if not hwnd:
        return None
    if font:
        u.SendMessageW(hwnd, WM_SETFONT, font, 0)

    add(hwnd, "Static", "选择卸载时要一并清除的内容：", 0, 24, 18, W - 48, 24, 0)
    add(hwnd, "Static", "默认仅卸载程序本体；不会删除你自己 LUT 目录里的文件。", 0,
        24, 42, W - 48, 22, 0)
    state["all"] = add(hwnd, "Button", "清除所有缓存及产出（缓存、WebView2、备份、设置）",
                       BS_AUTOCHECKBOX, 24, 74, W - 48, 26, ID_ALL)
    y = 112
    for i, it in enumerate(items):
        tag = f"  [{_fmt_size(it['size'])} / {it['files']} 个文件]" if it["paths"] else "  [无]"
        box = add(hwnd, "Button", it["label"] + tag, BS_AUTOCHECKBOX,
                  40, y, W - 64, 24, 300 + i)
        state["boxes"][it["key"]] = box
        y += row_h
    add(hwnd, "Button", "全选", BS_PUSHBUTTON, 24, y + 10, 82, 30, ID_SELECT)
    add(hwnd, "Button", "全不选", BS_PUSHBUTTON, 116, y + 10, 82, 30, ID_DESELECT)
    add(hwnd, "Button", "卸载", BS_PUSHBUTTON, W - 184, y + 10, 78, 30, IDOK)
    add(hwnd, "Button", "取消", BS_PUSHBUTTON, W - 96, y + 10, 72, 30, IDCANCEL)

    u.ShowWindow(hwnd, 1)
    u.SetForegroundWindow(hwnd)
    # 初始不勾选任何清理项，由用户显式选择
    sync_targets(False)

    msg = wt.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))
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

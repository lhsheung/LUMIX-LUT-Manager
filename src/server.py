#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LUMIX LUT Manager · Web 后端（纯标准库，无第三方依赖）

- 本地 HTTP 服务，只监听 127.0.0.1
- 前端界面由 Edge / WebView2 以「应用窗口」方式打开，视觉就是设计稿本身
- 所有 S5L / _MAP.TXT / S5L.TXT 操作都在这里完成，前端只发 JSON

启动： python server.py [--port 0]
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote

import catalog
import lab
import lab_extra as X

BASE = Path(__file__).resolve().parent.parent          # 工作区根
REPO = BASE / "luminol-build" / "Luminol"
VENV_PY = BASE / "luminol-build" / "pyenv" / "Scripts" / "python.exe"
WEB = Path(__file__).resolve().parent / "web"

S5L_MAGIC = 0x314C3553
S5L_HDR = 64
S5L_TITLE_OFF = 0x10
S5L_TITLE_LEN = 24
S5L_GRID = {22660: 17, 146756: 33}
MAP_NAME = "_MAP.TXT"
LIST_NAME = "S5L.TXT"
EXPORT_NAME = "_EXPORT.TXT"

THUMB_DIR = catalog.CACHE_DIR / "thumbs"
LAB_IMG_HOST = "https://lumix-base.jpn.panasonic.com"

EEPBACKUP = BASE / "my_s5_eeprom_backup"
OFFICIAL_FW = BASE / "luminol-build" / "firmware" / "S5___V29.bin"
CONFIRM_TOKEN = "UNLOCK_S5_V29"


# ────────────────────────────── 无控制台子进程
# 这个工具的界面是 Edge 应用窗口，没有控制台；任何子进程只要带 CONSOLE 子系统
# 就会在桌面闪一个黑框。所以一律：pythonw.exe + CREATE_NO_WINDOW + SW_HIDE。
_CREATE_NO_WINDOW = 0x08000000


def _pyw(exe=None) -> str:
    """把 python.exe 换成同目录的 pythonw.exe。"""
    p = Path(exe or sys.executable)
    if os.name == "nt" and p.suffix.lower() == ".exe" and p.stem.lower() == "python":
        w = p.with_name("pythonw.exe")
        if w.is_file():
            return str(w)
    return str(p)


def _no_console() -> dict:
    if os.name != "nt":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0                      # SW_HIDE
    return {"creationflags": _CREATE_NO_WINDOW, "startupinfo": si}


def _find_node_dir() -> str:
    exe = shutil.which("node")
    if exe:
        return str(Path(exe).parent)
    cands = [Path(r"D:\Software\Tool\nodejs"),
             Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs",
             Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "nodejs"]
    cands += sorted((Path.home() / ".workbuddy" / "binaries" / "node" / "versions").glob("*"))
    for c in cands:
        if (c / "node.exe").is_file():
            return str(c)
    return ""


def _env() -> dict:
    """子进程环境：把 node 目录补进 PATH（safe-updater 校验要 bare `node`）。"""
    env = os.environ.copy()
    nd = _find_node_dir()
    if nd and nd.lower() not in env.get("PATH", "").lower():
        env["PATH"] = nd + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _run(cmd, **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    kw.setdefault("env", _env())
    kw.update(_no_console())
    return subprocess.run([str(x) for x in cmd], **kw)


def _tool_py(script: Path) -> list[str]:
    """烘焙脚本的解释器。

    开发态：项目 venv 的 pythonw（无控制台窗口）。
    打包后：没有独立解释器，改为调用自身 exe 的 --bake 模式（app_main 里分发）。
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, "--bake"]
    base = VENV_PY if VENV_PY.is_file() else Path(sys.executable)
    return [_pyw(base), str(script)]


# ────────────────────────────── S5L 读写（与 GUI 同一套语义）
def s5l_read(p: Path) -> dict:
    raw = p.read_bytes()
    if len(raw) < S5L_HDR:
        raise ValueError("文件过短")
    magic, _ver, _flags, crc = struct.unpack_from("<4I", raw, 0)
    if magic != S5L_MAGIC:
        raise ValueError("不是 S5L1 容器")
    tb = raw[S5L_TITLE_OFF:S5L_TITLE_OFF + S5L_TITLE_LEN].split(b"\x00", 1)[0]
    return {
        "title": tb.decode("utf-8", "replace"),
        "grid": S5L_GRID.get(len(raw), 0),
        "size": len(raw),
        "crc_ok": (zlib.crc32(raw[S5L_HDR:]) & 0xFFFFFFFF) == crc,
    }


def s5l_write_title(p: Path, title: str) -> None:
    """只改 0x10 处的 24 字节标题；CRC 覆盖区从 0x40 开始，不受影响。"""
    raw = bytearray(p.read_bytes())
    b = title.encode("utf-8")[:S5L_TITLE_LEN - 1]
    raw[S5L_TITLE_OFF:S5L_TITLE_OFF + S5L_TITLE_LEN] = b + b"\x00" * (S5L_TITLE_LEN - len(b))
    p.write_bytes(bytes(raw))


def _fit_title(s: str) -> str:
    """把机内显示名裁到 S5L 头标题位以内（UTF-8 安全，不劈断多字节字符）。"""
    return s.encode("utf-8")[:S5L_TITLE_LEN - 1].decode("utf-8", "ignore")


def map_read(d: Path) -> dict:
    out: dict[str, dict] = {}
    f = d / MAP_NAME
    if not f.is_file():
        return out
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        c = line.split("\t")
        if len(c) < 2:
            continue
        out[c[0].strip()] = {
            "orig": c[1].strip(),
            "fmt": (c[2].strip() if len(c) > 2 else ""),
            "grid": (c[3].strip() if len(c) > 3 else ""),
            "src": (c[4].strip() if len(c) > 4 else ""),
            "ts": (c[5].strip() if len(c) > 5 else ""),
            "style": (c[6].strip() if len(c) > 6 else ""),
            "preview": (c[7].strip() if len(c) > 7 else ""),
        }
    return out


def map_write(d: Path, m: dict) -> None:
    rows = []
    for k in sorted(m):
        r = m[k]
        rows.append("\t".join([k, r.get("orig", ""), r.get("fmt", ""), r.get("grid", ""),
                               r.get("src", ""), r.get("ts", ""),
                               r.get("style", ""), r.get("preview", "")]).rstrip("\t"))
    (d / MAP_NAME).write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")


def list_rebuild(d: Path) -> int:
    files = sorted(d.glob("*.S5L"), key=lambda p: p.name)
    for p in files:
        if not p.stem.isdigit():
            raise ValueError(f"文件名不是数字：{p.name}")
    (d / LIST_NAME).write_text("\n".join(p.name for p in files) + ("\n" if files else ""),
                               encoding="utf-8", newline="")
    return len(files)


# ────────────────────────────── 磁盘
def list_drives() -> list[dict]:
    k32 = ctypes.windll.kernel32
    buf = ctypes.create_unicode_buffer(512)
    k32.GetLogicalDriveStringsW(512, buf)
    out = []
    for root in [x for x in buf[:].split("\x00") if x]:
        t = k32.GetDriveTypeW(ctypes.c_wchar_p(root))
        label = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        k32.GetVolumeInformationW(ctypes.c_wchar_p(root), label, 261, None, None, None, fs, 261)
        free = ctypes.c_ulonglong(0)
        total = ctypes.c_ulonglong(0)
        if k32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), ctypes.byref(free),
                                   ctypes.byref(total), None):
            gb = free.value / (1024 ** 3)
        else:
            gb = 0.0
        out.append({"root": root, "type": t, "label": label.value, "free": round(gb, 1)})
    return out


def _pick(kind: str, initial: str) -> list[str]:
    """在无控制台的子进程里开原生选择框。

    结果写进临时文件而不是 stdout：pythonw.exe 的 std 句柄不可靠，
    用文件交接就不依赖控制台存在与否。
    """
    import tempfile

    if kind == "dir":
        call = ("ps=[fd.askdirectory(parent=r,title='选择 LUT 目录',"
                "initialdir=sys.argv[1],mustexist=True)]")
    else:
        call = ("ps=fd.askopenfilenames(parent=r,title='选择 .cube / .vlt',"
                "initialdir=sys.argv[1],"
                "filetypes=[('3D LUT','*.cube *.CUBE *.vlt *.VLT'),('全部文件','*.*')])")

    code = ("import sys, tkinter as tk, tkinter.filedialog as fd;"
            "r=tk.Tk(); r.withdraw(); r.attributes('-topmost',True); r.update();"
            + call + ";"
            "r.destroy();"
            "open(sys.argv[2],'w',encoding='utf-8').write('\\n'.join([p for p in ps if p]))")

    fd_, name = tempfile.mkstemp(prefix="s5pick_", suffix=".txt")
    os.close(fd_)
    tmp = Path(name)
    try:
        _run([_pyw(sys.executable), "-c", code,
              initial or str(Path.home()), str(tmp)], timeout=900)
        return [x.strip() for x in tmp.read_text(encoding="utf-8", errors="replace").splitlines()
                if x.strip()]
    except Exception:
        return []
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


# ────────────────────────────── 原生对话框（打包后没有独立解释器可用）
class _OPENFILENAMEW(ctypes.Structure):
    _fields_ = [("lStructSize", ctypes.c_uint32), ("hwndOwner", ctypes.c_void_p),
                ("hInstance", ctypes.c_void_p), ("lpstrFilter", ctypes.c_wchar_p),
                ("lpstrCustomFilter", ctypes.c_wchar_p), ("nMaxCustFilter", ctypes.c_uint32),
                ("nFilterIndex", ctypes.c_uint32), ("lpstrFile", ctypes.c_wchar_p),
                ("nMaxFile", ctypes.c_uint32), ("lpstrFileTitle", ctypes.c_wchar_p),
                ("nMaxFileTitle", ctypes.c_uint32), ("lpstrInitialDir", ctypes.c_wchar_p),
                ("lpstrTitle", ctypes.c_wchar_p), ("flags", ctypes.c_uint32),
                ("nFileOffset", ctypes.c_uint16), ("nFileExtension", ctypes.c_uint16),
                ("lpstrDefExt", ctypes.c_wchar_p), ("lCustData", ctypes.c_void_p),
                ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", ctypes.c_wchar_p),
                ("pvReserved", ctypes.c_void_p), ("dwReserved", ctypes.c_uint32),
                ("FlagsEx", ctypes.c_uint32)]


def native_open_files(initial: str = "") -> list[str]:
    """多选文件（GetOpenFileNameW）。打包后用它，避免依赖 python 子进程。"""
    buf = ctypes.create_unicode_buffer(65536)
    filt = "3D LUT\0*.cube;*.vlt\0全部文件\0*.*\0\0"
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    ofn.lpstrFilter = filt
    ofn.lpstrFile = ctypes.cast(buf, ctypes.c_wchar_p)
    ofn.nMaxFile = 65536
    ofn.lpstrInitialDir = initial or None
    ofn.lpstrTitle = "选择 .cube / .vlt（可多选）"
    ofn.flags = 0x00080000 | 0x00001000 | 0x00000008 | 0x00080000 | 0x20000000
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return []
    raw = ctypes.wstring_at(ofn.lpstrFile)
    return [x for x in raw.split("\0") if x.strip()]


def native_pick_dir(initial: str = "") -> str:
    """选目录（SHBrowseForFolderW）。"""
    class _BROWSEINFO(ctypes.Structure):
        _fields_ = [("hwndOwner", ctypes.c_void_p), ("pidlRoot", ctypes.c_void_p),
                    ("pszDisplayName", ctypes.c_wchar_p), ("lpszTitle", ctypes.c_wchar_p),
                    ("ulFlags", ctypes.c_uint), ("lpfn", ctypes.c_void_p),
                    ("lParam", ctypes.c_void_p), ("iImage", ctypes.c_int)]

    class _GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16),
                    ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    disp = ctypes.create_unicode_buffer(260)
    bi = _BROWSEINFO()
    bi.pszDisplayName = ctypes.cast(disp, ctypes.c_wchar_p)
    bi.lpszTitle = "选择 LUT 文件夹"
    bi.ulFlags = 0x00000001 | 0x00000040          # RETURNONLYFSDIRS | EDITBOX
    pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return ""
    path = ctypes.create_unicode_buffer(1024)
    got = shell32.SHGetPathFromIDListW(pidl, path)
    ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
    return path.value if got else ""


def pick_dir(initial: str = "") -> str:
    """选目录。打包后没有独立解释器，必须走 Windows 原生对话框，否则会拿 exe 当解释器跑。"""
    if getattr(sys, "frozen", False):
        return native_pick_dir(initial)
    got = _pick("dir", initial)
    return got[0] if got else ""


def pick_files(initial: str = "") -> list[str]:
    if getattr(sys, "frozen", False):
        return native_open_files(initial)
    return _pick("files", initial)


# ────────────────────────────── LUT 状态
_state = {"dir": "", "drive": "", "target": ""}


def lut_dir() -> Path:
    if _state["dir"]:
        return Path(_state["dir"])
    drives = list_drives()
    for d in drives:
        p = Path(d["root"]) / "LUT"
        if p.is_dir():
            return p
    return BASE / "LUT"


def lut_rows() -> list[dict]:
    d = lut_dir()
    if not d.is_dir():
        return []
    m = map_read(d)
    rows = []
    for p in sorted(d.glob("*.S5L")):
        rec = m.get(p.name, {})
        try:
            info = s5l_read(p)
            bad = False
        except Exception:
            info = {"title": "", "grid": 0, "size": p.stat().st_size, "crc_ok": False}
            bad = True
        rows.append({
            "file": p.name, "slot": p.stem, "title": info["title"],
            "orig": rec.get("orig", ""), "fmt": rec.get("fmt", ""),
            "grid": info["grid"], "size": info["size"], "crc": info["crc_ok"],
            "src": rec.get("src", ""), "ts": rec.get("ts", ""),
            "style": rec.get("style", ""), "preview": rec.get("preview", ""),
            "bad": bad,
        })
    return rows


def state_payload() -> dict:
    d = lut_dir()
    rows = lut_rows()
    srcs: dict[str, int] = {}
    stys: dict[str, int] = {}
    for r in rows:
        k = r["src"] or "（未记录来源）"
        srcs[k] = srcs.get(k, 0) + 1
        k2 = r["style"] or "（未标注格调）"
        stys[k2] = stys.get(k2, 0) + 1
    drives = list_drives()
    target = _state["target"]
    if not target:
        for x in drives:
            if x["type"] == 2:              # DRIVE_REMOVABLE
                target = x["root"]
                break
    return {
        "drives": drives,
        "target": target,
        "lut_dir": str(d),
        "lut_exists": d.is_dir(),
        "rows": rows,
        "sources": [{"name": k, "n": v} for k, v in sorted(srcs.items(), key=lambda x: -x[1])],
        "styles": [{"name": k, "n": v} for k, v in sorted(stys.items(), key=lambda x: -x[1])],
        "host": os.environ.get("COMPUTERNAME", ""),
        "inst": {
            "backup_done": (EEPBACKUP / "eeprom_backup_manifest.json").is_file(),
            "unlock_done": (EEPBACKUP / "unlock_snapshot.json").is_file(),
            "backup_dir": str(EEPBACKUP),
            "official_fw": OFFICIAL_FW.is_file(),
            "repro": str(REPO),
        },
    }


# ────────────────────────────── 安装/维护任务（复用原有脚本）
_tasks: dict[int, dict] = {}
_task_seq = [0]
_task_lock = threading.Lock()

ACTIONS = {
    "backup":  ("s5_usb_deploy.py", "备份相机 EEPROM"),
    "stage":   ("deploy_sd.py",     "配 SD 卡"),
    "unlock":  ("s5_usb_deploy.py", "解锁机身"),
    "rescue":  ("deploy_sd.py",     "制作救砖卡"),
    "sync":    ("deploy_sd.py",     "热更新 SD 卡"),
    "audit":   ("deploy_sd.py",     "SD 卡体检"),
    "restore": ("s5_usb_deploy.py", "还原机身 RAM"),
}


def _need_target(target: str) -> str:
    if not target:
        raise ValueError("还没有选择 SD 卡盘符")
    if not Path(target).is_dir():
        raise ValueError(f"SD 卡目录不存在：{target}")
    return target


def build_args(action: str, target: str = "") -> list[str]:
    """每个动作对应上游脚本的真实子命令与必填参数。"""
    if action == "backup":
        return ["backup-eeprom", "--out-dir", str(EEPBACKUP)]
    if action == "stage":
        return ["stage-first-flash", "--target", _need_target(target)]
    if action == "sync":
        return ["sync-mods", "--target", _need_target(target)]
    if action == "audit":
        return ["audit", "--target", _need_target(target)]
    if action == "rescue":
        t = _need_target(target)
        if not OFFICIAL_FW.is_file():
            raise ValueError(f"缺少官方固件，救砖卡无法制作：{OFFICIAL_FW}")
        return ["make-rescue", "--official", str(OFFICIAL_FW), "--target", t]
    if action == "unlock":
        if not (EEPBACKUP / "eeprom_backup_manifest.json").is_file():
            raise ValueError("还没有 EEPROM 备份，先做第 1 步")
        return ["unlock-flash",
                "--backup-dir", str(EEPBACKUP),
                "--confirm", CONFIRM_TOKEN,
                "--snapshot", str(EEPBACKUP / "unlock_snapshot.json")]
    if action == "restore":
        snap = EEPBACKUP / "unlock_snapshot.json"
        if not snap.is_file():
            raise ValueError("没有找到 unlock_snapshot.json，无法还原")
        return ["restore-ram", "--snapshot", str(snap)]
    raise ValueError("未知动作")


def run_action(action: str, target: str = "") -> int:
    if action not in ACTIONS:
        raise ValueError("未知动作")
    script, title = ACTIONS[action]
    args = build_args(action, target)          # 参数不合法就直接抛，前端能看到原因
    path = REPO / "tools" / script
    with _task_lock:
        _task_seq[0] += 1
        tid = _task_seq[0]
        _tasks[tid] = {"title": title, "lines": [], "rc": None}
    cmd = _tool_py(path) + args

    def _worker():
        t = _tasks[tid]
        try:
            t["lines"].append(">> " + " ".join(cmd[1:]))
            proc = subprocess.Popen(cmd, cwd=str(REPO), stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=_env(), **_no_console())
            for line in proc.stdout:
                t["lines"].append(line.rstrip("\n"))
                if len(t["lines"]) > 4000:
                    del t["lines"][:1000]
            t["rc"] = proc.wait()
        except Exception as exc:
            t["lines"].append(f"启动失败：{exc}")
            t["rc"] = -1
    threading.Thread(target=_worker, daemon=True).start()
    return tid


# ────────────────────────────── 生命周期
# 窗口关掉后后端不该继续赖在后台。做法：页面每 20 秒 ping 一次，
# 关窗时用 sendBeacon 打 /api/bye；8 秒内没有新的 /api 请求才真退出
# （这样刷新页面 / 跳转 hash 不会把后端误杀）。ping 断掉超过 5 分钟也自动退。
_last_ping = [0.0]
_bye_at = [0.0]
_idle_exit = [False]


def _touch() -> None:
    _last_ping[0] = time.time()
    if _bye_at[0] and _last_ping[0] > _bye_at[0]:
        _bye_at[0] = 0.0            # 有人在用，取消关停


def _watchdog() -> None:
    while True:
        time.sleep(2)
        now = time.time()
        if _bye_at[0] and _last_ping[0] <= _bye_at[0] and now - _bye_at[0] > 8:
            os._exit(0)
        if _last_ping[0] and not _bye_at[0] and now - _last_ping[0] > 300:
            os._exit(0)


# ────────────────────────────── HTTP
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8", ".svg": "image/svg+xml",
        ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2"}


# ────────────────────────────── LUMIX Lab → S5L
_STYLE_RE = re.compile(r"#\s*LUMIXPHOTOSTYLE\s+([A-Za-z0-9_]+)", re.I)
_SIZE_RE = re.compile(r"LUT_3D_SIZE\s+(\d+)", re.I)
_TITLE_RE = re.compile(r'TITLE\s+"([^"]*)"', re.I)


def cube_meta(raw: bytes) -> dict:
    head = raw[:4096].decode("utf-8", "replace")
    ms = _STYLE_RE.search(head)
    mg = _SIZE_RE.search(head)
    mt = _TITLE_RE.search(head)
    return {
        "style": ms.group(1).upper() if ms else "",
        "grid": int(mg.group(1)) if mg else 33,
        "title": mt.group(1) if mt else "",
    }


def import_from_lab(code: str, creator_name: str = "", creator_code: str = "") -> dict:
    """下载官方包 → 取 cube → 烘焙成 S5L → 排下一个空槽 → 记录来源与格调。"""
    d = lut_dir()
    d.mkdir(parents=True, exist_ok=True)
    name, cube = lab.download_cube(code)
    meta = cube_meta(cube)
    grid = 17 if meta["grid"] <= 17 else 33
    # 格调 / 预览图优先用目录库里已拉到的真实数据，其次用 cube 头部 #LUMIXPHOTOSTYLE
    cine = catalog.by_code(code) or {}
    style = cine.get("style") or meta["style"]
    preview = cine.get("thumb", "")
    base = meta["title"] or Path(name).stem
    title = _fit_title(f"{style}-{base}" if style else base)

    # 忠实行为（原项目 Downloader.fetchAndSave + DlSql.recordDownload）：
    # 把 .cube 存到公共 Downloads/LUMIX_LUT 并记入下载记录（不只烘焙进相机槽位）。
    X.LUT_OUT.mkdir(parents=True, exist_ok=True)
    out_cube = X.LUT_OUT / name
    out_cube.write_bytes(cube)
    X.record_download({"code": code, "cube_name": name, "bytes": len(cube),
                       "display_path": str(out_cube),
                       "title": meta["title"] or Path(name).stem,
                       "creator_name": creator_name})

    tmp = d / "__lab_tmp.cube"
    tmp.write_bytes(cube)
    used = {int(x.stem) for x in d.glob("*.S5L") if x.stem.isdigit()}
    slot = 1
    while slot in used:
        slot += 1
    dst = d / f"{slot:03d}.S5L"
    bake = REPO / "tools" / "bake_s5l.py"
    try:
        cp = _run(_tool_py(bake) + ["--input", str(tmp), "--out", str(dst),
                                    "--size", str(grid), "--title", title])
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    if cp.returncode != 0 or not dst.is_file():
        raise RuntimeError((cp.stderr or cp.stdout or "烘焙失败")[-300:])

    m = map_read(d)
    import datetime
    m[dst.name] = {
        "orig": name, "fmt": "CUBE", "grid": str(grid),
        "src": f"LUMIX Lab · {creator_name or creator_code or code}",
        "ts": datetime.date.today().isoformat(),
        "style": style, "preview": preview,
    }
    map_write(d, m)
    list_rebuild(d)
    return {"slot": slot, "file": dst.name, "title": title, "style": style,
            "grid": grid, "orig": name}


def _sy_download(a: dict) -> dict:
    """抓当前 zip → 解全部 LUT → 存一份到 Downloads/LUMIX_LUT → 烘焙成 S5L。"""
    cat = a.get("cat", "25周年专属")
    preview = a.get("preview", "")
    files, zip_url = X.songying_fetch(cat, preview)
    X.LUT_OUT.mkdir(parents=True, exist_ok=True)
    saved, baked = [], []
    d = lut_dir()
    used = {int(x.stem) for x in d.glob("*.S5L") if x.stem.isdigit()}
    m = map_read(d)
    import datetime
    slot = 1
    for name, raw in files:
        out = X.LUT_OUT / name
        out.write_bytes(raw)
        saved.append(str(out))
        meta = cube_meta(raw)
        grid = 17 if meta["grid"] <= 17 else 33
        style = meta["style"]
        base = meta["title"] or Path(name).stem
        title = _fit_title(f"{style}-{base}" if style else base)
        while slot in used:
            slot += 1
        dst = d / f"{slot:03d}.S5L"
        tmp = d / "__sy_tmp_lut"
        tmp.write_bytes(raw)
        bake = REPO / "tools" / "bake_s5l.py"
        try:
            cp = _run(_tool_py(bake) + ["--input", str(tmp), "--out", str(dst),
                                        "--size", str(grid), "--title", title])
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
        if cp.returncode == 0 and dst.is_file():
            m[dst.name] = {"orig": name, "fmt": name.rsplit(".", 1)[-1].upper(),
                           "grid": str(grid), "src": f"松影俱乐部 · {cat}",
                           "ts": datetime.date.today().isoformat(), "style": style,
                           "preview": a.get("preview", "")}
            used.add(slot)
            baked.append(dst.name)
        slot += 1
    map_write(d, m)
    list_rebuild(d)
    for name, raw in files:
        X.record_download({"code": (a.get("code") or ("sy:" + cat + ":" + name)),
                           "cube_name": name, "bytes": len(raw),
                           "display_path": str(X.LUT_OUT / name),
                           "title": a.get("title", ""), "creator_name": ""})
    return {"ok": True, "saved": saved, "baked": baked, "state": state_payload()}


def _lab_sync_worker() -> None:
    try:
        lab.sync_catalog()
        X.save_settings(last_sync=time.time())
    except Exception:
        pass


def _lab_enrich_worker(max_: int | None = None) -> None:
    try:
        lab.enrich(max_)
        lab.mark_enriched_lang(lab.lang())
    except Exception:
        pass


# ────────────────────────────── 样张缩略图缓存（对应「离线样张缓存」设置）
def _thumb_path(p: str) -> Path:
    h = hashlib.sha1(p.encode("utf-8")).hexdigest()[:24]
    ext = ".png" if p.lower().endswith(".png") else ".jpg"
    return THUMB_DIR / (h + ext)


def _thumb_fetch(p: str) -> bytes:
    url = p if p.startswith("http") else LAB_IMG_HOST + p
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/126 Safari/537.36",
        "Referer": LAB_IMG_HOST + "/",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def _warm_thumbs() -> None:
    """把当前库里的官方样张预先抓到本地（供离线浏览）。"""
    try:
        items = catalog.ranking(99999, "")
    except Exception:
        return
    try:
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    for r in items:
        p = r.get("thumb") or ""
        if not p or p.startswith("http"):
            continue
        f = _thumb_path(p)
        if f.is_file():
            continue
        try:
            f.write_bytes(_thumb_fetch(p))
        except Exception:
            pass
        time.sleep(0.15)                      # 别把官方图床打太快


def _auto_sync_start() -> None:
    """启动时按「自动更新」设置决定是否同步一次。"""
    try:
        if not X.should_auto_sync():
            return
        lab.sync_catalog()
        X.save_settings(last_sync=time.time())
    except Exception:
        pass


def _clear_thumbs() -> None:
    try:
        if THUMB_DIR.is_dir():
            for p in THUMB_DIR.iterdir():
                try:
                    p.unlink()
                except OSError:
                    pass
    except Exception:
        pass


def _thumbs_bytes() -> int:
    try:
        if not THUMB_DIR.is_dir():
            return 0
        return sum(p.stat().st_size for p in THUMB_DIR.iterdir() if p.is_file())
    except Exception:
        return 0


def _mk_filter(a: dict) -> "catalog.Filter":
    def _split(v):
        if not v:
            return []
        return [x.strip() for x in str(v).split(",") if x.strip()]

    f = catalog.Filter()
    f.genres = _split(a.get("genres")) or _split(a.get("genre"))
    f.styles = _split(a.get("styles")) or _split(a.get("style"))
    f.countries = _split(a.get("countries")) or _split(a.get("country"))
    f.creator = a.get("creator") or ""
    f.keyword = a.get("kw") or ""
    f.sort = catalog.SORT_TITLE if a.get("sort") == "name" else catalog.SORT_DOWNLOADS
    f.enrichedOnly = bool(a.get("enriched_only"))
    return f


def _set_clipboard(text: str) -> None:
    if os.name != "nt":
        return
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    k32 = ctypes.windll.kernel32
    u32 = ctypes.windll.user32
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    data = (text or "").encode("utf-16-le") + b"\x00\x00"
    if not u32.OpenClipboard(None):
        return
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            return
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        u32.SetClipboardData(CF_UNICODETEXT, ctypes.c_void_p(h))
    finally:
        u32.CloseClipboard()


class Handler(BaseHTTPRequestHandler):
    server_version = "LuminolWeb/1.0"

    def log_message(self, fmt, *args):   # 安静
        pass

    # ---- 输出
    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _file(self, rel: str):
        p = (WEB / rel).resolve()
        if not str(p).startswith(str(WEB.resolve())) or not p.is_file():
            self.send_error(404)
            return
        data = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(p.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _bytes(self, data: bytes, ctype: str, cache: str = "public, max-age=86400"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _thumb(self, p: str):
        if not p or not (p.startswith("/lut/") or p.startswith(("http://", "https://"))):
            return self._json({"ok": False, "err": "bad path"}, 400)
        cache_on = bool(X.settings().get("cache_samples"))
        f = _thumb_path(p)
        ctype = "image/png" if p.lower().endswith(".png") else "image/jpeg"
        if cache_on and f.is_file():
            return self._bytes(f.read_bytes(), ctype)
        if not cache_on:
            url = p if p.startswith("http") else LAB_IMG_HOST + p
            self.send_response(302)
            self.send_header("Location", url)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            data = _thumb_fetch(p)
        except Exception as exc:
            return self._json({"ok": False, "err": str(exc)}, 502)
        try:
            THUMB_DIR.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        except OSError:
            pass
        return self._bytes(data, ctype)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    # ---- 路由
    def do_GET(self):
        u = urlparse(self.path)
        if u.path.startswith("/api"):
            _touch()
        q = parse_qs(u.query)
        if u.path == "/" or u.path == "/index.html":
            return self._file("app.html")
        if u.path == "/api/state":
            return self._json(state_payload())
        if u.path == "/api/ping":
            _last_ping[0] = time.time()
            return self._json({"ok": True})
        if u.path == "/api/thumb":
            return self._thumb(q.get("p", [""])[0])
        if u.path == "/api/runlog":
            tid = int(q.get("id", ["0"])[0])
            since = int(q.get("since", ["0"])[0])
            t = _tasks.get(tid)
            if not t:
                return self._json({"lines": [], "next": since, "rc": None, "done": True})
            lines = t["lines"][since:]
            return self._json({"lines": lines, "next": since + len(lines),
                               "rc": t["rc"], "done": t["rc"] is not None,
                               "title": t["title"]})
        # 静态
        return self._file(u.path.lstrip("/"))

    def do_POST(self):
        u = urlparse(self.path)
        if u.path.startswith("/api"):
            _touch()
        a = self._body()
        d = lut_dir()
        try:
            if u.path == "/api/bye":
                if _idle_exit[0]:
                    _bye_at[0] = time.time()
                return self._json({"ok": True})

            if u.path == "/api/lut/dir":
                p = Path(a.get("dir", ""))
                if not p.is_dir():
                    return self._json({"ok": False, "err": "目录不存在"}, 400)
                _state["dir"] = str(p)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/pickdir":
                p = pick_dir(str(d))
                if p:
                    _state["dir"] = p
                return self._json({"ok": bool(p), "dir": p, "state": state_payload()})

            if u.path == "/api/target/pick":
                p = pick_dir(_state.get("target") or "")
                if p:
                    _state["target"] = p
                return self._json({"ok": bool(p), "target": p, "state": state_payload()})

            if u.path == "/api/reveal":
                want = Path(a.get("path", ""))
                allowed = [EEPBACKUP, REPO / "out", REPO / "out" / "mods", lut_dir(), BASE]
                hit = next((x for x in allowed if want.resolve() == x.resolve()), None)
                if not hit or not hit.exists():
                    return self._json({"ok": False, "err": "路径不在允许范围内"}, 400)
                if sys.platform == "win32":
                    os.startfile(str(hit))        # noqa: S606 — 打开资源管理器，无控制台
                return self._json({"ok": True})

            if u.path == "/api/lut/rename":
                f = d / a["file"]
                title = (a.get("title") or "").strip()
                if not title:
                    return self._json({"ok": False, "err": "名字不能为空"}, 400)
                if len(title.encode("utf-8")) > S5L_TITLE_LEN - 1:
                    return self._json({"ok": False, "err": "超过 23 字节"}, 400)
                s5l_write_title(f, title)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/source":
                m = map_read(d)
                f = a["file"]
                rec = m.get(f, {"orig": "", "fmt": "", "grid": "", "ts": ""})
                rec["src"] = (a.get("src") or "").strip()
                m[f] = rec
                map_write(d, m)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/orig":
                m = map_read(d)
                f = a["file"]
                rec = m.get(f, {"fmt": "", "grid": "", "src": "", "ts": ""})
                rec["orig"] = (a.get("orig") or "").strip()
                m[f] = rec
                map_write(d, m)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/move":
                files = a.get("files") or []
                delta = int(a.get("delta", 0))
                names = [p.name for p in sorted(d.glob("*.S5L"), key=lambda p: p.name)]
                idxs = sorted(names.index(f) for f in files if f in names)
                m = map_read(d)
                order = list(names)
                if delta <= -9999:
                    picked = [order[i] for i in idxs]
                    order = picked + [n for n in order if n not in picked]
                elif delta < 0:
                    for i in idxs:
                        if i == 0 or i - 1 in idxs:
                            continue
                        order[i - 1], order[i] = order[i], order[i - 1]
                else:
                    for i in reversed(idxs):
                        if i >= len(order) - 1 or i + 1 in idxs:
                            continue
                        order[i + 1], order[i] = order[i], order[i + 1]
                tmp = []
                for i, n in enumerate(order, 1):
                    t = d / f"__mv{i:03d}.S5L"
                    (d / n).rename(t)
                    tmp.append(t)
                nm = {}
                for i, (t, old) in enumerate(zip(tmp, order), 1):
                    new = f"{i:03d}.S5L"
                    t.rename(d / new)
                    if old in m:
                        nm[new] = m[old]
                map_write(d, nm)
                list_rebuild(d)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/reorder":
                order = [str(x) for x in (a.get("order") or [])]
                names = [p.name for p in sorted(d.glob("*.S5L"), key=lambda p: p.name)]
                order = [n for n in order if n in names]
                order += [n for n in names if n not in order]
                m = map_read(d)
                tmp = []
                for i, n in enumerate(order, 1):
                    t = d / f"__mv{i:03d}.S5L"
                    (d / n).rename(t)
                    tmp.append(t)
                nm = {}
                for i, (t, old) in enumerate(zip(tmp, order), 1):
                    new = f"{i:03d}.S5L"
                    t.rename(d / new)
                    if old in m:
                        nm[new] = m[old]
                map_write(d, nm)
                list_rebuild(d)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/delete":
                m = map_read(d)
                for f in a.get("files") or []:
                    p = d / f
                    if p.is_file():
                        p.unlink()
                    m.pop(f, None)
                map_write(d, m)
                list_rebuild(d)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/rebuild":
                n = list_rebuild(d)
                return self._json({"ok": True, "n": n, "state": state_payload()})

            if u.path == "/api/lut/export":
                m = map_read(d)
                rows = ["槽位\t机内显示名\t原始文件\t格式\t网格\t来源\t字节\t校验"]
                for r in lut_rows():
                    rows.append(f"{r['slot']}\t{r['title']}\t{r['orig'] or '-'}\t"
                                f"{r['fmt'] or '-'}\t{r['grid'] or '?'}\t{r['src'] or '-'}\t"
                                f"{r['size']:,}\t{'OK' if r['crc'] else 'X'}")
                out = d / EXPORT_NAME
                out.write_text("\n".join(rows) + "\n", encoding="utf-8-sig")
                return self._json({"ok": True, "path": str(out)})

            if u.path == "/api/lut/import":
                paths = a.get("paths") or pick_files(str(d))
                if not paths:
                    return self._json({"ok": False, "err": "未选择文件"})
                bake = REPO / "tools" / "bake_s5l.py"
                m = map_read(d)
                used = {int(p.stem) for p in d.glob("*.S5L") if p.stem.isdigit()}
                slot, ok, fail, log = 1, 0, 0, []
                import datetime
                for src in paths:
                    while slot in used:
                        slot += 1
                    sp = Path(src)
                    ext = sp.suffix.lower().lstrip(".")
                    dst = d / f"{slot:03d}.S5L"
                    grid = 33 if ext == "cube" else 17
                    try:
                        head = sp.read_bytes()[:2048].decode("utf-8", "replace")
                        mm = re.search(r"LUT_3D_SIZE\s+(\d+)", head)
                        if mm:
                            grid = 17 if int(mm.group(1)) <= 17 else 33
                    except Exception:
                        pass
                    cp = _run(_tool_py(bake) + ["--input", str(sp), "--out", str(dst),
                                                "--size", str(grid), "--title", sp.stem[:20]])
                    if cp.returncode == 0 and dst.is_file():
                        m[dst.name] = {"orig": sp.name, "fmt": ext.upper(), "grid": str(grid),
                                       "src": sp.parent.name,
                                       "ts": datetime.date.today().isoformat()}
                        used.add(slot)
                        ok += 1
                    else:
                        fail += 1
                        log.append((cp.stderr or cp.stdout or "")[-300:])
                    slot += 1
                map_write(d, m)
                list_rebuild(d)
                return self._json({"ok": True, "okn": ok, "fail": fail, "log": log,
                                   "state": state_payload()})

            if u.path == "/api/lut/style":
                m = map_read(d)
                f = a["file"]
                rec = m.get(f, {"orig": "", "fmt": "", "grid": "", "src": "", "ts": ""})
                rec["style"] = (a.get("style") or "").strip().upper()
                m[f] = rec
                map_write(d, m)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/sy/list":
                return self._json({"ok": True, "rows": X.songying_list(a.get("cat", "25周年专属"))})

            if u.path == "/api/sy/download":
                return self._json(self._sy_download(a))

            if u.path == "/api/lab/downloads":
                return self._json({"ok": True, "rows": X.downloads()})

            if u.path == "/api/lab/dlremove":
                ok = X.delete_download(a.get("code", ""), bool(a.get("remove_file")))
                return self._json({"ok": ok})

            if u.path == "/api/lab/dlopen":
                folder = Path(a.get("path", str(X.LUT_OUT)))
                target = folder if folder.is_dir() else folder.parent
                try:
                    subprocess.Popen(["explorer", str(target)])
                    return self._json({"ok": True})
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)})

            if u.path == "/api/lab/dlexplore":
                p = Path(a.get("path", ""))
                if not p.exists():
                    return self._json({"ok": False, "err": "文件不存在"}, 400)
                try:
                    if sys.platform == "win32":
                        subprocess.Popen(["explorer", "/select,", str(p)])
                    return self._json({"ok": True})
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)})

            if u.path == "/api/lab/dlcopy":
                _set_clipboard(a.get("path", ""))
                return self._json({"ok": True})

            if u.path == "/api/settings":
                if a:
                    s = X.save_settings(**a)
                    if s.get("cache_samples"):
                        threading.Thread(target=_warm_thumbs, daemon=True).start()
                    else:
                        threading.Thread(target=_clear_thumbs, daemon=True).start()
                    return self._json({"ok": True, "settings": s})
                return self._json({"ok": True, "settings": X.settings(),
                                   "last_sync_text": X.last_sync_text(),
                                   "count": catalog.count(),
                                   "enriched": catalog.enriched_count(),
                                   "pending_enrich": catalog.pending_enrich_count(),
                                   "disk_bytes": _thumbs_bytes()})

            if u.path == "/api/lab/suggest":
                return self._json({"ok": True, "rows": X.suggest(a.get("kw", ""))})

            if u.path == "/api/lab/search":
                return self._json({"ok": True, **X.search(a.get("kw", ""))})

            if u.path == "/api/lab/hotwords":
                return self._json({"ok": True, "rows": X.hotwords()})

            if u.path == "/api/lab/facets":
                f = _mk_filter(a)
                genres = [{"name": "movie", "label": "视频"},
                          {"name": "still", "label": "照片"}]
                gcounts = catalog.facet_counts(f, "genre")
                for g in genres:
                    g["n"] = gcounts.get(g["name"], 0)
                styles = [{"name": k, "n": v} for k, v in
                          sorted(catalog.facet_counts(f, "style").items(), key=lambda x: -x[1])]
                countries = [{"name": k, "n": v} for k, v in
                             sorted(catalog.facet_counts(f, "country").items(), key=lambda x: -x[1])]
                return self._json({"ok": True, "genres": genres, "styles": styles,
                                   "countries": countries, "total": catalog.count(),
                                   "enriched": catalog.enriched_count()})

            if u.path == "/api/lab/query":
                f = _mk_filter(a)
                f.limit = int(a.get("limit", 400))
                rows = catalog.query(f)
                src = a.get("src", "")
                # 「来源」筛选：lab = 只 LUMIX Lab；sy / sy:栏目 = 松影；空 = 两者都出
                if src != "lab":
                    try:
                        sy = X.sy_items()
                    except Exception:
                        sy = []
                    if src.startswith("sy:"):
                        cat = src[3:]
                        rows = [r for r in sy if r.get("cat") == cat]
                    elif src in ("sy",):
                        rows = sy
                    else:                       # "" / all → lab 结果 + 全部松影
                        rows = rows + sy
                    name_sort = a.get("sort") == "name"
                    rows.sort(key=(lambda r: (r.get("title") or "").lower())
                              if name_sort else (lambda r: r.get("downloads") or 0),
                              reverse=not name_sort)
                return self._json({"ok": True, "total": len(rows), "rows": rows})

            if u.path == "/api/lab/ranking":
                f = _mk_filter(a)
                rows = catalog.ranking_by(int(a.get("limit", 200)), f)
                return self._json({"ok": True, "rows": rows})

            if u.path == "/api/lab/creators":
                f = _mk_filter(a)
                crs = catalog.top_creators(int(a.get("limit", 50)), 1, f)
                return self._json({"ok": True, "rows": [
                    {"code": c.code, "name": c.name, "count": c.count,
                     "downloads": c.downloads} for c in crs]})

            if u.path == "/api/lab/style_stats":
                return self._json({"ok": True, "rows": catalog.style_stats(),
                                   "enriched": catalog.enriched_count()})

            if u.path == "/api/lab/countries_stats":
                return self._json({"ok": True, "rows": catalog.country_counts()})

            if u.path == "/api/lab/syncstate":
                return self._json({"ok": True, **lab.sync_state()})

            if u.path == "/api/lab/enrichstate":
                return self._json({"ok": True, **lab.enrich_state()})

            if u.path == "/api/lab/sync":
                if lab.sync_state()["running"]:
                    return self._json({"ok": True, "msg": "已在同步中", **lab.sync_state()})
                threading.Thread(target=_lab_sync_worker, daemon=True).start()
                return self._json({"ok": True, "msg": "已开始同步"})

            if u.path == "/api/lab/enrich":
                if lab.enrich_state()["running"]:
                    return self._json({"ok": True, "msg": "已在补格调中", **lab.enrich_state()})
                max_ = a.get("max")
                threading.Thread(target=_lab_enrich_worker,
                                 args=(int(max_) if max_ else None,), daemon=True).start()
                return self._json({"ok": True, "msg": "已开始补格调"})

            if u.path == "/api/lab/genres":
                return self._json({"ok": True, "genres": lab.genres()})

            if u.path == "/api/lab/top":
                rows = lab.top(limit=int(a.get("limit", 24)), genre=a.get("genre", ""),
                               region=a.get("region", ""), date_range=a.get("range", ""))
                return self._json({"ok": True, "rows": rows})

            if u.path == "/api/lab/list":
                rows = lab.filter_luts(limit=int(a.get("limit", 30)),
                                       offset=int(a.get("offset", 0)),
                                       genre=a.get("genre", ""), country=a.get("country", ""))
                return self._json({"ok": True, "rows": rows})

            if u.path == "/api/lab/detail":
                return self._json({"ok": True, "row": lab.detail(a["code"])})

            if u.path == "/api/lab/download":
                info = import_from_lab(a["code"], a.get("creator_name", ""),
                                       a.get("creator_code", ""))
                return self._json({"ok": True, "info": info, "state": state_payload()})

            if u.path == "/api/run":
                tid = run_action(a.get("action", ""), a.get("target", "") or "")
                return self._json({"ok": True, "id": tid})

            return self._json({"ok": False, "err": "未知接口"}, 404)
        except Exception as exc:
            return self._json({"ok": False, "err": f"{type(exc).__name__}: {exc}"}, 500)


def main() -> int:
    port = 0
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    if "--exit-on-idle" in sys.argv:
        _idle_exit[0] = True
        threading.Thread(target=_watchdog, daemon=True).start()
    # 「自动更新本地库」设置：按频率在启动时同步一次（后台线程，不挡界面）
    threading.Thread(target=_auto_sync_start, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"LISTEN {srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

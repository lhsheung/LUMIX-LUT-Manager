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
import tempfile
import threading
import time
import urllib.error
import uuid
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote

import catalog
import cardio
import lab
import lab_extra as X
import native_pick
import compat

def _resolve_base() -> Path:
    """工作区根。

    打包后 __file__ 在 PyInstaller 的临时解包目录里，不能拿它当根，
    否则 luminol-build（转换脚本所在）永远找不到 —— 转换会直接失败。
    所以 frozen 时用 exe 所在目录。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE = _resolve_base()
REPO = BASE / "luminol-build" / "Luminol"
if not REPO.is_dir():                     # 兜底：用打包进 exe 的那份脚本
    _meipass = Path(getattr(sys, "_MEIPASS", ""))
    if _meipass and (_meipass / "luminol-build" / "Luminol").is_dir():
        REPO = _meipass / "luminol-build" / "Luminol"
    else:
        REPO = compat.find_luminol_repo(REPO)
VENV_PY = BASE / "luminol-build" / "pyenv" / "Scripts" / "python.exe"
WEB = compat.find_web_dir(Path(__file__).resolve().parent / "web")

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

APP_VER = "1.5.4"
# 界面语言白名单：前端字典 src/web/i18n.js 里必须有同名字典
UI_LANGS = ("zh-CN", "zh-TW", "yue", "en", "ja")
# 题材中文标签：只是显示用的映射，题材本身取自本地库实际数据（见 /api/lab/facets）
GENRE_LABEL = {"movie": "视频", "still": "照片"}
GH_OWNER = "lhsheung"
GH_REPO = "LUMIX-LUT-Manager"
GH_URL = f"https://github.com/{GH_OWNER}/{GH_REPO}"
GH_API = f"https://api.github.com/repos/{GH_OWNER}/{GH_REPO}"
LUMINOL_URL = "https://github.com/LumiMod/Luminol"

# 下载写盘（取槽位 / 写 _MAP.TXT / 烘焙）一次只允许一条，避免两条同时下载撞槽位
_DL_LOCK = threading.Lock()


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
    """转换脚本的解释器。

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


# ── LUT 文件类型：S5L 是相机槽位文件（二进制头/槽位编号）；cube/vlt 是源 LUT（文本）
LUT_EXTS = (".s5l", ".cube", ".vlt")


def lut_kind(name: str) -> str:
    """按扩展名判定 LUT 类型：s5l / cube / vlt / ""（非 LUT）。"""
    return Path(name).suffix.lower().lstrip(".") if Path(name).suffix.lower() in LUT_EXTS else ""


def is_s5l(name: str) -> bool:
    return lut_kind(name) == "s5l"


def cube_write_title(p: Path, title: str) -> bool:
    """改 cube/vlt 头部的 `TITLE "..."` 行；没有就插到最前面。
    源文件是纯文本，不能套用 S5L 的 0x10 二进制头写法。"""
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    line = f'TITLE "{title.replace(chr(34), "")}"'
    if re.search(r'^\s*TITLE\s+"[^"]*"', raw, re.I | re.M):
        out = re.sub(r'^\s*TITLE\s+"[^"]*"', line, raw, count=1, flags=re.I | re.M)
    else:
        out = line + "\n" + raw
    try:
        p.write_text(out, encoding="utf-8")
        return True
    except OSError:
        return False


def _fit_title(s: str) -> str:
    """把机内显示名裁到 S5L 头标题位以内（UTF-8 安全，不劈断多字节字符）。"""
    return s.encode("utf-8")[:S5L_TITLE_LEN - 1].decode("utf-8", "ignore")


def _norm_name(s: str) -> str:
    """查重比较用：去掉所有空白、转小写。"""
    return "".join(str(s or "").lower().split())


def _with_style_prefix(style: str, base: str) -> str:
    """拼「格调-名字」。base 已经以该格调开头时不再重复加，
    避免出现 VLOG-VLOG-XXX 这种双前缀。"""
    b = (base or "").strip()
    st = (style or "").strip().upper()
    if not st:
        return b
    if b.upper().startswith(st + "-"):
        return b
    return f"{st}-{b}"


# 编码器写进 cube 头的通用占位标题：所有这类导出都叫同一个名字，不能拿来当机内名
_PLACEHOLDER_TITLE = re.compile(
    r"generated\s+by|created\s+by|da\s*vinci|resolve|untitled|no\s*title|^\s*lut\s*$", re.I)


def _clean_cube_title(t: str) -> str:
    s = (t or "").strip()
    if not s or _PLACEHOLDER_TITLE.search(s):
        return ""
    return s


def _unique_title(d: Path, title: str, exclude: str = "") -> str:
    """同一 LUT 目录内机内名唯一；撞名时追加 -2/-3…（仍限制在标题位字节内）。

    exclude：改名时排除自身文件名，否则会算成「名字被自己占用」而反复跳号。
    """
    used = set()
    for p in d.glob("*.S5L"):
        if exclude and p.name == exclude:
            continue
        try:
            used.add((s5l_read(p)["title"] or "").strip())
        except Exception:
            pass
    if title not in used:
        return title
    n = 2
    while True:
        suffix = f"-{n}"
        room = S5L_TITLE_LEN - 1 - len(suffix.encode("utf-8"))
        cand = title.encode("utf-8")[:room].decode("utf-8", "ignore") + suffix
        if cand not in used:
            return cand
        n += 1


def _dedupe_title(used: set[str], title: str) -> str:
    """在「已用机内名」集合里给 title 找唯一名（撞名追加 -2/-3…，仍限制标题位字节内）。

    与 _unique_title 的区别：不扫磁盘，直接用调用方维护的动态集合，改名后立即占位，
    这样同一批 S5L 与 cube/vlt 一起改名时不会互相撞车。
    """
    if title not in used:
        return title
    n = 2
    while True:
        suffix = f"-{n}"
        room = S5L_TITLE_LEN - 1 - len(suffix.encode("utf-8"))
        cand = title.encode("utf-8")[:room].decode("utf-8", "ignore") + suffix
        if cand not in used:
            return cand
        n += 1


# ────────────────────────────── 本机 LUT ↔ 社区条目对齐
def _folder_machine_name(m: dict, key: str, style: str, base: str) -> str:
    """本地源文件（cube/vlt）下载：机内显示名也按「格调-名字」记进映射表。

    与 S5L 下载一致；同一目录内重名自动追加 -2/-3。key 是即将写入的映射键，
    先排除它自己的旧记录，重复下载同一条时不会被自己挤成 -2。
    """
    want = _fit_title(_with_style_prefix(style, base))
    used = set()
    for k, rec in (m or {}).items():
        if k == key:
            continue
        t = (rec.get("machine_name") or "").strip()
        if t:
            used.add(t)
    return _dedupe_title(used, want)


# 本机机内名只有两种形态：社区标题，或 `格调-标题`；且都被 _fit_title 截到 23 字节。
# 所以索引键一律用「截断后的大写名」，否则被截断的老条目永远匹配不上。
_idx_cache = {"ts": 0.0, "by_title": {}, "by_code": {}}
_IDX_TTL = 300.0


def _community_index() -> dict:
    now = time.time()
    if _idx_cache["by_title"] and now - _idx_cache["ts"] < _IDX_TTL:
        return _idx_cache
    by_title: dict[str, dict] = {}
    by_code: dict[str, dict] = {}
    for it in catalog.all_lite():
        by_code[it["code"]] = it
        t = (it["title"] or "").strip()
        if not t:
            continue
        st = (it["style"] or "").strip()
        for key in {t, f"{st}-{t}" if st else t}:
            by_title.setdefault(_fit_title(key).upper(), it)
    _idx_cache.update({"ts": now, "by_title": by_title, "by_code": by_code})
    return _idx_cache


def _match_community(title: str, style: str, code: str, idx: dict) -> dict | None:
    """按 社区编号 → 完整机内名 → 去掉格调前缀 的顺序匹配社区条目。"""
    if code:
        hit = idx["by_code"].get(code)
        if hit:
            return hit
    t = (title or "").strip().upper()
    if not t:
        return None
    hit = idx["by_title"].get(t)
    if hit:
        return hit
    st = (style or "").strip().upper()
    if st and t.startswith(st + "-"):
        hit = idx["by_title"].get(t[len(st) + 1:])
        if hit:
            return hit
    return None


_ICON_TS = 0.0


def _fill_creator_icons() -> None:
    """作者头像懒回填：库里缺头像时向官方拉一次全量作者表。失败静默，不影响作者榜。"""
    global _ICON_TS
    now = time.time()
    if now - _ICON_TS < 600:            # 10 分钟内最多试一次，避免每次开作者榜都打网络
        return
    _ICON_TS = now
    try:
        if catalog.missing_icon_count() <= 0:
            return
        crs = lab.all_creators()
        if crs:
            catalog.set_creator_icons(crs)
    except Exception:
        pass


def lut_sync_meta() -> dict:
    """批量把社区能对上的信息（编号 / 格调 / 预览图）写回 _MAP.TXT。

    S5L 与 cube/vlt 都参与：源文件同样能按社区标题 / 格调对齐。
    """
    d = lut_dir()
    if not d.is_dir():
        return {"ok": False, "err": f"LUT 目录不存在：{d}"}
    idx = _community_index()
    m = map_read(d)
    files = [p for p in d.rglob("*")
             if p.is_file() and lut_kind(p.name)
             and not p.name.startswith("__")
             and "__" not in p.relative_to(d).parts]
    files.sort(key=lambda p: str(p.relative_to(d)).lower())
    matched = updated = 0
    for p in files:
        rel = p.relative_to(d).as_posix()
        kind = lut_kind(p.name)
        rec = m.setdefault(rel, {"orig": "", "fmt": kind.upper(), "grid": "", "src": "",
                                 "ts": "", "style": "", "preview": "",
                                 "preview_before": "", "code": ""})
        if kind == "s5l":
            try:
                title = (s5l_read(p)["title"] or "").strip()
            except Exception:
                title = ""
        else:
            try:
                meta = cube_meta(p.read_bytes())
            except Exception:
                meta = {}
            title = (rec.get("machine_name") or meta.get("title") or p.stem).strip()
        cine = _match_community(title, rec.get("style", ""), rec.get("code", ""), idx)
        if not cine:
            continue
        matched += 1
        changed = False
        for k in ("code", "style", "preview", "preview_before"):
            v = cine.get({"code": "code", "style": "style",
                          "preview": "thumb", "preview_before": "thumb_before"}[k], "")
            if v and rec.get(k) != v:
                rec[k] = v
                changed = True
        if changed:
            updated += 1
    if updated:
        map_write(d, m)
    return {"ok": True, "total": len(files), "matched": matched,
            "updated": updated, "unmatched": len(files) - matched}


# 松下 LUMIX 机内 Photo Style 缩写 → 显示名（社区接口只给缩写）
STYLE_NAMES = {
    "STD": "标准 Standard",
    "VIVD": "鲜艳 Vivid",
    "NAT": "自然 Natural",
    "FLAT": "平直 Flat",
    "LAND": "风景 Landscape",
    "PORT": "人像 Portrait",
    "MONO": "单色 Monochrome",
    "LMONO": "L.单色 L.Monochrome",
    "LMONOD": "L.单色 D",
    "LMONOS": "L.单色 S",
    "LEICAMONO": "徕卡单色 Leica Monochrome",
    "CNED2": "电影 D2 Cinelike D2",
    "CNEV2": "电影 V2 Cinelike V2",
    "CINEV": "电影 V Cinelike V",
    "709L": "Like 709",
    "VLOG": "V-Log",
    "LCLASN": "L.经典 负片",
    "REALTIMELUT": "实时 LUT",
    "MYSTYLE": "我的照片格调",
}


def style_options() -> list[dict]:
    """格调候选：社区库里真实出现过的值（附中文名与数量），再补内置清单。"""
    seen: dict[str, int] = {}
    try:
        for code, n in catalog.style_counts():
            seen[(code or "").strip().upper()] = n
    except Exception:
        pass
    out = [{"code": c, "name": STYLE_NAMES.get(c, ""), "n": seen.get(c, 0)} for c in seen]
    out.sort(key=lambda x: (-x["n"], x["code"]))
    for c, nm in STYLE_NAMES.items():
        if c not in seen:
            out.append({"code": c, "name": nm, "n": 0})
    return out


def apply_style(files: list[str], style: str, rename: bool = True) -> dict:
    """设置格调；rename=True 时顺手把机内显示名改成「格调-名字」。"""
    d = lut_dir()
    if not d.is_dir():
        return {"ok": False, "err": f"LUT 目录不存在：{d}"}
    st = (style or "").strip().upper()
    m = map_read(d)
    changed = renamed = 0
    for f in files:
        if not (d / f).is_file():
            continue
        rec = m.get(f, {"orig": "", "fmt": "", "grid": "", "src": "", "ts": ""})
        old = (rec.get("style") or "").strip().upper()
        if old != st:
            rec["style"] = st
            m[f] = rec
            changed += 1
        if not rename:
            continue
        p = d / f
        if is_s5l(f):
            try:
                cur = (s5l_read(p)["title"] or "").strip()
            except Exception:
                continue
        else:
            # cube/vlt：显示名优先取映射表里记过的，其次文件 TITLE 头，再退文件名
            try:
                cur = (rec.get("machine_name") or cube_meta(p.read_bytes()).get("title")
                       or p.stem).strip()
            except Exception:
                cur = (rec.get("machine_name") or p.stem).strip()
        # 清空格调时，机内名恢复成原始文件名；有格调则去掉旧前缀保留名字
        if not st:
            base = _clean_cube_title(Path(rec.get("orig") or "").stem) or \
                _clean_cube_title(_strip_style_prefix(cur)) or cur
        else:
            base = _clean_cube_title(_strip_style_prefix(cur)) or cur
        if not base:
            continue
        want = _fit_title(_with_style_prefix(st, base))
        if is_s5l(f):
            new = _unique_title(d, want, exclude=f)
            if new and new != cur:
                try:
                    s5l_write_title(p, new)
                    renamed += 1
                except Exception:
                    pass
        else:
            # 源文件不改文件名（无槽位概念）；只把「格调-名字」写进 TITLE 行 + 映射表
            if want and want != cur:
                if cube_write_title(p, want):
                    rec["machine_name"] = want
                    m[f] = rec
                    renamed += 1
    if changed or renamed:
        map_write(d, m)
    return {"ok": True, "changed": changed, "renamed": renamed}


def _strip_style_prefix(name: str) -> str:
    """去掉机内名前所有格调前缀：`VLOG-VLOG-Summer` → `Summer`。

    只剥一层的话，旧的双前缀会越改越长。
    """
    s = (name or "").strip()
    while "-" in s:
        head, tail = s.split("-", 1)
        if tail and 1 <= len(head) <= 8 and head.upper() == head \
                and head.replace("_", "").isalnum():
            s = tail.strip()
        else:
            break
    return s


def lut_rename_auto() -> dict:
    """把机内显示名统一成 `格调-名字`（「一键改名 / 基准格调命名」）。

    格调优先用本机记录（用户在属性面板自己设的），其次社区条目 —— 这样社区里
    没有的 LUT 也能靠用户自定义的格调生成规范机内名。
    - S5L：改二进制头标题（0x10 起 24 字节，CRC 覆盖区从 0x40 开始，不受影响）。
    - cube/vlt：只改 TITLE 行与映射表 machine_name，文件名与槽位排序都不动
      （源文件没有相机槽位概念，绝不参与 NNN.S5L 重编号）。
    """
    d = lut_dir()
    if not d.is_dir():
        return {"ok": False, "err": f"LUT 目录不存在：{d}"}
    idx = _community_index()
    m = map_read(d)
    # 递归扫描：S5L 与 cube/vlt 源文件都参与基准格调命名（含用户分类的子目录）
    files = [p for p in d.rglob("*")
             if p.is_file() and lut_kind(p.name)
             and not p.name.startswith("__")
             and "__" not in p.relative_to(d).parts]
    files.sort(key=lambda p: (0 if _is_root_s5l(d, p) else 1,
                              str(p.relative_to(d)).lower()))
    matched = 0
    plan: list[tuple[Path, str, dict, str, str, dict, str]] = []
    for p in files:
        rel = p.relative_to(d).as_posix()
        rec = m.get(rel, {})
        kind = lut_kind(p.name)
        if kind == "s5l":
            try:
                cur = (s5l_read(p)["title"] or "").strip()
            except Exception:
                continue
        else:
            try:
                meta = cube_meta(p.read_bytes())
            except Exception:
                meta = {}
            cur = (rec.get("machine_name") or meta.get("title") or p.stem).strip()
        cine = _match_community(cur, rec.get("style", ""), rec.get("code", ""), idx)
        if cine:
            matched += 1
        # 格调：本机设定优先（用户可以在属性面板给社区没有的 LUT 指定格调）
        st = (rec.get("style") or (cine or {}).get("style") or "").strip()
        # 基础名：社区标题 → 当前名（去掉旧格调前缀，保留用户手改的）→ 原始文件名
        base = ((cine or {}).get("title") or "").strip()
        if not base:
            base = _clean_cube_title(_strip_style_prefix(cur)) or ""
        if not base:
            base = _clean_cube_title(Path(rec.get("orig") or "").stem) or ""
        if not base:
            continue
        want = _fit_title(_with_style_prefix(st, base))
        if want and want != cur:
            plan.append((p, rel, rec, cur, want, cine or {}, kind))

    # 目录内当前已用显示名（S5L 头标题 + cube/vlt 机器名），改名时动态去重
    used: set[str] = set()
    for p in files:
        rel = p.relative_to(d).as_posix()
        if is_s5l(p.name):
            try:
                t = (s5l_read(p)["title"] or "").strip()
            except Exception:
                t = ""
        else:
            t = (m.get(rel, {}).get("machine_name") or "").strip()
        if t:
            used.add(t)
    for _p, _rel, _rec, cur, _w, _c, _k in plan:
        used.discard(cur)                 # 待改的旧名先释放，避免自己挡自己

    changed = []
    for p, rel, rec, cur, want, cine, kind in plan:
        new = _dedupe_title(used, want)
        used.add(new)                     # 改名后立即占位，后改的自动避让
        if new == cur:                    # 避让后正好等于原名，无需再写
            continue
        if kind == "s5l":
            try:
                s5l_write_title(p, new)
            except Exception:
                used.discard(new)
                used.add(cur)
                continue
        else:
            if not cube_write_title(p, new):
                used.discard(new)
                used.add(cur)
                continue
            rec["machine_name"] = new     # 源文件不改文件名，显示名记进映射表
        # 改名同时把格调/编号落到映射表（社区有就用社区的，没有保留本机设定）
        for k, src in (("style", "style"), ("code", "code")):
            if (rec.get(k) or "").strip():
                continue
            v = (cine.get(src) or "").strip()
            if v:
                rec[k] = v
        m[rel] = rec
        changed.append({"file": rel, "from": cur, "to": new})
    if changed:
        map_write(d, m)
    return {"ok": True, "total": len(files), "matched": matched,
            "renamed": len(changed), "items": changed[:30]}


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
            "preview_before": (c[8].strip() if len(c) > 8 else ""),
            "code": (c[9].strip() if len(c) > 9 else ""),
            "machine_name": (c[10].strip() if len(c) > 10 else ""),
        }
    return out


def map_write(d: Path, m: dict) -> None:
    rows = []
    for k in sorted(m):
        r = m[k]
        rows.append("\t".join([k, r.get("orig", ""), r.get("fmt", ""), r.get("grid", ""),
                               r.get("src", ""), r.get("ts", ""),
                               r.get("style", ""), r.get("preview", ""),
                               r.get("preview_before", ""), r.get("code", ""),
                               r.get("machine_name", "")]).rstrip("\t"))
    (d / MAP_NAME).write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")


def repair_mv(d: Path) -> int:
    """修复上一次重排中断留下的 __mvNNN[_token].S5L，改回 NNN.S5L。

    重排要用临时名中转；中途崩了/被占用就会留下这些文件，原编号消失，
    _MAP.TXT 里的格调、预览图也对不上（表现为「重排后格调丢了，名字还在」）。
    这里能原样救回来：__mv003.S5L → 003.S5L。目标已存在的不动。
    """
    mv = sorted(d.glob("__mv*.S5L"))
    if not mv:
        return 0
    n = 0
    # 第一轮：原编号还空着就改回去，格调 / 预览图记录跟着回来
    for p in mv:
        stem = p.stem[4:].split("_")[0]        # __mv003 / __mv003_ab12cd → 003
        if not stem.isdigit():
            continue
        dst = d / f"{int(stem):03d}.S5L"
        if dst.exists():
            continue
        try:
            p.rename(dst)
            n += 1
        except OSError:
            pass
    # 第二轮：原编号已被占用的，追加到末尾，别让文件悬空在清单外
    rest = sorted(d.glob("__mv*.S5L"))
    if rest:
        used = {int(p.stem) for p in d.glob("*.S5L") if p.stem.isdigit()}
        nxt = (max(used) if used else 0) + 1
        for p in rest:
            try:
                p.rename(d / f"{nxt:03d}.S5L")
                n += 1
                nxt += 1
            except OSError:
                pass
    return n


def list_rebuild(d: Path) -> int:
    files = [p for p in sorted(d.glob("*.S5L"), key=lambda p: p.name) if p.stem.isdigit()]
    (d / LIST_NAME).write_text("\n".join(p.name for p in files) + ("\n" if files else ""),
                               encoding="utf-8", newline="")
    return len(files)


def apply_order(d: Path, order: list[str]) -> None:
    """按给定顺序把文件重命名为 001.S5L…，同步 _MAP.TXT 与 S5L.TXT。

    先用 __mvNNN_<token> 中转，避免改名时互相覆盖，也不会撞上上次中断的残留；
    异常时把已改名的还原回去。reorder / delete / 下载后排列共用。
    """
    repair_mv(d)                              # 先救回上次中断留下的临时文件
    # 排序 / 重编号只作用于相机槽位文件 S5L；cube/vlt 源文件绝不能被改名成 NNN.S5L
    order = [n for n in order if is_s5l(n) and (d / n).is_file()]
    if not order:
        list_rebuild(d)
        return
    token = uuid.uuid4().hex[:6]
    m = map_read(d)
    tmp: list[Path] = []
    try:
        for i, n in enumerate(order, 1):
            t = d / f"__mv{i:03d}_{token}.S5L"
            (d / n).rename(t)
            tmp.append(t)
    except OSError:
        for t, n in zip(tmp, order):          # 回滚，别把卡留在半改名状态
            try:
                t.rename(d / n)
            except OSError:
                pass
        raise
    nm: dict[str, dict] = {}
    for i, (t, old) in enumerate(zip(tmp, order), 1):
        new = f"{i:03d}.S5L"
        t.rename(d / new)
        if old in m:
            nm[new] = m[old]
    map_write(d, nm)
    list_rebuild(d)


def sort_lut_by_style(d: Path) -> None:
    """按 settings.style_order 把机内 LUT 分组重排（「下载后排列」开关用）。

    同组内保持原槽位顺序；未标注排最后，不在排列表里的格调排在中间。
    """
    order = [str(x).upper() for x in (X.settings().get("style_order") or [])]
    rank = {c: i for i, c in enumerate(order)}
    # 只重排相机槽位文件（S5L）；cube/vlt 源文件不参与槽位编号
    rows = [r for r in lut_rows() if is_s5l(r["file"])]
    if len(rows) < 2:
        return

    def key(r: dict):
        st = (r.get("style") or "").upper()
        if not st:
            return (2, 0, r.get("slot") or "")
        return (0, rank.get(st, len(order)), r.get("slot") or "")

    rows.sort(key=key)
    apply_order(d, [r["file"] for r in rows])


# ────────────────────────────── 磁盘
def list_drives() -> list[dict]:
    if sys.platform == "darwin":
        return compat.mac_list_volumes()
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


def _ver_tuple(v: str) -> tuple:
    parts = re.findall(r"\d+", str(v or ""))
    return tuple(int(x) for x in parts[:4]) or (0,)


def check_update() -> dict:
    """查 GitHub 最新 release 与当前版本比对。离线 / 被墙时返回 ok=False 和原因，不抛。"""
    req = urllib.request.Request(f"{GH_API}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "LUMIX-LUT-Manager"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            rel = json.loads(r.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "current": APP_VER, "url": GH_URL,
                "err": f"检查更新失败：{type(exc).__name__}: {exc}"}
    tag = str(rel.get("tag_name") or "").lstrip("vV")
    X.save_settings(checked_at=time.time())
    assets = [{"name": a.get("name", ""), "size": a.get("size", 0),
               "url": a.get("browser_download_url", "")} for a in (rel.get("assets") or [])]
    return {
        "ok": True, "current": APP_VER, "latest": tag,
        "has_update": _ver_tuple(tag) > _ver_tuple(APP_VER),
        "name": rel.get("name") or "", "notes": (rel.get("body") or "")[:4000],
        "published": rel.get("published_at") or "",
        "url": rel.get("html_url") or GH_URL, "assets": assets,
    }


# ────────────────────────────── 应用内更新
_UPD = {"running": False, "received": 0, "total": 0,
        "done": False, "path": "", "err": "", "version": ""}
UPD_SUFFIX = "-setup.exe"


def update_setup_url() -> tuple[str, str]:
    """从最新 release 里取安装包下载地址（优先当前版本号的附件）。"""
    rel = {}
    try:
        req = urllib.request.Request(f"{GH_API}/releases/latest",
                                     headers={"Accept": "application/vnd.github+json",
                                              "User-Agent": "LUMIX-LUT-Manager"})
        with urllib.request.urlopen(req, timeout=15) as r:
            rel = json.loads(r.read().decode("utf-8"))
    except Exception as exc:
        return "", f"取版本信息失败：{type(exc).__name__}: {exc}"
    assets = rel.get("assets") or []
    if sys.platform == "darwin":
        import platform as _pf
        mach = _pf.machine().lower()
        plat_tag = "macos-arm64" if mach in ("arm64", "aarch64") else "macos-x86_64"
        exact = f"LUMIX-LUT-Manager-v{APP_VER}-{plat_tag}.dmg"
        suffix = f"-{plat_tag}.dmg"
    else:
        exact = f"LUMIX-LUT-Manager-v{APP_VER}-setup.exe"
        suffix = UPD_SUFFIX
    pick = next((a for a in assets if a.get("name") == exact), None) or \
        next((a for a in assets if str(a.get("name", "")).lower().endswith(suffix.lower())), None)
    if not pick:
        return "", "这个版本没有提供安装包"
    return pick.get("browser_download_url", ""), ""


def _update_download_worker(url: str, dst: Path) -> None:
    global _UPD
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LUMIX-LUT-Manager"})
        with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            _UPD["total"] = total
            got = 0
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                _UPD["received"] = got
        _UPD.update({"running": False, "done": True, "path": str(dst), "err": ""})
    except Exception as exc:
        _UPD.update({"running": False, "done": False,
                     "err": f"下载失败：{type(exc).__name__}: {exc}"})


def update_download() -> dict:
    """开始后台下载安装包（重复调用返回当前进度）。"""
    if _UPD["running"]:
        return {"ok": True, "started": False}
    url, err = update_setup_url()
    if err:
        return {"ok": False, "err": err}
    dst = Path(tempfile.gettempdir()) / ("LUMIX-LUT-Manager-update.dmg" if sys.platform == "darwin" else "LUMIX-LUT-Manager-update.exe")
    try:
        if dst.is_file():
            dst.unlink()
    except OSError:
        pass
    _UPD.update({"running": True, "received": 0, "total": 0,
                 "done": False, "path": "", "err": ""})
    threading.Thread(target=_update_download_worker, args=(url, dst), daemon=True).start()
    return {"ok": True, "started": True}


def update_progress() -> dict:
    d = dict(_UPD)
    d["ok"] = True
    if d["total"]:
        d["percent"] = int(d["received"] * 100 / d["total"])
    else:
        d["percent"] = 0
    return d


def update_apply() -> dict:
    """当前程序退出后，由中转脚本运行安装器完成覆盖更新并重启。"""
    exe = _UPD.get("path") or ""
    if not exe or not Path(exe).is_file():
        return {"ok": False, "err": "安装包还没下载完成"}
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(exe)])
        return {"ok": True, "restart": False}
    bat = Path(tempfile.gettempdir()) / "lumix_apply_update.cmd"
    bat.write_text(
        "@echo off\r\n"
        "timeout /t 4 /nobreak >nul\r\n"
        f'start "" "{exe}"\r\n'
        'del "%~f0" >nul 2>nul\r\n',
        encoding="mbcs", errors="replace")
    subprocess.Popen(["cmd", "/c", str(bat)],
                     creationflags=0x08000000,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # 给前端 0.4 秒把提示画完，然后直接退出进程（安装器随后覆盖并启动新版）
    threading.Timer(0.4, lambda: os._exit(0)).start()
    return {"ok": True, "restart": True}


def _paths_payload() -> dict:
    """设置页要展示的「实际生效路径」—— 设置值可能被回退，所以两边都给出。"""
    s = X.settings()
    want_cache = str(s.get("cache_dir") or "")
    return {
        "download": str(X.lut_out()),
        "download_setting": str(s.get("download_dir") or ""),
        "cache": str(catalog.CACHE_DIR),
        "cache_setting": want_cache,
        "cache_restart": bool(want_cache) and want_cache != str(catalog.CACHE_DIR),
        "lut_dir": str(lut_dir()),
        "target": _state.get("target") or "",
        "settings_file": str(X.SETTINGS),
    }


def _drive_rows() -> list[dict]:
    """可移动盘优先、带 LUT 目录的优先 —— 多读卡器插着时靠这个排序区分。

    ready=False 表示读卡器在但没插卡（空读卡器的盘符 is_dir() 会失败），
    这种盘不能选成目标卡，界面上要明确标出来。
    """
    rows = []
    for x in list_drives():
        root = Path(x["root"])
        try:
            ready = root.is_dir()
        except OSError:
            ready = False
        has_lut = False
        if ready:
            try:
                has_lut = (root / "LUT").is_dir()
            except OSError:
                has_lut = False
        rows.append({**x, "has_lut": has_lut, "removable": x["type"] == 2, "ready": ready})
    rows.sort(key=lambda r: (not r["ready"], not r["has_lut"], not r["removable"], r["root"]))
    return rows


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
    if sys.platform == "darwin":
        return compat.mac_pick_files(initial)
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
    """选目录：交给 native_pick.pick_folder（IFileDialog，资源管理器式窗口）。

    HEAD 里那版是 SHBrowseForFolderW 树形框，用户已明确说不好用，不能回退到它。
    具体坑位与取值规则都写在 native_pick.py 顶部注释里，那边是唯一实现。
    """
    if sys.platform == "darwin":
        return compat.mac_pick_dir(initial)
    try:
        return native_pick.pick_folder(initial, "选择 LUT 文件夹", "选择此文件夹")
    except Exception:
        return ""

def pick_dir(initial: str = "") -> str:
    """选目录。打包后没有独立解释器，必须走 Windows 原生对话框，否则会拿 exe 当解释器跑。"""
    if sys.platform == "darwin":
        return compat.mac_pick_dir(initial)
    if getattr(sys, "frozen", False):
        return native_pick_dir(initial)
    got = _pick("dir", initial)
    return got[0] if got else ""


def pick_files(initial: str = "") -> list[str]:
    if sys.platform == "darwin":
        return compat.mac_pick_files(initial)
    if getattr(sys, "frozen", False):
        return native_open_files(initial)
    return _pick("files", initial)


# ────────────────────────────── LUT 状态
# target / LUT 目录都从设置里恢复：重启后不必每次重选 SD 卡 / 重挑文件夹
_state = {
    "dir": str(X.settings().get("lut_dir") or ""),
    "drive": "",
    "target": str(X.settings().get("target_dir") or ""),
}
# 上次记住的目录这次不存在了（换了卡/盘符、文件夹被移走）：清掉，让它走自动探测
if _state["dir"] and not Path(_state["dir"]).is_dir():
    _state["dir"] = ""


def lut_dir() -> Path:
    if _state["dir"]:
        return Path(_state["dir"])
    # 插着带 LUT 目录的卡就优先用卡；没有卡时默认就是「下载目录」——
    # 用户下载的 cube/vlt 直接落在这里，LUT 管理器打开就能看到、能管理。
    drives = list_drives()
    for d in drives:
        p = Path(d["root"]) / "LUT"
        if p.is_dir():
            return p
    try:
        return X.lut_out()
    except Exception:
        return BASE / "LUT"


def lut_rows() -> list[dict]:
    d = lut_dir()
    if not d.is_dir():
        return []
    repair_mv(d)                 # 自愈：把上次重排中断的 __mvNNN.S5L 改回原编号
    m = map_read(d)
    rows = []
    # 本地管理不只认相机槽位 S5L：源 LUT（.cube/.vlt）也要能列举、查看、设格调。
    # 递归扫描子目录（用户可能把 LUT 分类放在下级文件夹）。
    # file 用「相对 d 的路径」，子目录重名也不冲突；S5L 在根目录才有机内槽位。
    files = [p for p in d.rglob("*")
             if p.is_file() and lut_kind(p.name)
             and not p.name.startswith("__")
             and "__" not in p.relative_to(d).parts]      # __mv/__lab_tmp 等中转目录/文件不算
    files.sort(key=lambda p: (0 if _is_root_s5l(d, p) else 1, str(p.relative_to(d)).lower()))
    for p in files:
        rel = p.relative_to(d).as_posix()
        rec = m.get(rel, {})
        kind = lut_kind(p.name)
        bad = False
        if kind == "s5l":
            try:
                info = s5l_read(p)
                title = info["title"]
                grid = info["grid"]
                crc = info["crc_ok"]
            except Exception:
                title, grid, crc = "", 0, False
                bad = True
            # 只有根目录的 S5L 是相机真实槽位；子目录里的 S5L 无法上机，不给槽位号
            slot = p.stem if p.parent == d else "—"
            fmt = rec.get("fmt") or "S5L"
        else:
            # cube/vlt 是文本源 LUT：标题取 cube 的 TITLE 头，缺失则用文件名；
            # 机内名（map 里的显示名）优先，让用户改名/设格调后能立即看到。
            try:
                meta = cube_meta(p.read_bytes())
            except Exception:
                meta = {"title": "", "grid": 0, "style": ""}
                bad = True
            title = rec.get("machine_name") or meta.get("title") or p.stem
            grid = meta.get("grid") or 0
            crc = True                       # 源文件无 S5L CRC 校验，不标红叉
            slot = "—"                       # 源文件没有相机槽位
            fmt = rec.get("fmt") or kind.upper()
        preview = rec.get("preview", "")
        preview_before = rec.get("preview_before", "")
        # 与社区索引对齐：缺编号/格调/预览图时回查一次（按编号 → 完整名 → 去格调前缀）。
        if not preview or not preview_before or not rec.get("style") or not rec.get("code"):
            cine = _match_community((title or "").strip(),
                                    rec.get("style", ""), rec.get("code", ""),
                                    _community_index())
            if cine:
                preview = preview or cine.get("thumb", "")
                preview_before = preview_before or cine.get("thumb_before", "")
        rows.append({
            "file": rel, "name": p.name,
            "sub": "" if p.parent == d else p.parent.relative_to(d).as_posix(),
            "slot": slot, "title": title, "kind": kind,
            "orig": rec.get("orig", ""), "fmt": fmt,
            "grid": grid, "size": p.stat().st_size, "crc": crc,
            "src": rec.get("src", ""), "ts": rec.get("ts", ""),
            "style": rec.get("style", ""), "preview": preview,
            "preview_before": preview_before,
            "bad": bad,
        })
    return rows


def _is_root_s5l(d: Path, p: Path) -> bool:
    """根目录下、文件名是纯数字的 S5L —— 才是相机真正会读的槽位。"""
    return p.parent == d and is_s5l(p.name) and p.stem.isdigit()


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
    drives = _drive_rows()
    target = _state["target"]
    if not target:
        # 自动挑卡：优先「插着且已经建好 LUT 目录」的盘，其次任意可用可移动盘。
        # 空读卡器的盘符读不到，绝不能自动选上。
        hit = (next((r for r in drives if r["ready"] and r["has_lut"]), None)
               or next((r for r in drives if r["ready"] and r["removable"]), None))
        target = hit["root"] if hit else ""
    return {
        "drives": drives,
        "target": target,
        "lut_dir": str(d),
        "lut_exists": d.is_dir(),
        "lut_dir_history": X.settings().get("lut_dir_history") or [],
        "rows": rows,
        "sources": [{"name": k, "n": v} for k, v in sorted(srcs.items(), key=lambda x: -x[1])],
        "styles": [{"name": k, "n": v} for k, v in sorted(stys.items(), key=lambda x: -x[1])],
        "host": os.environ.get("COMPUTERNAME", ""),
        "platform": sys.platform,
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
    if sys.platform != "win32":
        raise ValueError("安装与维护功能仅支持 Windows（依赖 WinUSB 驱动），当前平台请使用 LUT 下载与 LUT 管理")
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


def _app_window_alive() -> bool:
    """界面上还有没有那个主窗口（按标题找，和单实例判定同一口径）。"""
    if sys.platform != "win32":
        return True
    try:
        u32 = ctypes.windll.user32
        found = []

        def _cb(hwnd, _):
            if not u32.IsWindowVisible(hwnd):
                return True
            n = u32.GetWindowTextLengthW(hwnd)
            if not n:
                return True
            b = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, b, n + 1)
            if b.value.strip() == "LUMIX LUT Manager":
                found.append(hwnd)
            return True

        u32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                           ctypes.c_void_p)(_cb), 0)
        return bool(found)
    except Exception:
        return True          # 查不到就当还活着，宁可多留一会儿也不要误杀


def _watchdog() -> None:
    while True:
        time.sleep(2)
        now = time.time()
        if _bye_at[0] and _last_ping[0] <= _bye_at[0] and now - _bye_at[0] > 8:
            os._exit(0)
        if _last_ping[0] and not _bye_at[0] and now - _last_ping[0] > 300:
            # 最小化或被完全遮挡时 WebView2 会把页面定时器冻结，ping 断掉
            # 并不等于窗口关了 —— 窗口还在就继续活着，别把进程自己杀掉。
            if _app_window_alive():
                _last_ping[0] = now
                continue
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


def import_lut_keep(paths: list[str], d: Path | None = None) -> dict:
    """不转换：把 .cube / .vlt 原样复制进 LUT 目录，作为源文件管理。

    不改文件名（重名自动加 -2）、不占相机槽位、不参与槽位排序；
    同时把标题 / 格调 / 网格登进 _MAP.TXT，列表里能直接看到并继续编辑。
    """
    d = d or lut_dir()
    if not d.is_dir():
        return {"ok": False, "err": f"LUT 目录不存在：{d}"}
    import datetime
    m = map_read(d)
    ok = fail = 0
    log: list[str] = []
    taken = {p.name for p in d.iterdir() if p.is_file()}
    for src in paths:
        sp = Path(src)
        if lut_kind(sp.name) not in ("cube", "vlt"):
            fail += 1
            log.append(f"{sp.name}：只有 .cube / .vlt 可以按源文件导入")
            continue
        name = sp.name
        if name in taken:
            stem, suf = sp.stem, sp.suffix
            k = 2
            while f"{stem}-{k}{suf}" in taken:
                k += 1
            name = f"{stem}-{k}{suf}"
        try:
            shutil.copy2(sp, d / name)
        except OSError as exc:
            fail += 1
            log.append(f"{sp.name}：{exc.strerror or exc}")
            continue
        try:
            meta = cube_meta((d / name).read_bytes())
        except Exception:
            meta = {"title": "", "grid": 0, "style": ""}
        m[name] = {
            "orig": sp.name, "fmt": sp.suffix.lstrip(".").upper(),
            "grid": str(meta.get("grid") or ""),
            "src": sp.parent.name,
            "ts": datetime.date.today().isoformat(),
            "style": meta.get("style") or "",
            "machine_name": (_clean_cube_title(meta.get("title") or "") or sp.stem),
        }
        taken.add(name)
        ok += 1
    map_write(d, m)
    return {"ok": True, "okn": ok, "fail": fail, "log": log}


def import_from_gh(rel: str, title: str = "", style: str = "", creator: str = "",
                   preview: str = "", mode: str = "") -> dict:
    """从 V-Log 仓库在线拉一份 LUT（优先 cube）→ 落地到 LUT 目录。

    folder：源文件直落 LUT 目录，不改名、不占槽位、不排序（与社区下载一致）。
    sd：转成 S5L 排进机内槽位。
    """
    if not rel:
        return {"ok": False, "err": "缺少仓库文件路径"}
    d = lut_dir()
    d.mkdir(parents=True, exist_ok=True)
    try:
        raw = X.gh_download(rel)
    except Exception as exc:
        return {"ok": False, "err": f"下载失败：{type(exc).__name__}: {exc}"}
    name = Path(rel).name
    ext = Path(rel).suffix.lstrip(".").upper()
    meta = cube_meta(raw)
    grid = 17 if meta["grid"] <= 17 else 33
    st = (style or meta.get("style") or "VLOG").strip()
    base = (_clean_cube_title(title) or _clean_cube_title(meta.get("title") or "")
            or Path(rel).stem)
    full = _fit_title(_with_style_prefix(st, base))
    folder_mode = (mode or X.settings().get("download_mode") or "") == "folder"

    if folder_mode:
        save = d / name
        if save.exists():
            save = d / f"{Path(rel).stem}-{int(time.time())}{Path(rel).suffix}"
        save.write_bytes(raw)
        m = map_read(d)
        full_title = _folder_machine_name(m, save.name, st, base)
        try:
            cube_write_title(save, full_title)
        except Exception:
            pass
        import datetime
        m[save.name] = {
            "orig": name, "fmt": ext, "grid": str(grid),
            "src": f"V-Log LUT 仓库 · {creator or 'changyun233'}",
            "ts": datetime.date.today().isoformat(), "style": st,
            "preview": preview, "machine_name": full_title,
        }
        map_write(d, m)
        return {"ok": True, "folder_only": True, "file": save.name,
                "title": full_title, "style": st}

    tmp = d / "__gh_tmp.cube"
    tmp.write_bytes(raw)
    used = {int(x.stem) for x in d.glob("*.S5L") if x.stem.isdigit()}
    slot = 1
    while slot in used:
        slot += 1
    dst = d / f"{slot:03d}.S5L"
    full = _unique_title(d, full)
    bake = REPO / "tools" / "bake_s5l.py"
    try:
        cp = _run(_tool_py(bake) + ["--input", str(tmp), "--out", str(dst),
                                    "--size", str(grid), "--title", full])
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    if cp.returncode != 0 or not dst.is_file():
        return {"ok": False, "err": (cp.stderr or cp.stdout or "转换失败")[-300:]}
    m = map_read(d)
    import datetime
    m[dst.name] = {
        "orig": name, "fmt": ext, "grid": str(grid),
        "src": f"V-Log LUT 仓库 · {creator or 'changyun233'}",
        "ts": datetime.date.today().isoformat(), "style": st,
        "preview": preview, "preview_before": "", "code": "",
    }
    map_write(d, m)
    list_rebuild(d)
    return {"ok": True, "slot": slot, "file": dst.name, "title": full, "style": st,
            "grid": grid, "orig": name}


def import_from_lab(code: str, creator_name: str = "", creator_code: str = "",
                    mode: str = "") -> dict:
    """下载官方包 → 取 cube → 转成 S5L → 排下一个空槽 → 记录来源与格调。

    mode：本次下载的临时覆盖（"sd" 转换进卡 / "folder" 只存下载夹）。
          留空则用设置里的 download_mode。
    """
    d = lut_dir()
    d.mkdir(parents=True, exist_ok=True)
    name, cube = lab.download_cube(code)
    meta = cube_meta(cube)
    grid = 17 if meta["grid"] <= 17 else 33
    # 格调 / 预览图优先用目录库里已拉到的真实数据，其次用 cube 头部 #LUMIXPHOTOSTYLE
    cine = catalog.by_code(code) or {}
    style = cine.get("style") or meta["style"]
    preview = cine.get("thumb", "")
    preview_before = cine.get("thumb_before", "")
    # 机内名优先用社区标题；cube 头里的 TITLE 常是编码器写的占位名
    # （DaVinci 导出一律是 "Generated by Resolve"，直接拿来当名字会全部撞车）
    base = ((cine.get("title") or "").strip()
            or _clean_cube_title(meta["title"])
            or Path(name).stem)
    title = _fit_title(_with_style_prefix(style, base))

    folder_mode = (mode or X.settings().get("download_mode") or "") == "folder"

    # 落盘位置：不转换模式直接存进 LUT 目录（=下载目录，管理器立刻可见）；
    # 转换模式仍存一份到下载目录备查。
    save_dir = d if folder_mode else X.lut_out()
    save_dir.mkdir(parents=True, exist_ok=True)
    out_cube = save_dir / name
    out_cube.write_bytes(cube)
    X.record_download({"code": code, "cube_name": name, "bytes": len(cube),
                       "display_path": str(out_cube),
                       "title": base,
                       "machine_name": title,      # 机内名，供下次「按命名查重」
                       "creator_name": creator_name})

    if folder_mode:
        # 「不做转换，直接下载」模式：cube/vlt 已在 LUT 目录，可立即管理，不碰相机槽位。
        # 把社区元数据（格调/编号/标题/预览）登进 _MAP.TXT；机内显示名直接按「格调-名字」
        # 写入 TITLE 与映射表（与转换模式一致，列表/一键改名都能看到规范名）。
        m = map_read(d)
        full_title = _folder_machine_name(m, name, style, base)
        try:
            cube_write_title(out_cube, full_title)
        except Exception:
            pass
        import datetime
        m[name] = {
            "orig": name, "fmt": name.rsplit(".", 1)[-1].upper(), "grid": str(grid),
            "src": f"LUMIX Lab · {creator_name or creator_code or code}",
            "ts": datetime.date.today().isoformat(),
            "style": style, "preview": preview, "preview_before": preview_before,
            "code": code, "machine_name": full_title,
        }
        map_write(d, m)
        return {"folder_only": True, "file": name, "path": str(out_cube),
                "title": full_title, "style": style}

    tmp = d / "__lab_tmp.cube"
    tmp.write_bytes(cube)
    used = {int(x.stem) for x in d.glob("*.S5L") if x.stem.isdigit()}
    slot = 1
    while slot in used:
        slot += 1
    dst = d / f"{slot:03d}.S5L"
    title = _unique_title(d, title)      # 同目录内不允许重名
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
        raise RuntimeError((cp.stderr or cp.stdout or "转换失败")[-300:])

    m = map_read(d)
    import datetime
    m[dst.name] = {
        "orig": name, "fmt": "CUBE", "grid": str(grid),
        "src": f"LUMIX Lab · {creator_name or creator_code or code}",
        "ts": datetime.date.today().isoformat(),
        "style": style, "preview": preview, "preview_before": preview_before,
        "code": code,
    }
    map_write(d, m)
    list_rebuild(d)
    # 「下载后排列」开关：按格调顺序把这条插进对应分组（默认关闭 = 排在末尾）
    if X.settings().get("download_autosort"):
        try:
            sort_lut_by_style(d)
            mm = map_read(d)
            for r in lut_rows():
                if (mm.get(r["file"]) or {}).get("code") == code:
                    slot, dst = int(r["slot"]), d / r["file"]
                    break
        except Exception:
            pass
    return {"slot": slot, "file": dst.name, "title": title, "style": style,
            "grid": grid, "orig": name}


def install_to_sd(code: str = "", cube: str = "") -> dict:
    """把一个已下载的 LUT 装到 SD 卡（target_dir）。

    优先复用本地已有的 S5L（直接复制，保留机内名与格调）；
    本地没有 S5L 时用 .cube 现场烘焙一份写进卡里。
    """
    tgt = (_state.get("target") or X.settings().get("target_dir") or "").strip()
    if not tgt:
        return {"ok": False, "err": "还没指定 SD 卡目录，请先到「设置 → 相机目录」选择"}
    td = Path(tgt)
    if not td.is_dir():
        return {"ok": False, "err": f"SD 卡目录不存在：{td}"}

    d = lut_dir()
    m = map_read(d)
    src: Path | None = None
    rec: dict = {}
    for fn, r in m.items():
        if code and (r.get("code") == code or not code):
            p = d / fn
            if p.is_file():
                src, rec = p, r
                break

    used = {int(x.stem) for x in td.glob("*.S5L") if x.stem.isdigit()}
    slot = 1
    while slot in used:
        slot += 1
    dst = td / f"{slot:03d}.S5L"

    if src is not None:
        shutil.copy2(src, dst)
        tm = map_read(td)
        tm[dst.name] = dict(rec)
        map_write(td, tm)
        list_rebuild(td)
        return {"ok": True, "file": dst.name, "slot": slot, "reused": True}

    # 本地没有 S5L：用 .cube 烘焙
    cube_path = cube
    if not cube_path:
        for r in catalog.list_downloads():
            if r.code == code and r.display_path:
                cube_path = r.display_path
                break
    if not cube_path or not Path(cube_path).is_file():
        return {"ok": False, "err": "本地没有这个 LUT 的 S5L 或 .cube，请先下载"}

    data = Path(cube_path).read_bytes()
    meta = cube_meta(data)
    grid = 17 if meta["grid"] <= 17 else 33
    cine = catalog.by_code(code) or {}
    style = cine.get("style") or meta["style"]
    base = ((cine.get("title") or "").strip()
            or _clean_cube_title(meta["title"])
            or Path(cube_path).stem)
    title = _unique_title(td, _fit_title(f"{style}-{base}" if style else base))

    tmp = td / "__install_tmp.cube"
    tmp.write_bytes(data)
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
        return {"ok": False, "err": (cp.stderr or cp.stdout or "转换失败")[-200:]}

    tm = map_read(td)
    import datetime
    tm[dst.name] = {
        "orig": Path(cube_path).name, "fmt": "CUBE", "grid": str(grid),
        "src": cinfo_src(cine, code), "ts": datetime.date.today().isoformat(),
        "style": style, "preview": cine.get("thumb", ""),
        "preview_before": cine.get("thumb_before", ""), "code": code,
    }
    map_write(td, tm)
    list_rebuild(td)
    return {"ok": True, "file": dst.name, "slot": slot, "reused": False}


def cinfo_src(cine: dict, code: str) -> str:
    name = cine.get("creator_name") or ""
    return f"LUMIX Lab · {name or code}"


def _sy_download(a: dict) -> dict:
    """抓当前 zip → 解全部 LUT → 存一份到 Downloads/LUMIX_LUT → 转成 S5L。"""
    cat = a.get("cat", "25周年专属")
    preview = a.get("preview", "")
    files, zip_url = X.songying_fetch(cat, preview)
    folder_only = (a.get("mode") or X.settings().get("download_mode") or "") == "folder"
    d = lut_dir()
    # 不转换模式直接落到 LUT 目录（=下载目录，管理器立刻可见）；转换模式落下载目录备查
    save_dir = d if folder_only else X.lut_out()
    save_dir.mkdir(parents=True, exist_ok=True)
    saved, baked = [], []
    used = {int(x.stem) for x in d.glob("*.S5L") if x.stem.isdigit()}
    m = map_read(d)
    import datetime
    slot = 1
    full_titles: dict[str, str] = {}
    for name, raw in files:
        out = save_dir / name
        out.write_bytes(raw)
        saved.append(str(out))
        if folder_only:
            # 不转换：cube/vlt 直落 LUT 目录，登记格调/标题（不排序、不占槽位）；
            # 机内显示名同样按「格调-名字」写入 TITLE 行 + 映射表。
            meta = cube_meta(raw)
            style_f = meta["style"]
            base_f = _clean_cube_title(meta["title"]) or Path(name).stem
            full_f = _folder_machine_name(m, name, style_f, base_f)
            try:
                cube_write_title(out, full_f)
            except Exception:
                pass
            m[name] = {"orig": name, "fmt": name.rsplit(".", 1)[-1].upper(),
                       "grid": str(meta["grid"]), "src": f"松影俱乐部 · {cat}",
                       "ts": datetime.date.today().isoformat(), "style": style_f,
                       "preview": a.get("preview", ""), "machine_name": full_f}
            full_titles[name] = full_f
            continue
        meta = cube_meta(raw)
        grid = 17 if meta["grid"] <= 17 else 33
        style = meta["style"]
        base = _clean_cube_title(meta["title"]) or Path(name).stem
        title = _fit_title(_with_style_prefix(style, base))
        while slot in used:
            slot += 1
        dst = d / f"{slot:03d}.S5L"
        title = _unique_title(d, title)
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
                           "display_path": str(save_dir / name),
                           "title": a.get("title", ""),
                           "machine_name": full_titles.get(name) or a.get("title", ""),
                           "creator_name": ""})
    if not folder_only and baked and X.settings().get("download_autosort"):
        try:
            sort_lut_by_style(d)
        except Exception:
            pass
    return {"ok": True, "saved": saved, "baked": baked, "state": state_payload()}


def _lab_sync_worker() -> None:
    try:
        lab.sync_catalog()
        X.save_settings(last_sync=time.time())
    except Exception:
        pass
    # 列表接口不带格调，格调只在详情接口里。同步完必须接着补一次，
    # 否则「同步索引」结束后格调分类一直是空的（前端就是按这个状态等的）。
    try:
        if catalog.pending_enrich_count():
            lab.enrich()
            lab.mark_enriched_lang(lab.lang())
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
    ext = ".png" if urlparse(p).path.lower().endswith(".png") else ".jpg"
    return THUMB_DIR / (h + ext)


# 同一个 URL 同时被多张卡片/多页请求时只下载一次
_thumb_locks: dict[str, threading.Lock] = {}
_thumb_locks_guard = threading.Lock()


def _thumb_lock(p: str) -> threading.Lock:
    with _thumb_locks_guard:
        lk = _thumb_locks.get(p)
        if lk is None:
            lk = threading.Lock()
            _thumb_locks[p] = lk
        return lk


def _img_ctype(data: bytes, p: str) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    low = urlparse(p).path.lower()
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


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


def _run_sync(enrich_too: bool = True) -> int:
    """同步一次本地库；成功后把缺格调的条目补齐。返回本次拉到的条数。

    格调（photo_style）只有详情接口才返回，所以列表同步完必须接着补，
    否则界面上的「格调」永远是空的。
    """
    try:
        n = lab.sync_catalog()
        X.save_settings(last_sync=time.time())
    except Exception:
        return 0
    if enrich_too:
        try:
            if catalog.pending_enrich_count():
                lab.enrich()
                lab.mark_enriched_lang(lab.lang())
        except Exception:
            pass
    return n


def _auto_sync_start() -> None:
    """启动时按「自动更新」设置决定是否同步一次。"""
    # 松影列表预热：放后台抓，不挡启动、也不挡前台列表接口（缓存旧了就丢后台重抓）
    try:
        threading.Thread(target=X.sy_items, kwargs={"force": True}, daemon=True).start()
    except Exception:
        pass
    # 上次退出时「补格调」没跑完（列表同步了但详情还没补）：启动后接着补，
    # 否则格调分类会一直空着，用户点多少次同步都没用。
    try:
        if catalog.pending_enrich_count():
            threading.Thread(target=_lab_enrich_worker, daemon=True).start()
    except Exception:
        pass
    try:
        if not X.should_auto_sync():
            return
        _run_sync(enrich_too=True)
    except Exception:
        pass


def _sync_loop() -> None:
    """运行期间按「自动更新」周期复查 —— 程序长时间开着也会自己更新，
    不需要重启。每 30 分钟判断一次是否到期。"""
    time.sleep(90)                       # 先让启动那一次跑完，别抢限流
    while True:
        try:
            gap = X.auto_sync_gap()
            if gap > 0:
                last = float(X.settings().get("last_sync") or 0)
                if time.time() - last >= gap:
                    _run_sync(enrich_too=True)
        except Exception:
            pass
        time.sleep(1800)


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


def _system_lang() -> str:
    """按 Windows 当前用户的界面语言挑一个可用的界面语言。"""
    try:
        if sys.platform == "darwin":
            return compat.mac_system_lang()
        if os.name == "nt":
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            prim, sub = lid & 0x3FF, (lid >> 10) & 0x3F
            if prim == 0x04:                 # 中文
                if sub == 0x01:              # 台湾
                    return "zh-TW"
                if sub in (0x03, 0x05):      # 香港 / 澳门
                    return "yue"
                return "zh-CN"
            if prim == 0x11:                 # 日语
                return "ja"
            if prim == 0x09:                 # 英语
                return "en"
    except Exception:
        pass
    return "en"


def _clear_cache_files() -> dict:
    """一键清除预览图缓存（不动本地 LUT、设置与目录库）。"""
    freed = 0
    try:
        if THUMB_DIR.is_dir():
            for p in list(THUMB_DIR.iterdir()):
                try:
                    if p.is_file():
                        freed += p.stat().st_size
                        p.unlink()
                except OSError:
                    pass
    except Exception:
        pass
    return {"ok": True, "freed": freed, "disk_bytes": _thumbs_bytes()}


# ────────────────────────────── 备份 LUT 转移（按原备份 / .cube / .S5L）
_INVALID_FN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_S5L_FLAG_YCBCR33 = 0x04
_S5L_BEEF_SIZE = 2944


def _safe_fn(name: str, fallback: str = "LUT") -> str:
    t = _INVALID_FN.sub("_", str(name or "").strip()).strip(" .")
    t = re.sub(r"\s+", " ", t)
    return t[:90] or fallback


def _uniq_out(dest: Path, stem: str, ext: str) -> Path:
    p = dest / f"{stem}{ext}"
    if not p.exists():
        return p
    n = 2
    while True:
        q = dest / f"{stem}-{n}{ext}"
        if not q.exists():
            return q
        n += 1


def _s5l_to_cube_text(raw: bytes, title: str = "", style: str = "") -> tuple[str, int]:
    """把 S5L 里的 Direct-YCbCr 3D-LUT 反推成 RGB .cube 文本。

    S5L 存的是 YCbCr→YCbCr 网格（17^3 / 33^3，8-bit 打包）；这里用同一套
    BT.601 Full-Range 公式做 RGB→YCbCr、三线性插值、再转回 RGB。
    受 8-bit 量化与 YCbCr 网格限制，属于有损还原（与原 cube 可能有小偏差）。
    """
    if len(raw) < 64:
        raise ValueError("S5L 文件过短")
    magic, _ver, flags, _crc = struct.unpack_from("<4I", raw, 0)
    if magic != S5L_MAGIC:
        raise ValueError("不是 S5L1 容器")
    n = 33 if (flags & _S5L_FLAG_YCBCR33) else 17
    expected = 64 + _S5L_BEEF_SIZE + n * n * n * 4
    if len(raw) != expected:
        raise ValueError(f"S5L 大小不符（{len(raw)} != {expected}）")
    tb = raw[S5L_TITLE_OFF:S5L_TITLE_OFF + S5L_TITLE_LEN].split(b"\x00", 1)[0]
    title = (title or tb.decode("utf-8", "replace")).strip()
    step = 8.0 if n == 33 else 16.0
    last_lo = (n - 2) * step
    last_w = 255.0 - last_lo
    nn = n * n
    words = struct.unpack_from(f"<{n * n * n}I", raw, 64 + _S5L_BEEF_SIZE)

    def coord(v: float) -> float:
        if v < 0.0:
            v = 0.0
        elif v > 255.0:
            v = 255.0
        u = v / step if v <= last_lo else (n - 2) + (v - last_lo) / last_w
        return n - 1.0 if u > n - 1 else u

    lines = [f'TITLE "{title.replace(chr(34), "")}"', f"LUT_3D_SIZE {n}"]
    if style:
        lines.append(f"#LUMIXPHOTOSTYLE {style.strip().upper()}")
    lines.append("")
    scale = 255.0 / (n - 1)
    for bi in range(n):
        b = bi * scale
        for gi in range(n):
            g = gi * scale
            for ri in range(n):
                r = ri * scale
                uy = coord(0.299 * r + 0.587 * g + 0.114 * b)
                ub = coord(-0.168736 * r - 0.331264 * g + 0.5 * b + 128.0)
                uc = coord(0.5 * r - 0.418688 * g - 0.081312 * b + 128.0)
                y0 = int(uy); b0 = int(ub); c0 = int(uc)
                if y0 > n - 2: y0 = n - 2
                if b0 > n - 2: b0 = n - 2
                if c0 > n - 2: c0 = n - 2
                fy = uy - y0; fb = ub - b0; fc = uc - c0
                Y = Cb = Cr = 0.0
                for dc, wc in ((0, 1.0 - fc), (1, fc)):
                    if wc <= 0.0:
                        continue
                    bc = (c0 + dc) * nn
                    for db, wb in ((0, 1.0 - fb), (1, fb)):
                        wcb = wc * wb
                        if wcb <= 0.0:
                            continue
                        bb = bc + (b0 + db) * n
                        for wy, v in ((1.0 - fy, words[bb + y0]), (fy, words[bb + y0 + 1])):
                            w = wcb * wy
                            if w <= 0.0:
                                continue
                            Y += w * (v & 0xFF)
                            Cb += w * ((v >> 8) & 0xFF)
                            Cr += w * ((v >> 16) & 0xFF)
                ro = Y + 1.402 * (Cr - 128.0)
                go = Y - 0.344136 * (Cb - 128.0) - 0.714136 * (Cr - 128.0)
                bo = Y + 1.772 * (Cb - 128.0)
                ro = 0.0 if ro < 0 else (255.0 if ro > 255 else ro)
                go = 0.0 if go < 0 else (255.0 if go > 255 else go)
                bo = 0.0 if bo < 0 else (255.0 if bo > 255 else bo)
                lines.append(f"{ro / 255.0:.5f} {go / 255.0:.5f} {bo / 255.0:.5f}")
    return "\n".join(lines) + "\n", n


def _transfer_backup_lut(bid: str, mode: str, dest: str) -> dict:
    """把备份里的 LUT 文件夹转移到目标目录：原样 / .cube / .S5L。"""
    src = cardio.backup_lut_dir(bid)
    if mode not in ("original", "cube", "s5l"):
        raise ValueError("不支持的还原格式")
    raw_dest = str(dest or "").strip().strip('"')
    if not raw_dest:
        raise ValueError("请选择目标目录")
    dst = Path(os.path.expandvars(os.path.expanduser(raw_dest)))
    try:
        dst.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"目标目录不可用：{exc}")
    if not dst.is_dir():
        raise ValueError("目标目录不可用")
    sres, dres = src.resolve(), dst.resolve()
    if sres == dres or sres in dres.parents or dres in sres.parents:
        raise ValueError("目标目录不能与备份目录互相包含")

    if mode == "original":
        # 按原备份：连 S5L.TXT / _MAP.TXT / 子目录一起原样复制（同名覆盖）
        files = [p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file()]
        shutil.copytree(src, dst, dirs_exist_ok=True)
        return {"ok": True, "mode": mode, "dest": str(dst), "count": len(files),
                "files": files[:60], "skipped": []}

    m = map_read(src)
    made: list[str] = []
    skipped: list[str] = []
    if mode == "cube":
        for p in sorted(src.rglob("*"), key=lambda x: str(x).lower()):
            if not p.is_file():
                continue
            kind = lut_kind(p.name)
            rel = p.relative_to(src).as_posix()
            rec = m.get(rel) or m.get(p.name) or {}
            if kind == "s5l":
                try:
                    info = s5l_read(p)
                    title = (rec.get("machine_name") or info.get("title") or p.stem).strip()
                    style = (rec.get("style") or "").strip()
                    text, _grid = _s5l_to_cube_text(p.read_bytes(), title, style)
                    out = _uniq_out(dst, _safe_fn(title, p.stem), ".cube")
                    out.write_text(text, encoding="utf-8", newline="\n")
                    made.append(out.name)
                except Exception as exc:
                    skipped.append(f"{rel}: {exc}")
            elif kind == "cube":
                out = _uniq_out(dst, _safe_fn(p.stem, p.stem), ".cube")
                shutil.copy2(p, out)
                made.append(out.name)
            elif kind == "vlt":
                skipped.append(f"{rel}: .vlt 暂不转 .cube")
        return {"ok": True, "mode": mode, "dest": str(dst), "count": len(made),
                "files": made[:60], "skipped": skipped[:20]}

    # mode == "s5l"：S5L 按新槽位号写出（标题撞名自动 -2），cube/vlt 现场烘焙成 S5L
    used_slots = {int(x.stem) for x in dst.glob("*.S5L") if x.stem.isdigit()}
    used_titles: set[str] = set()
    for x in dst.glob("*.S5L"):
        try:
            used_titles.add((s5l_read(x)["title"] or "").strip())
        except Exception:
            pass
    slot = 1

    def next_slot() -> int:
        nonlocal slot
        while slot in used_slots:
            slot += 1
        used_slots.add(slot)
        return slot

    bake = REPO / "tools" / "bake_s5l.py"
    for p in sorted(src.rglob("*"), key=lambda x: str(x).lower()):
        if not p.is_file():
            continue
        kind = lut_kind(p.name)
        rel = p.relative_to(src).as_posix()
        rec = m.get(rel) or m.get(p.name) or {}
        if kind == "s5l":
            try:
                raw = p.read_bytes()
                info = s5l_read(p)
                title = (rec.get("machine_name") or info.get("title") or "").strip()
                if title:
                    title = _fit_title(title)
                    title = _dedupe_title(used_titles, title)
                else:
                    title = (info.get("title") or "").strip()
                buf = bytearray(raw)
                tb = title.encode("utf-8")[:S5L_TITLE_LEN - 1]
                buf[S5L_TITLE_OFF:S5L_TITLE_OFF + S5L_TITLE_LEN] = tb + b"\x00" * (S5L_TITLE_LEN - len(tb))
                out = dst / f"{next_slot():03d}.S5L"
                out.write_bytes(bytes(buf))
                if title:
                    used_titles.add(title)
                made.append(out.name)
            except Exception as exc:
                skipped.append(f"{rel}: {exc}")
        elif kind in ("cube", "vlt"):
            try:
                raw = p.read_bytes()
                meta = cube_meta(raw)
                grid = 17 if meta["grid"] <= 17 else 33
                title = (rec.get("machine_name") or meta.get("title") or p.stem).strip()
                style = (rec.get("style") or meta.get("style") or "").strip()
                if style:
                    base = _clean_cube_title(_strip_style_prefix(title)) or title
                    title = _with_style_prefix(style, base)
                title = _dedupe_title(used_titles, _fit_title(title))
                out = dst / f"{next_slot():03d}.S5L"
                fd, tmp = tempfile.mkstemp(prefix="__transfer_", suffix=p.suffix, dir=str(dst))
                try:
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(raw)
                    cp = _run(_tool_py(bake) + ["--input", tmp, "--out", str(out),
                                                "--size", str(grid), "--title", title])
                finally:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
                if cp.returncode != 0 or not out.is_file():
                    skipped.append(f"{rel}: 烘焙失败")
                    continue
                used_titles.add(title)
                made.append(out.name)
            except Exception as exc:
                skipped.append(f"{rel}: {exc}")
    if made:
        list_rebuild(dst)
    return {"ok": True, "mode": mode, "dest": str(dst), "count": len(made),
            "files": made[:60], "skipped": skipped[:20]}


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


def _all_source_rows() -> list[dict]:
    """全来源行：LUMIX Lab 本地索引 + 松影 + V-Log 仓库。

    统计口径必须是这三处之和。只用 catalog.count() 会永远显示 210，
    加进来的两个在线来源不会被算进去，看起来像写死的数。
    """
    out: list[dict] = []
    try:
        out += catalog.ranking(99999, "")
    except Exception:
        pass
    for loader in (X.sy_items, X.gh_items):
        try:
            out += loader()
        except Exception:
            pass
    return out


def _source_counts() -> dict:
    """三个来源各自的条数（Lab 本地索引 / 松影 / V-Log 仓库）。"""
    def _n(fn):
        try:
            return len(fn())
        except Exception:
            return 0
    return {"lab": catalog.count(), "sy": _n(X.sy_items), "gh": _n(X.gh_items)}


def _row_hit(r: dict, f, skip: str = "") -> bool:
    """通用筛选判定；skip 是「本维度自己不算」（算分面计数时用）。"""
    if skip != "genre" and f.genres:
        want = {s.upper() for s in f.genres}
        if str(r.get("genre") or "").upper() not in want:
            return False
    if skip != "style" and f.styles:
        want = {s.upper() for s in f.styles}
        if str(r.get("style") or "").upper() not in want:
            return False
    if skip != "country" and f.countries:
        want = {s.upper() for s in f.countries}
        if str(r.get("country") or "").upper() not in want:
            return False
    if getattr(f, "creator", ""):
        c = f.creator.lower()
        if c not in str(r.get("creator_code") or "").lower() and \
           c not in str(r.get("creator_name") or "").lower():
            return False
    if getattr(f, "keyword", ""):
        kw = f.keyword.lower()
        hay = " ".join(str(r.get(k) or "")
                       for k in ("title", "creator_name", "code", "style", "genre"))
        if kw not in hay.lower():
            return False
    return True


def _facet_counts(rows: list[dict], f, dim: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        if not _row_hit(r, f, skip=dim):
            continue
        k = str(r.get(dim) or "").strip()
        if k:
            out[k] = out.get(k, 0) + 1
    return out


def _gh_apply(rows: list[dict], f) -> list[dict]:
    """把 GitHub 仓库条目套上与 LUMIX Lab 相同的筛选口径。

    仓库侧只有标题、作者、文件名、格调这几项，题材/国家没有对应字段：
    这两类筛选一旦选中，结果必然为空（分面计数同样返回 0），不做假数据。
    """
    out = rows
    if getattr(f, "genres", None) or getattr(f, "countries", None):
        return []
    if getattr(f, "styles", None):
        want = {s.lower() for s in f.styles}
        out = [r for r in out if str(r.get("style") or "").lower() in want]
    if getattr(f, "creator", ""):
        cw = f.creator.lower()
        if cw.startswith("gh:"):            # 仓库作者用 gh:<目录名> 作为作者编号
            target = cw[3:]
            out = [r for r in out if str(r.get("gh_author") or "").lower() == target]
        else:
            out = [r for r in out
                   if cw in str(r.get("creator_name") or "").lower()
                   or cw in str(r.get("gh_author") or "").lower()]
    if getattr(f, "keyword", ""):
        kw = f.keyword.lower()

        def _hit(r: dict) -> bool:
            hay = " ".join(str(r.get(k) or "")
                           for k in ("title", "creator_name", "gh_author", "gh_file", "style"))
            return kw in hay.lower()

        out = [r for r in out if _hit(r)]
    return out


def _gh_rows(src: str) -> list[dict]:
    """按来源参数取仓库条目：gh = 全部，gh:<author> = 该作者目录。"""
    try:
        rows = X.gh_items()
    except Exception:
        return []
    if src.startswith("gh:") and len(src) > 3:
        return [r for r in rows if r.get("gh_author") == src[3:]]
    return rows


def _set_clipboard(text: str) -> None:
    if os.name != "nt":
        if sys.platform == "darwin":
            compat.mac_set_clipboard(text)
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
        # 本地缓存优先：有就直接回本地文件，不联网、不重新拉图。
        # 缓存键是来源图片 URL 的哈希；来源更新后 URL 变化会落到新键，
        # 只有本地缺失（新条目 / 新图片地址）才联网拉一次并写盘。
        try:
            if f.is_file():
                data = f.read_bytes()
                if data:
                    return self._bytes(data, _img_ctype(data, p),
                                       "public, max-age=2592000")
        except OSError:
            pass
        if not cache_on:
            url = p if p.startswith("http") else LAB_IMG_HOST + p
            self.send_response(302)
            self.send_header("Location", url)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with _thumb_lock(p):
            try:
                if f.is_file():
                    data = f.read_bytes()
                    if data:
                        return self._bytes(data, _img_ctype(data, p),
                                           "public, max-age=2592000")
            except OSError:
                pass
            try:
                data = _thumb_fetch(p)
            except Exception as exc:
                return self._json({"ok": False, "err": str(exc)}, 502)
            if data:
                try:
                    THUMB_DIR.mkdir(parents=True, exist_ok=True)
                    tmp = f.with_name(f.name + f".tmp-{threading.get_ident()}")
                    tmp.write_bytes(data)
                    os.replace(tmp, f)
                except OSError:
                    pass
            return self._bytes(data, _img_ctype(data, p),
                               "public, max-age=2592000")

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
        if u.path == "/i18n.js":
            # 界面多语言字典（不预载进 exe 的「社区数据」是另一回事：这是界面文案，随包发布）
            return self._file("i18n.js")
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
                X.remember_lut_dir(str(p))            # 记住 + 记入最近目录（最多 5 条）
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/pickdir":
                p = pick_dir(str(d))
                if p:
                    _state["dir"] = p
                    X.remember_lut_dir(p)             # 记住 + 记入最近目录（最多 5 条）
                return self._json({"ok": bool(p), "dir": p, "state": state_payload()})

            if u.path == "/api/target/pick":
                p = pick_dir(_state.get("target") or "")
                if p:
                    _state["target"] = p
                return self._json({"ok": bool(p), "target": p, "state": state_payload()})

            if u.path == "/api/reveal":
                want = Path(a.get("path", ""))
                allowed = [EEPBACKUP, REPO / "out", REPO / "out" / "mods", lut_dir(), BASE,
                           X.lut_out(), catalog.CACHE_DIR]
                hit = next((x for x in allowed if want.resolve() == x.resolve()), None)
                if not hit or not hit.exists():
                    return self._json({"ok": False, "err": "路径不在允许范围内"}, 400)
                if sys.platform == "win32":
                    os.startfile(str(hit))        # noqa: S606 — 打开资源管理器，无控制台
                elif sys.platform == "darwin":
                    compat.open_path(hit)
                return self._json({"ok": True})

            if u.path == "/api/lut/rename":
                f = d / a["file"]
                title = (a.get("title") or "").strip()
                if not title:
                    return self._json({"ok": False, "err": "名字不能为空"}, 400)
                if is_s5l(f.name):
                    # S5L 机内名是相机头里的 24 字节（23 字节有效）
                    if len(title.encode("utf-8")) > S5L_TITLE_LEN - 1:
                        return self._json({"ok": False, "err": "超过 23 字节"}, 400)
                    s5l_write_title(f, title)
                else:
                    # cube/vlt 是文本源 LUT：改 TITLE 行，并把显示名记进映射表
                    if not cube_write_title(f, title):
                        return self._json({"ok": False, "err": "写入标题失败"}, 500)
                    rel = a["file"]
                    m = map_read(d)
                    rec = m.get(rel, {})
                    rec["machine_name"] = title
                    m[rel] = rec
                    map_write(d, m)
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
                apply_order(d, order)
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/delete":
                m = map_read(d)
                failed = []
                for f in a.get("files") or []:
                    p = d / f
                    if p.is_file():
                        try:
                            p.unlink()
                        except OSError as exc:
                            failed.append(f"{f}（{exc.strerror or exc}）")
                            continue
                    m.pop(f, None)
                map_write(d, m)
                # 删完重编号：不留空号，免得相机里槽位断档
                names = [p.name for p in sorted(d.glob("*.S5L"), key=lambda p: p.name)]
                want = [f"{i:03d}.S5L" for i in range(1, len(names) + 1)]
                if names != want:
                    apply_order(d, names)
                else:
                    list_rebuild(d)
                if failed:
                    return self._json({
                        "ok": False,
                        "err": "部分文件删不掉（可能被别的程序占用）：" + "；".join(failed),
                        "state": state_payload()})
                return self._json({"ok": True, "state": state_payload()})

            if u.path == "/api/lut/rebuild":
                n = list_rebuild(d)
                return self._json({"ok": True, "n": n, "state": state_payload()})

            if u.path == "/api/lut/export":
                m = map_read(d)
                rows = ["槽位\t机内显示名\t原始文件\t格式\t网格\t来源\t字节\t校验"]
                for r in lut_rows():
                    chk = "—" if r.get("kind") != "s5l" else ("OK" if r["crc"] else "X")
                    rows.append(f"{r['slot']}\t{r['title']}\t{r['orig'] or '-'}\t"
                                f"{r['fmt'] or '-'}\t{r['grid'] or '?'}\t{r['src'] or '-'}\t"
                                f"{r['size']:,}\t{chk}")
                out = d / EXPORT_NAME
                out.write_text("\n".join(rows) + "\n", encoding="utf-8-sig")
                return self._json({"ok": True, "path": str(out)})

            if u.path == "/api/lut/import":
                import_mode = str(a.get("mode") or "convert").strip().lower()
                paths = a.get("paths") or pick_files(str(d))
                if not paths:
                    return self._json({"ok": False, "err": "未选择文件"})
                m = map_read(d)
                import datetime
                if import_mode == "keep":
                    r = import_lut_keep(paths)
                    if r.get("ok"):
                        r["state"] = state_payload()
                    return self._json(r)
                bake = REPO / "tools" / "bake_s5l.py"
                used = {int(p.stem) for p in d.glob("*.S5L") if p.stem.isdigit()}
                slot, ok, fail, log = 1, 0, 0, []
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
                                                "--size", str(grid),
                                                "--title", _unique_title(d, _fit_title(sp.stem))])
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

            if u.path == "/api/lut/styles":
                return self._json({"ok": True, "rows": style_options()})

            if u.path == "/api/lut/style":
                f = a.get("file") or ""
                if not f:
                    return self._json({"ok": False, "err": "缺少文件名"})
                r = apply_style([f], a.get("style") or "", bool(a.get("rename")))
                r["state"] = state_payload()
                return self._json(r)

            if u.path == "/api/lut/style_bulk":
                # 多选统一设置格调（属性面板里直接改，不再单独按钮）
                files = [str(x) for x in (a.get("files") or []) if str(x).strip()]
                if not files:
                    return self._json({"ok": False, "err": "没有选中任何条目"})
                r = apply_style(files, a.get("style") or "", bool(a.get("rename")))
                r["state"] = state_payload()
                return self._json(r)

            if u.path == "/api/lut/syncmeta":
                # 批量对齐社区：能匹配到社区条目的，补上编号 / 格调 / 预览图
                _idx_cache["ts"] = 0.0        # 强制重建索引，拿到最新同步的目录
                res = lut_sync_meta()
                if res.get("ok"):
                    res["state"] = state_payload()
                return self._json(res)

            if u.path == "/api/lut/renameauto":
                # 批量改名：能对上社区的，机内名统一为「格调-社区标题」
                _idx_cache["ts"] = 0.0
                res = lut_rename_auto()
                if res.get("ok"):
                    res["state"] = state_payload()
                return self._json(res)

            if u.path == "/api/sy/list":
                return self._json({"ok": True, "rows": X.songying_list(a.get("cat", "25周年专属"))})

            if u.path == "/api/gh/download":
                with _DL_LOCK:
                    res = import_from_gh(
                        rel=(a.get("rel") or "").strip(),
                        title=(a.get("title") or "").strip(),
                        style=(a.get("style") or "").strip(),
                        creator=(a.get("creator") or "").strip(),
                        preview=(a.get("preview") or "").strip(),
                        mode=str(a.get("mode") or ""))
                return self._json(res)

            if u.path == "/api/sy/download":
                with _DL_LOCK:
                    res = _sy_download(a)
                return self._json(res)

            if u.path == "/api/lab/downloads":
                return self._json({"ok": True, "rows": X.downloads()})

            if u.path == "/api/downloads/check":
                code = str(a.get("code") or "")
                title = str(a.get("title") or "")
                mname = str(a.get("machine_name") or "")
                hit = catalog.find_download(code=code, title=title, machine_name=mname,
                                            cube_name=str(a.get("cube_name") or ""))
                # 有的 LUT 是直接拷进内存卡的，下载记录里没有 —— 按机内名再查一遍卡
                card = None
                if not hit:
                    # 后端按实际命名规则算一遍预计机内名，避免前端拼的名字和真实落卡名不一致
                    want = ""
                    if title:
                        want = _norm_name(_fit_title(_with_style_prefix(a.get("style") or "", title)))
                    keys = {k for k in (_norm_name(title), _norm_name(mname), want) if k}
                    if keys:
                        for r in lut_rows():
                            ct = r.get("title") or ""
                            # 卡内名去掉格调前缀后也算：STD-Teal Flat-S ↔ Teal Flat-S
                            base = _norm_name(_strip_style_prefix(ct))
                            if _norm_name(ct) in keys or (base and base in keys):
                                card = {"title": r.get("title") or "",
                                        "machine_name": r.get("title") or "",
                                        "style": r.get("style") or "",
                                        "file": r.get("file") or "",
                                        "saved_at": 0}
                                break
                entry = hit or card
                return self._json({
                    "ok": True,
                    "found": bool(entry),
                    "source": "download" if hit else ("card" if card else ""),
                    "entry": entry or {}})

            if u.path == "/api/lab/dlremove":
                ok = X.delete_download(a.get("code", ""), bool(a.get("remove_file")))
                return self._json({"ok": ok})

            if u.path == "/api/lab/dlopen":
                folder = Path(a.get("path", str(X.lut_out())))
                target = folder if folder.is_dir() else folder.parent
                try:
                    if sys.platform == "darwin":
                        compat.open_path(target)
                    else:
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
                    elif sys.platform == "darwin":
                        compat.open_path(p, reveal=True)
                    return self._json({"ok": True})
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)})

            if u.path == "/api/lab/dlcopy":
                _set_clipboard(a.get("path", ""))
                return self._json({"ok": True})

            if u.path == "/api/drives":
                return self._json({"ok": True, "drives": _drive_rows(),
                                   "target": _state.get("target") or ""})

            if u.path == "/api/target/set":
                p = str(a.get("path") or "").strip()
                if p and not Path(p).is_dir():
                    return self._json({"ok": False, "err": f"这个盘现在读不到（读卡器里可能没插卡）：{p}"}, 400)
                _state["target"] = p
                X.save_settings(target_dir=p)
                return self._json({"ok": True, "state": state_payload()})

            # ── SD 卡备份与跨卡复制 ──
            if u.path == "/api/card/backup":
                try:
                    r = cardio.backup(target=_state.get("target") or "",
                                      lut=str(lut_dir()),
                                      note=str(a.get("note") or ""))
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)}, 400)
                return self._json(r)

            if u.path == "/api/card/backups":
                try:
                    rows = cardio.list_backups()
                except Exception:
                    rows = []
                return self._json({"ok": True, "rows": rows,
                                   "root": str(cardio.BACKUP_ROOT)})

            if u.path == "/api/card/restore":
                try:
                    r = cardio.restore(str(a.get("id") or ""),
                                       str(a.get("target") or ""),
                                       a.get("parts") or None)
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)}, 400)
                return self._json(r)

            if u.path == "/api/card/transfer_lut":
                try:
                    r = _transfer_backup_lut(str(a.get("id") or ""),
                                             str(a.get("mode") or ""),
                                             str(a.get("dest") or ""))
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)}, 400)
                return self._json(r)

            if u.path == "/api/card/open":
                p = Path(str(a.get("path") or cardio.BACKUP_ROOT))
                if not p.is_dir():
                    return self._json({"ok": False, "err": "目录不存在"}, 400)
                if sys.platform == "win32":
                    os.startfile(str(p))          # noqa: S606 — 打开资源管理器
                elif sys.platform == "darwin":
                    compat.open_path(p)
                return self._json({"ok": True})

            if u.path == "/api/pickdir":
                kind = a.get("kind", "")
                initial = {"download": str(X.lut_out()),
                           "cache": str(catalog.CACHE_DIR),
                           "transfer": str(lut_dir()),
                           "target": _state.get("target") or ""}.get(kind, "")
                p = pick_dir(initial)
                return self._json({"ok": bool(p), "path": p})

            if u.path == "/api/openurl":
                url = str(a.get("url") or "")
                if not url.startswith(("https://github.com/", "https://lumix-base",
                                       "https://developer.microsoft")):
                    return self._json({"ok": False, "err": "该链接不在允许范围内"}, 400)
                try:
                    if sys.platform == "darwin":
                        compat.open_url(url)
                    else:
                        os.startfile(url)      # noqa: S606 — 打开外部浏览器
                    return self._json({"ok": True})
                except Exception as exc:
                    return self._json({"ok": False, "err": str(exc)}, 500)

            if u.path == "/api/update/download":
                return self._json(update_download())

            if u.path == "/api/update/progress":
                return self._json(update_progress())

            if u.path == "/api/update/apply":
                return self._json(update_apply())

            if u.path == "/api/update/check":
                return self._json(check_update())

            if u.path == "/api/cache/clear":
                return self._json(_clear_cache_files())

            if u.path == "/api/settings":
                if a:
                    # 目录允许手输/粘贴：先规范化再试建。建不出来就不落盘 ——
                    # 否则 lut_out() 会静默回退到默认目录，用户以为改成功了。
                    for key, label in (("download_dir", "下载目录"),
                                       ("cache_dir", "缓存目录")):
                        if key not in a:
                            continue
                        raw = str(a.get(key) or "").strip().strip('"').strip("'")
                        if not raw:
                            a.pop(key, None)      # 空值＝保持原样，不改成空
                            continue
                        try:
                            p = Path(os.path.expandvars(os.path.expanduser(raw)))
                            p.mkdir(parents=True, exist_ok=True)
                        except OSError as exc:
                            return self._json(
                                {"ok": False, "err": f"{label}无法使用：{exc}"}, 400)
                        a[key] = str(p)
                    # 界面语言：只接受白名单（前端 select 给的也是这几个），非法值不落盘
                    if "ui_lang" in a:
                        lang = str(a.get("ui_lang") or "").strip()
                        if lang == "system" or lang in UI_LANGS:
                            a["ui_lang"] = lang
                        else:
                            a.pop("ui_lang", None)
                    # 格调分组顺序：只接受字符串数组，去空、去重、统一大写
                    if "style_order" in a:
                        raw = a.get("style_order")
                        if isinstance(raw, list):
                            seen, clean = set(), []
                            for x in raw[:80]:
                                k = str(x).strip().upper()
                                if k and k not in seen:
                                    seen.add(k)
                                    clean.append(k)
                            a["style_order"] = clean
                        else:
                            a.pop("style_order", None)
                    s = X.save_settings(**a)
                    if s.get("cache_samples"):
                        threading.Thread(target=_warm_thumbs, daemon=True).start()
                    else:
                        threading.Thread(target=_clear_thumbs, daemon=True).start()
                    return self._json({"ok": True, "settings": s, "paths": _paths_payload()})
                return self._json({"ok": True, "settings": X.settings(),
                                   "version": APP_VER,
                                   "sys_lang": _system_lang(),
                                   "style_order_default": list(X.DEFAULT_STYLE_ORDER),
                                   "paths": _paths_payload(),
                                   "drives": _drive_rows(),
                                   "last_sync_text": X.last_sync_text(),
                                   "count": catalog.count(),
                                   "enriched": catalog.enriched_count(),
                                   "pending_enrich": catalog.pending_enrich_count(),
                                   "disk_bytes": _thumbs_bytes(),
                                   # 三个来源各自的实时条数 + 仓库索引抓取时间，
                                   # 设置页直接显示，避免再被当成「写死的统计」
                                   "src_counts": _source_counts(),
                                   "gh_index_time": X.gh_index_time()})

            if u.path == "/api/lab/suggest":
                return self._json({"ok": True, "rows": X.suggest(a.get("kw", ""))})

            if u.path == "/api/lab/search":
                return self._json({"ok": True, **X.search(a.get("kw", ""))})

            if u.path == "/api/lab/hotwords":
                return self._json({"ok": True, "rows": X.hotwords()})

            if u.path == "/api/lab/facets":
                f = _mk_filter(a)
                # 来源是 V-Log 仓库时，分面必须跟着换，否则右侧数字是 LUMIX Lab 的，
                # 和列表里的条目对不上。
                src = a.get("src", "")
                if src == "gh" or src.startswith("gh:"):
                    rows = _gh_rows(src)
                    sc: dict[str, int] = {}
                    for r in rows:
                        s0 = str(r.get("style") or "").strip()
                        if s0:
                            sc[s0] = sc.get(s0, 0) + 1
                    styles = [{"name": k, "n": v}
                              for k, v in sorted(sc.items(), key=lambda x: -x[1])]
                    return self._json({"ok": True, "genres": [], "styles": styles,
                                       "countries": [], "total": len(rows),
                                       "enriched": len(rows)})
                # 「全部」必须是三个来源之和。原来只数 catalog（LUMIX Lab 本地库），
                # 所以加了松影和 V-Log 仓库之后仍然显示 210，看着像写死的数。
                if src in ("", "all"):
                    rows = _all_source_rows()
                    gcounts = _facet_counts(rows, f, "genre")
                    genres = [{"name": k, "n": v, "label": GENRE_LABEL.get(k, k)}
                              for k, v in sorted(gcounts.items(), key=lambda x: -x[1])]
                    if not genres:           # 首次同步前库里还没有数据
                        genres = [{"name": k, "label": v, "n": 0}
                                  for k, v in GENRE_LABEL.items()]
                    styles = [{"name": k, "n": v}
                              for k, v in sorted(_facet_counts(rows, f, "style").items(),
                                                 key=lambda x: -x[1])]
                    countries = [{"name": k, "n": v}
                                 for k, v in sorted(_facet_counts(rows, f, "country").items(),
                                                    key=lambda x: -x[1])]
                    return self._json({"ok": True, "genres": genres, "styles": styles,
                                       "countries": countries,
                                       "total": sum(1 for r in rows if _row_hit(r, f)),
                                       "enriched": catalog.enriched_count()})
                # 松影条目本身没有题材/格调/国家字段，分面只能给总数，不能拿 Lab 的数顶上
                if src == "sy" or src.startswith("sy:"):
                    try:
                        sy_rows = X.sy_items()
                    except Exception:
                        sy_rows = []
                    if src.startswith("sy:") and len(src) > 3:
                        sy_rows = [r for r in sy_rows if r.get("cat") == src[3:]]
                    return self._json({"ok": True, "genres": [], "styles": [],
                                       "countries": [], "total": len(sy_rows),
                                       "enriched": 0})
                # 题材不写死：以本地库实际出现的 genre_code 为准；已知值给中文标签，
                # 出现新值就直接显示原始 code，不至于因为字典没更新就消失。
                gcounts = catalog.facet_counts(f, "genre")
                genres = [{"name": k, "n": v, "label": GENRE_LABEL.get(k, k)}
                          for k, v in sorted(gcounts.items(), key=lambda x: -x[1])]
                if not genres:               # 首次同步前库里还没有数据
                    genres = [{"name": k, "label": v, "n": 0}
                              for k, v in GENRE_LABEL.items()]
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
                src = a.get("src", "")
                # 「来源」筛选：gh = V-Log 仓库（在线实时拉取）；lab = LUMIX Lab；
                # sy / sy:栏目 = 松影；空 / all = lab + 松影 + 仓库
                if src == "gh" or src.startswith("gh:"):
                    rows = _gh_apply(_gh_rows(src), f)
                    if a.get("sort") == "name":
                        rows.sort(key=lambda r: (r.get("title") or "").lower())
                    else:                        # 仓库无下载量，按作者 + 标题稳定排序
                        rows.sort(key=lambda r: (r.get("creator_name") or "",
                                                 (r.get("title") or "").lower()))
                    hit = len(rows)
                    if f.limit:
                        rows = rows[:f.limit]
                    # pending：索引还没抓到过，前端要提示「正在拉取」并自动重试
                    try:
                        pending = X.gh_pending()
                    except Exception:
                        pending = False
                    return self._json({"ok": True, "total": hit, "rows": rows,
                                       "pending": pending})
                rows = catalog.query(f)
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
                    else:                       # "" / all → lab + 松影 + V-Log 仓库
                        rows = rows + sy
                        try:
                            rows = rows + X.gh_items()
                        except Exception:
                            pass
                    name_sort = a.get("sort") == "name"
                    rows.sort(key=(lambda r: (r.get("title") or "").lower())
                              if name_sort else (lambda r: r.get("downloads") or 0),
                              reverse=not name_sort)
                return self._json({"ok": True, "total": len(rows), "rows": rows})

            if u.path == "/api/lab/ranking":
                f = _mk_filter(a)
                rows = catalog.ranking_by(int(a.get("limit", 200)), f)
                return self._json({"ok": True, "rows": rows})

            if u.path == "/api/lab/random":
                return self._json({"ok": True,
                                   "rows": catalog.random_rows(int(a.get("n", 8)))})

            if u.path == "/api/lab/recent":
                return self._json({"ok": True,
                                   "rows": catalog.recent_rows(int(a.get("n", 8)))})

            if u.path == "/api/lab/creators":
                # 来源是 V-Log 仓库时，作者榜按仓库目录聚合，不能混用 LUMIX Lab 的作者
                _csrc = a.get("src", "")
                if _csrc == "gh" or _csrc.startswith("gh:"):
                    _rows = _gh_rows(_csrc)
                    _agg: dict[str, dict] = {}
                    for _r in _rows:
                        _k = str(_r.get("creator_code") or "")
                        _it = _agg.get(_k)
                        if _it is None:
                            _it = {"code": _k, "name": _r.get("creator_name") or "",
                                   "count": 0, "downloads": 0, "icon": ""}
                            _agg[_k] = _it
                        _it["count"] += 1
                    _out = sorted(_agg.values(), key=lambda c: -c["count"])
                    return self._json({"ok": True, "rows": _out[:int(a.get("limit", 50))]})
                # 作者头像懒回填：本地库里有作者还缺头像时，向官方拉一次全量作者表（10 分钟内最多一次）
                _fill_creator_icons()
                f = _mk_filter(a)
                crs = catalog.top_creators(int(a.get("limit", 50)), 1, f)
                return self._json({"ok": True, "rows": [
                    {"code": c.code, "name": c.name, "count": c.count,
                     "downloads": c.downloads, "icon": c.icon} for c in crs]})

            if u.path == "/api/lab/install":
                return self._json(install_to_sd(code=(a.get("code") or "").strip(),
                                                cube=(a.get("cube") or "").strip()))

            if u.path == "/api/lab/fav":
                code = (a.get("code") or "").strip()
                if not code:
                    return self._json({"ok": False, "err": "缺少 LUT 编号"})
                on = catalog.fav_toggle(code)
                return self._json({"ok": True, "on": on, "codes": sorted(catalog.fav_codes())})

            if u.path == "/api/lab/favs":
                return self._json({"ok": True, "rows": catalog.fav_rows(),
                                   "codes": sorted(catalog.fav_codes())})

            if u.path == "/api/lab/style_stats":
                # 三个来源一起算：仓库 86 条都是 VLOG，不并进来就永远显示 95
                st: dict[str, list[int]] = {}
                for r in _all_source_rows():
                    k = str(r.get("style") or "").strip().upper()
                    if not k:
                        continue
                    c, d = st.get(k, [0, 0])
                    st[k] = [c + 1, d + int(r.get("downloads") or 0)]
                return self._json({"ok": True, "rows": st,
                                   "enriched": catalog.enriched_count()})

            if u.path == "/api/lab/countries_stats":
                return self._json({"ok": True, "rows": catalog.country_counts()})

            if u.path == "/api/lab/syncstate":
                st = lab.sync_state()
                # 目录同步完会紧接着补格调，两个状态一起返回，前端才能连贯显示进度
                st["enrich"] = lab.enrich_state()
                return self._json({"ok": True, **st})

            if u.path == "/api/lab/enrichstate":
                return self._json({"ok": True, **lab.enrich_state()})

            if u.path == "/api/lab/sync":
                if lab.sync_state()["running"]:
                    return self._json({"ok": True, "msg": "已在同步中", **lab.sync_state()})
                # 同步索引时顺手把 V-Log 仓库索引也刷一遍（后台线程，不拖慢返回）
                try:
                    threading.Thread(target=X.gh_items, kwargs={"block": True},
                                     daemon=True).start()
                except Exception:
                    pass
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
                with _DL_LOCK:
                    info = import_from_lab(a["code"], a.get("creator_name", ""),
                                           a.get("creator_code", ""), a.get("mode", ""))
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
    if os.environ.get("LUMIX_SKIP_AUTOSYNC") != "1":
        threading.Thread(target=_auto_sync_start, daemon=True).start()
    threading.Thread(target=_sync_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"LISTEN {srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

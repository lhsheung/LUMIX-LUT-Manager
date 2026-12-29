# -*- coding: utf-8 -*-
"""跨平台辅助层（macOS 分支集中在这里，Windows 现有逻辑仍留在各原函数内不动）。

设计原则：
- 只有非 Windows 分支或「资源路径兜底查找」会调用这里的函数，绝不改变 Windows 行为。
- 所有外部目录（挂载根、数据目录、文件选择结果）都支持环境变量注入，方便在 GitHub
  Actions 的 Mac runner 上做隔离的自动化测试，不碰真实用户数据与真实 SD 卡。
"""
from __future__ import annotations

import json
import locale
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IS_WIN = (os.name == "nt")
IS_MAC = (sys.platform == "darwin")


def data_dir() -> Path:
    """应用持久数据目录（设置、索引缓存、备份、单实例锁都放在这里）。"""
    override = os.environ.get("LUMIX_DATA_DIR", "").strip()
    if override:
        base = Path(override)
    elif IS_MAC:
        base = Path.home() / "Library" / "Application Support" / "LuminolAssistant"
    else:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LuminolAssistant"
    base.mkdir(parents=True, exist_ok=True)
    return base


def bundle_roots() -> list[Path]:
    """PyInstaller 打包后可能放数据的根目录列表（兼容 macOS .app 结构）。"""
    roots: list[Path] = []
    mei = getattr(sys, "_MEIPASS", "")
    if mei:
        roots.append(Path(mei))
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        roots.append(exe.parent)
        # .app/Contents/MacOS/<bin> → Contents/Resources 与 Contents/Frameworks
        contents = exe.parent.parent
        if contents.name == "Contents":
            roots.append(contents / "Resources")
            roots.append(contents / "Frameworks")
    here = Path(__file__).resolve().parent
    roots.append(here.parent)      # 开发态项目根
    roots.append(here)             # 开发态 src 目录
    out: list[Path] = []
    seen: set[str] = set()
    for r in roots:
        k = str(r)
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def find_bake_s5l() -> Path | None:
    rel = Path("luminol-build") / "Luminol" / "tools" / "bake_s5l.py"
    for r in bundle_roots():
        for p in (r / rel, r / "tools" / "bake_s5l.py", r / "bake_s5l.py"):
            if p.is_file():
                return p
    return None


def find_luminol_repo(default_repo: Path) -> Path:
    for r in bundle_roots():
        p = r / "luminol-build" / "Luminol"
        if (p / "tools").is_dir() or (p / "tools" / "bake_s5l.py").is_file():
            return p
    return default_repo


def find_web_dir(default_web: Path) -> Path:
    cands = [default_web] + [r / "web" for r in bundle_roots()]
    for c in cands:
        if (c / "app.html").is_file():
            return c
    return default_web


def find_seed_catalog() -> Path | None:
    for r in bundle_roots():
        p = r / "cache" / "catalog.db"
        if p.is_file():
            return p
    return None


# ────────────────────────────── macOS 挂载卷（SD 卡）扫描
_MAC_SYSTEM_VOLUME_NAMES = {
    "macintosh hd", "data", "recovery", "preboot", "vm", "update",
    "system", "containers", "macintosh hd - data", "macintosh hd - data - data",
}


def mac_list_volumes(volumes_root: str | None = None) -> list[dict]:
    """扫描 /Volumes（或测试指定的根目录），返回与 list_drives 相同的字段结构。

    type=2 对应可移动外置卷（_drive_rows 用 type == 2 判断 removable），type=3 为其他卷。
    """
    root_dir = Path(volumes_root or os.environ.get("LUMIX_VOLUMES_DIR") or "/Volumes")
    custom_root = bool(volumes_root or os.environ.get("LUMIX_VOLUMES_DIR"))
    out: list[dict] = []
    try:
        entries = sorted(root_dir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return out

    for p in entries:
        if p.name.startswith(".") or p.name.lower() in _MAC_SYSTEM_VOLUME_NAMES:
            continue
        # 跳过指向系统根 "/" 的符号链接（如某些挂载方式下的卷别名）
        try:
            rp = p.resolve()
        except OSError:
            continue
        if not custom_root and str(rp) == "/":
            continue
        try:
            ready = p.is_dir()
        except OSError:
            ready = False
        if not ready:
            continue

        removable = True
        if not custom_root and shutil.which("diskutil"):
            try:
                cp = subprocess.run(
                    ["diskutil", "info", "-plist", str(p)],
                    capture_output=True, timeout=4,
                )
                if cp.returncode == 0 and cp.stdout:
                    info = plistlib.loads(cp.stdout)
                    is_removable = bool(info.get("RemovableMedia"))
                    is_external = bool(info.get("External")) or \
                        str(info.get("DeviceLocation", "")).lower() == "external"
                    is_internal = str(info.get("DeviceLocation", "")).lower() == "internal"
                    removable = is_removable or is_external or (not is_internal)
            except Exception:
                removable = True

        try:
            usage = shutil.disk_usage(str(p))
            gb = round(usage.free / (1024 ** 3), 1)
        except OSError:
            gb = 0.0
        out.append({"root": str(p), "type": 2 if removable else 3,
                    "label": p.name, "free": gb})
    return out


# ────────────────────────────── macOS 原生对话框（NSOpenPanel via JXA）
def _jxa_panel(is_dir: bool, initial: str, title: str, prompt: str) -> list[str]:
    script = f"""
ObjC.import('AppKit');
var panel = $.NSOpenPanel.openPanel;
panel.setCanChooseDirectories({'true' if is_dir else 'false'});
panel.setCanChooseFiles({'false' if is_dir else 'true'});
panel.setAllowsMultipleSelection({'false' if is_dir else 'true'});
panel.setCanCreateDirectories(true);
panel.setTitle({json.dumps(title)});
panel.setPrompt({json.dumps(prompt)});
var initPath = {json.dumps(initial or "")};
if (initPath.length > 0) {{
    var u = $.NSURL.fileURLWithPath(initPath);
    if (u) {{ panel.setDirectoryURL(u); }}
}}
var result = [];
if (panel.runModal() === $.NSModalResponseOK) {{
    var urls = panel.URLs;
    for (var i = 0; i < urls.count; i++) {{
        result.push(ObjC.unwrap(urls.objectAtIndex(i).path));
    }}
}}
result.join('\\n');
"""
    cp = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
    )
    if cp.returncode != 0:
        return []
    return [x.strip() for x in cp.stdout.splitlines() if x.strip()]


def mac_pick_dir(initial: str = "") -> str:
    fake = os.environ.get("LUMIX_FAKE_PICK", "").strip()
    if fake:
        try:
            arr = json.loads(fake)
            return str(arr[0]) if arr else ""
        except Exception:
            return ""
    got = _jxa_panel(True, initial, "选择 LUT 文件夹", "选择")
    return got[0] if got else ""


def mac_pick_files(initial: str = "") -> list[str]:
    fake = os.environ.get("LUMIX_FAKE_PICK", "").strip()
    if fake:
        try:
            return [str(x) for x in json.loads(fake)]
        except Exception:
            return []
    return _jxa_panel(False, initial, "选择 .cube / .vlt（可多选）", "打开")


# ────────────────────────────── 其他系统小功能
def open_path(p: Path | str, reveal: bool = False) -> None:
    if IS_MAC:
        cmd = ["open", "-R", str(p)] if reveal else ["open", str(p)]
        subprocess.Popen(cmd)
    elif IS_WIN:
        if reveal:
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(p))              # noqa: S606


def open_url(url: str) -> None:
    if IS_MAC:
        subprocess.Popen(["open", url])
    elif IS_WIN:
        os.startfile(url)                     # noqa: S606


def mac_set_clipboard(text: str) -> None:
    if shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=(text or "").encode("utf-8"), timeout=5)


def mac_alert(title: str, message: str) -> None:
    msg = (message or "").replace('"', '\\"').replace("\n", "\\n")
    t = (title or "").replace('"', '\\"')
    try:
        subprocess.run(
            ["osascript", "-e",
             f'display dialog "{msg}" with title "{t}" buttons {{"OK"}} default button "OK"'],
            timeout=30, capture_output=True,
        )
    except Exception:
        pass


def mac_system_lang() -> str:
    loc = ""
    try:
        cp = subprocess.run(["defaults", "read", "-g", "AppleLocale"],
                            capture_output=True, text=True, timeout=5)
        if cp.returncode == 0:
            loc = cp.stdout.strip()
    except Exception:
        pass
    if not loc:
        try:
            loc = locale.getpreferredlanguage(False) or ""
        except Exception:
            loc = ""
    loc = loc.replace("-", "_")
    parts = loc.split("_")
    lang = parts[0].lower() if parts else ""
    region = ""
    for p in parts[1:]:
        if len(p) == 2 and p.isalpha() and p.isupper():
            region = p
            break
    if lang == "zh":
        if region == "TW":
            return "zh-TW"
        if region in ("HK", "MO"):
            return "yue"
        return "zh-CN"
    if lang == "ja":
        return "ja"
    return "en"

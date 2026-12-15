#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""松影俱乐部专题 + 下载记录 / 设置 / 搜索（全部走 catalog 本地库）。

25 周年专栏不是静态清单：条目挂在四个栏目页（lcid 113/32/33/34），
zip 直链会过期（403），所以每次下载都现抓当前页面拿链接，并带 Referer（OSS 防盗链）。
页面结构（2026-10-18 实测）见 Songying.java 同源说明。
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import quote

import catalog
import lab

SITE = "https://www.panasonicshuma.cn"
CATS = [("25周年专属", "113"), ("人像", "32"), ("户外", "33"), ("室内", "34")]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"

HERE = Path(__file__).resolve().parent
CACHE = catalog.CACHE_DIR
SETTINGS = catalog.settings_path()          # 固定位置，不随缓存目录变动
LUT_OUT = Path.home() / "Downloads" / "LUMIX_LUT"      # 默认值，实际以 settings.download_dir 为准

RE_ZIP = re.compile(r'href="(https://oss\.panasonicshuma\.cn/[^"]+\.zip)"')
RE_ITEM = re.compile(r"<li[^>]*data-small=\"([^\"]+)\"[^>]*>(.*?)</li>", re.S | re.I)
RE_H2 = re.compile(r"<h2[^>]*>(.*?)</h2>", re.S | re.I)
RE_BG = re.compile(r"background-image:\s*url\('([^']+)'\)", re.I)
RE_TAG = re.compile(r"<[^>]+>")


def _get(url: str, referer: str = "") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    if referer:
        req.add_header("Referer", referer)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def cat_url(cat: str) -> str:
    for name, lcid in CATS:
        if name == cat:
            return f"{SITE}/RealtimeLUTLibrary/list.aspx?lcid={lcid}"
    return f"{SITE}/RealtimeLUTLibrary/list.aspx?lcid=113"


def songying_list(cat: str = "25周年专属") -> list[dict]:
    page = cat_url(cat)
    html = _get(page).decode("utf-8", "replace")
    out = []
    for m in RE_ITEM.finditer(html):
        small, block = m.group(1), m.group(2)
        z = RE_ZIP.search(block)
        if not z:
            continue
        h2 = RE_H2.search(block)
        title = RE_TAG.sub("", h2.group(1)).strip() if h2 else ""
        bg = RE_BG.search(block)
        prev = bg.group(1) if bg else small
        if prev.startswith("/"):
            prev = SITE + prev
        prev = quote(prev, safe=":/?&=%#")
        zurl = quote(z.group(1), safe=":/?&=%#")
        out.append({"cat": cat, "title": re.sub(r"^by\s*", "", title).strip() or Path(small).stem,
                    "preview": prev, "zip": zurl, "page": page})
    return out


def songying_fetch(cat: str, preview: str) -> tuple[list[tuple[str, bytes]], str]:
    page = cat_url(cat)
    html = _get(page).decode("utf-8", "replace")
    name = preview.split("/")[-1]
    at = html.find(name)
    if at < 0:
        raise RuntimeError("专题页里没找到这条（页面可能改版）")
    start = html.rfind("<li", 0, at)
    end = html.find("</li>", at)
    if start < 0 or end < 0:
        raise RuntimeError("页面结构变了（找不到条目块）")
    m = RE_ZIP.search(html[start:end])
    if not m:
        raise RuntimeError("条目块里没有 zip 链接")
    raw = _get(m.group(1), referer=page)
    files: list[tuple[str, bytes]] = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for n in z.namelist():
            if n.lower().endswith((".cube", ".vlt")) and not n.endswith("/"):
                if _is_mac_junk(n):
                    continue
                files.append((n.split("/")[-1], z.read(n)))
    if not files:
        raise RuntimeError(f"包里没有 LUT 文件（{z.namelist()[:5]}）")
    return files, m.group(1)


def _is_mac_junk(name: str) -> bool:
    n = name.replace("\\", "/")
    if n.startswith("__MACOSX/") or "/__MACOSX/" in n:
        return True
    return n.rsplit("/", 1)[-1].startswith("._")


# ────────────────────────────── 下载记录（照搬 DlSql：存 catalog.dl 表）
def downloads() -> list[dict]:
    return [{"code": d.code, "cube_name": d.cubeName, "bytes": d.bytes,
             "uri": d.uri, "display_path": d.displayPath, "saved_at": d.savedAt,
             "title": d.title, "creator_name": d.creatorName}
            for d in catalog.list_downloads()]


def record_download(rec: dict) -> None:
    l = {"code": rec.get("code", ""), "title": rec.get("title", ""),
         "creator_name": rec.get("creator_name", "")}
    catalog.record_download(l, rec.get("cube_name", ""), int(rec.get("bytes") or 0),
                            rec.get("uri", ""), rec.get("display_path", ""),
                            str(rec.get("machine_name") or ""))


def delete_download(code: str, remove_file: bool = False) -> bool:
    for d in catalog.list_downloads():
        if d.code == code:
            if remove_file and d.displayPath:
                try:
                    Path(d.displayPath).unlink()
                except OSError:
                    return False
            catalog.remove_download(code)
            return True
    return False


# ────────────────────────────── 设置（照搬 Prefs：open/1d/3d/5d/1w/manual，默认 1d）
FREQ_KEYS = ["open", "1d", "3d", "5d", "1w", "manual"]
DAY = 24 * 3600


def _load(p: Path, default):
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _save(p: Path, obj) -> None:
    CACHE.mkdir(exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


SETTING_KEYS = ("auto_update", "cache_samples", "last_sync", "detail_lang",
                "ui_lang",
                "download_dir", "cache_dir", "download_mode", "target_dir",
                "checked_at", "skip_version", "win_w", "win_h", "style_order",
                "download_autosort", "lut_dir", "lut_dir_history")

LUT_DIR_HISTORY_MAX = 5
# 默认目录记忆：DaVinci Resolve 的 LUT 目录，始终保留在「LUT 目录」下拉里
DEFAULT_LUT_DIR_HISTORY = (r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\LUT",)


def _merge_lut_history(hist) -> list[str]:
    """最近目录（新的在前）+ 内置默认目录，去重后不超过 LUT_DIR_HISTORY_MAX。

    默认目录始终保留；最近目录超限时裁掉最旧的，不会把默认项挤出去。
    """
    src = hist if isinstance(hist, list) else []
    out: list[str] = []
    seen: set[str] = set()
    for x in list(src) + list(DEFAULT_LUT_DIR_HISTORY):
        p = str(x or "").strip()
        if not p:
            continue
        k = os.path.normcase(os.path.normpath(p))
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    if len(out) > LUT_DIR_HISTORY_MAX:
        dkeys = {os.path.normcase(os.path.normpath(x)) for x in DEFAULT_LUT_DIR_HISTORY}
        defaults = [p for p in out if os.path.normcase(os.path.normpath(p)) in dkeys]
        others = [p for p in out if os.path.normcase(os.path.normpath(p)) not in dkeys]
        out = others[:max(0, LUT_DIR_HISTORY_MAX - len(defaults))] + defaults
    return out

# 「格调排列」的出厂顺序（用户 2026-12-08 定稿）：常用机内格调在前，
# 其余按字母/习惯补在后面。19 项 = STYLE_NAMES 的全部 code。
DEFAULT_STYLE_ORDER = (
    "STD", "VLOG", "NAT", "VIVD", "709L", "LCLASN", "LAND", "CNED2", "CNEV2",
    "CINEV", "FLAT", "LMONOD", "LEICAMONO", "LMONO", "LMONOS", "MONO",
    "MYSTYLE", "PORT", "REALTIMELUT",
)


def settings() -> dict:
    s = _load(SETTINGS, {})
    s.setdefault("auto_update", "1d")          # 默认「每 1 天」，与原项目一致
    s.setdefault("cache_samples", True)         # 默认开（原项目 Prefs.cacheSamples 默认 true）
    s.setdefault("last_sync", 0)
    s.setdefault("detail_lang", "")
    s.setdefault("ui_lang", "system")     # 界面语言：system=跟随系统，或 server.UI_LANGS 之一
    s.setdefault("download_dir", str(LUT_OUT))  # .cube 落盘目录
    s.setdefault("cache_dir", str(CACHE))       # 索引库与缩略图缓存目录
    s.setdefault("download_mode", "")           # ""=还没选过，sd=转换后写入卡，folder=只存文件夹
    s.setdefault("target_dir", "")              # SD 卡根目录
    s.setdefault("checked_at", 0)               # 上次检查更新的时间
    s.setdefault("skip_version", "")            # 用户选择跳过的版本
    # 格调排列：没设过 / 被清空时用出厂顺序（不是按字母，按常用度）
    if not s.get("style_order"):
        s["style_order"] = list(DEFAULT_STYLE_ORDER)
    s.setdefault("download_autosort", False)    # 下载后是否按格调排列，默认关
    s.setdefault("lut_dir", "")                 # 手动指定的 LUT 目录，重启后恢复
    # 最近用过的 LUT 目录（最多 5 条），内置 DaVinci Resolve LUT 目录作默认项
    s["lut_dir_history"] = _merge_lut_history(s.get("lut_dir_history"))
    return s


def remember_lut_dir(path: str) -> list[str]:
    """记一条最近使用的 LUT 目录（去重、最近的在前、最多 5 条，默认目录始终保留）。"""
    p = str(path or "").strip()
    if not p:
        return settings().get("lut_dir_history") or []
    hist = [x for x in (settings().get("lut_dir_history") or []) if x and x != p]
    hist.insert(0, p)
    hist = _merge_lut_history(hist)
    save_settings(lut_dir_history=hist, lut_dir=p)
    return hist


def save_settings(**kw) -> dict:
    s = settings()
    for k, v in kw.items():
        if k in SETTING_KEYS:
            s[k] = v
    _save(SETTINGS, s)
    return s


def lut_out() -> Path:
    """下载目录：跟随设置，设置里的路径不可用时回退到默认目录。"""
    p = Path(str(settings().get("download_dir") or LUT_OUT))
    try:
        p.mkdir(parents=True, exist_ok=True)
        return p
    except OSError:
        LUT_OUT.mkdir(parents=True, exist_ok=True)
        return LUT_OUT


def _interval_ms(key: str) -> float:
    return {"1d": DAY, "3d": 3 * DAY, "5d": 5 * DAY, "1w": 7 * DAY}.get(key, 0.0)


def auto_sync_gap() -> float:
    """运行期定时同步的间隔（秒）。0 表示不按时间间隔
    （「手动」不同步；「每次打开」由启动时那一次负责）。"""
    return _interval_ms(settings().get("auto_update", "1d"))


def should_auto_sync(session_synced: bool = False) -> bool:
    s = settings()
    f = s.get("auto_update", "1d")
    if f == "manual":
        return False
    if session_synced:
        return False
    last = float(s.get("last_sync") or 0)
    if last == 0:
        return True
    if f == "open":
        return True
    return (time.time() - last) >= _interval_ms(f)


def last_sync_text() -> str:
    t = float(settings().get("last_sync") or 0)
    if t == 0:
        return "从未同步"
    return time.strftime("%m-%d %H:%M", time.localtime(t))


# ────────────────────────────── 搜索（照搬 LutSql / SearchActivity）
def hotwords(n: int = 12) -> list[dict]:
    rows = catalog.ranking(n, "")
    out, seen = [], set()
    for r in rows:
        t = (r.get("title") or "").strip()
        if not t or t.lower() in seen:
            continue
        seen.add(t.lower())
        label = t[:14] + "…" if len(t) > 14 else t
        out.append({"word": t, "label": label, "downloads": r.get("downloads") or 0})
    return out


def suggest(kw: str, n: int = 8) -> list[dict]:
    rows = catalog.suggest(kw, n)
    return [{"code": r["code"], "title": r.get("title", ""), "creator": r.get("creator_name", "")}
            for r in rows]


def search(kw: str) -> dict:
    f = catalog.Filter()
    f.keyword = kw
    g = catalog.search_grouped(f, 15)
    return {"title_hits": g.byName, "desc_hits": g.byDesc, "total": g.total()}


# ────────────────────────────── 松影四栏目（作为独立来源，供「25 周年专栏」页用）
SY_INDEX = CACHE / "sy_index.json"


SY_TTL = 6 * 3600              # 缓存多久算「旧」，旧的也先拿来用，再后台刷新
_sy_refreshing = [False]       # 后台刷新节流：同一时刻只跑一个


def _sy_read_cache() -> tuple[list[dict], float]:
    """只读盘上缓存，立刻返回（可能是旧的，甚至为空）。绝不联网。"""
    if SY_INDEX.is_file():
        try:
            data = json.loads(SY_INDEX.read_text(encoding="utf-8"))
            return data.get("items", []), float(data.get("ts", 0))
        except Exception:
            pass
    return [], 0.0


def _sy_fetch_and_write() -> list[dict]:
    """真正去松影四个栏目页抓一遍并写盘（慢：串行抓 4 页）。

    某一页抓失败或抓空时保留该栏目的旧数据 —— 否则一次网络抖动就会把
    61 条写成 47 条，统计数字忽大忽小，看起来像「数据不更新」。
    """
    old, _ts = _sy_read_cache()
    kept = {cat: [r for r in old if r.get("cat") == cat] for cat, _lcid in CATS}
    out = []
    for cat, _lcid in CATS:
        got = []
        try:
            for it in songying_list(cat):
                raw = it["title"].strip()
                parts = raw.split()
                creator = parts[0] if parts else ""
                title = raw[len(creator):].strip() or raw
                got.append({
                    "code": "sy:" + cat + ":" + it["preview"].split("/")[-1],
                    "title": title[:40], "creator_name": creator,
                    "creator_code": "sy:" + cat, "genre": "", "style": "", "country": "",
                    "downloads": 0, "thumb": quote(it["preview"], safe=":/?&=%#"),
                    "thumb_before": "", "overview": "", "kind": "sy", "cat": cat,
                    "preview": it["preview"],
                })
        except Exception:
            got = []
        out.extend(got if got else kept.get(cat, []))
    if out:                     # 一个都没抓到就别覆盖旧缓存
        CACHE.mkdir(exist_ok=True)
        SY_INDEX.write_text(json.dumps({"ts": time.time(), "items": out}, ensure_ascii=False),
                            encoding="utf-8")
    return out


def _sy_refresh_bg() -> None:
    """后台线程抓取；跑着就不再重复起。完成后自动落盘，下次查询自动变新。"""
    if _sy_refreshing[0]:
        return
    _sy_refreshing[0] = True
    try:
        _sy_fetch_and_write()
    except Exception:
        pass
    finally:
        _sy_refreshing[0] = False


def sy_items(force: bool = False, block: bool = False) -> list[dict]:
    """松影列表：有旧先用旧（立即返回），新的丢后台慢慢抓。

    force=True 或 block=True 时才同步抓取（会阻塞，仅限特别需要最新结果的场景）。
    默认走「缓存优先 + 后台刷新」，请求线程绝不因松影站点慢而卡住。
    """
    items, ts = _sy_read_cache()
    fresh = ts and (time.time() - ts) < SY_TTL
    if block or force:
        return _sy_fetch_and_write()
    # 缓存缺失或已过期：先返回旧数据（可能为空），再起后台线程刷新
    if not fresh:
        threading.Thread(target=_sy_refresh_bg, daemon=True).start()
    return items


# ────────────────────────────── V-Log LUT 仓库（GitHub，在线实时拉取）
# 用户指定的第三方仓库：不预载进安装包，运行时按需从 GitHub 拉目录树与文件。
GH_REPO = "changyun233/Lumix-V-log-LUTs"
GH_BRANCH = "main"
GH_API = f"https://api.github.com/repos/{GH_REPO}"
GH_RAW = f"https://raw.githubusercontent.com/{GH_REPO}/{GH_BRANCH}"
GH_CDN = f"https://cdn.jsdelivr.net/gh/{GH_REPO}@{GH_BRANCH}"
GH_PAGE = f"https://github.com/{GH_REPO}"
GH_INDEX = CACHE / "gh_index.json"
GH_INDEX_VER = 2               # 去重规则改了就 +1：旧索引自动被视为过期，后台重抓
GH_TTL = 6 * 3600              # 与松影一致：缓存 6 小时算「旧」，旧的也先用，新的后台抓
# 这些目录里的 LUT 和 LUMIX Lab 官方条目重复（同名同款），拉了也是重复项，直接跳过
GH_SKIP_AUTHOR_PREFIX = ("lumix_color_lab",)
# 这些目录只是把别处已有的 LUT 再放一份（纯重复集合，仓库 README 里也不单列）：
# 同一 stem 若在作者目录已存在、或已被跳过目录收录，就不再单独出一条。
GH_DEDUPE_DIRS = ("recommended",)


def _gh_skip_author(author: str) -> bool:
    a = (author or "").strip().lower()
    return any(a.startswith(p) for p in GH_SKIP_AUTHOR_PREFIX)


def _gh_stem_key(s: str) -> str:
    """同名判定用：忽略大小写、空格、下划线与连字符。"""
    return re.sub(r"[^0-9a-z]+", "", str(s or "").lower())
_gh_refreshing = [False]

# 作者目录 → 展示名；未列出的原样保留（下划线换空格）
GH_AUTHORS = {
    "booz_kodak5219": "booz · Kodak 5219",
    "changyun_kodaklike": "changyun · 柯达",
    "changyun_leica_like": "changyun · 徕卡",
    "changyun_origin": "changyun · 原色",
    "hamburger_filmlike": "hamburger · 胶片",
    "lucashu_filmlike": "lucashu · 胶片",
    "lumix_color_lab_A": "LUMIX Color Lab A",
    "lumix_color_lab_B": "LUMIX Color Lab B",
    "lumix_color_lab_C": "LUMIX Color Lab C",
    "unknown_author": "未署名",
    "unknown_leica_like": "未署名 · 徕卡",
    "varicam_official": "VariCam 官方",
    "varicam_official_vlogto709": "VariCam V-Log → 709",
    "recommended": "推荐 · Recommended",
}


def _gh_variants(s: str) -> list[str]:
    out = [s, s.replace(" ", "_"),
           re.sub(r"_17$", "_33", s), re.sub(r"_33$", "_17", s)]
    return list(dict.fromkeys(out))


def _gh_find_img(author: str, stem: str, imgs: set) -> str:
    """参考图：img/<author>/vlog_<stem>.jpg；兼容空格/17-33 变体与 recommended/img。"""
    for v in _gh_variants(stem):
        for c in (f"img/{author}/vlog_{v}.jpg", f"img/{author}/{v}.jpg",
                  f"img/{author}/vlog_{v}.png",
                  f"recommended/img/vlog_{v}.jpg", f"img/recommended/vlog_{v}.jpg"):
            if c in imgs:
                return c
    return ""


def _gh_fetch_and_write() -> list[dict]:
    """拉 GitHub 目录树 → 生成条目（同名优先 cube，其次 vlt）→ 写缓存。"""
    req = urllib.request.Request(
        f"{GH_API}/git/trees/{GH_BRANCH}?recursive=1",
        headers={"User-Agent": "LUMIX-LUT-Manager",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        tree = json.loads(r.read().decode("utf-8"))
    if "tree" not in tree:
        return []
    paths = [x["path"] for x in tree["tree"] if x.get("type") == "blob"]
    imgs = {p for p in paths if p.lower().endswith((".jpg", ".png"))}
    groups: dict = {}
    rec_files: list = []         # recommended/ 的候选，稍后按同名过滤
    taken: set = set()           # 已有条目的 stem（含被跳过目录），用于跨目录去重
    for p in paths:
        low = p.lower()
        if not low.endswith((".cube", ".vlt")):
            continue
        parts = p.split("/")
        if parts[0] == "luts" and len(parts) >= 3:
            author = parts[1]
        elif parts[0] == "recommended":
            author = "recommended"
        else:
            continue
        stem = parts[-1].rsplit(".", 1)[0]
        if _gh_skip_author(author):
            # 被跳过的目录也要占位：它的 stem 若出现在 recommended/，同样算重复
            taken.add(_gh_stem_key(stem))
            continue
        if author in GH_DEDUPE_DIRS:
            rec_files.append((author, stem, low.rsplit(".", 1)[1], p))
            continue
        groups.setdefault((author, stem), {})[low.rsplit(".", 1)[1]] = p
        taken.add(_gh_stem_key(stem))
    # 第二遍：重复集合目录里的条目，只要同名已在别处出现就丢弃
    for author, stem, ext, p in rec_files:
        if _gh_stem_key(stem) in taken:
            continue
        groups.setdefault((author, stem), {})[ext] = p
        taken.add(_gh_stem_key(stem))
    out = []
    for (author, stem), files in sorted(groups.items()):
        ext = "cube" if "cube" in files else "vlt"
        rel = files[ext]
        img = _gh_find_img(author, stem, imgs)
        out.append({
            "code": f"gh:{author}:{stem}",
            "title": stem,
            "creator_name": GH_AUTHORS.get(author, author.replace("_", " ")),
            "creator_code": f"gh:{author}",
            "genre": "", "style": "VLOG", "country": "",
            "downloads": 0,
            "thumb": f"{GH_CDN}/{quote(img, safe='/')}" if img else "",
            "thumb_before": "",
            "overview": f"来自 {GH_REPO} 仓库，V-Log 输入；文件名 {stem}。",
            "kind": "gh",
            "gh_author": author,
            "gh_file": rel,
            "gh_ext": ext,
            "gh_img": img,
        })
    if out:                      # 一个都没抓到就别覆盖旧缓存
        CACHE.mkdir(exist_ok=True)
        GH_INDEX.write_text(json.dumps({"v": GH_INDEX_VER, "ts": time.time(), "items": out},
                                       ensure_ascii=False),
                            encoding="utf-8")
    return out


def _gh_clean(rows: list[dict]) -> list[dict]:
    """读缓存时也做一遍去重：旧索引里可能留着重复集合目录的条目。"""
    primary = {_gh_stem_key(r.get("title"))
               for r in rows if (r.get("gh_author") or "") not in GH_DEDUPE_DIRS}
    return [r for r in rows
            if (r.get("gh_author") or "") not in GH_DEDUPE_DIRS
            or _gh_stem_key(r.get("title")) not in primary]


def _gh_read_cache() -> tuple[list[dict], float]:
    """读索引；版本号对不上就当作过期（ts=0），让后台按新规则重抓。"""
    if GH_INDEX.is_file():
        try:
            data = json.loads(GH_INDEX.read_text(encoding="utf-8"))
            items = data.get("items", [])
            if int(data.get("v", 0) or 0) != GH_INDEX_VER:
                return items, 0.0
            return items, float(data.get("ts", 0))
        except Exception:
            pass
    return [], 0.0


def _gh_refresh_bg() -> None:
    if _gh_refreshing[0]:
        return
    _gh_refreshing[0] = True
    try:
        _gh_fetch_and_write()
    except Exception:
        pass
    finally:
        _gh_refreshing[0] = False


def gh_pending() -> bool:
    """仓库索引还没有任何可用数据（首次运行，或多次失败后仍是空）。

    界面据此提示「正在拉取」，而不是把空列表当成「没有 LUT」。
    """
    items, _ts = _gh_read_cache()
    return not items


def gh_index_time() -> float:
    """仓库索引的抓取时间戳（秒）。界面用它显示「索引抓取于 …」。

    这里直接读文件里的 ts，不走 _gh_read_cache 的版本判断 ——
    否则规则升级的瞬间会显示成「尚未抓取」，看着像又坏了。
    """
    if GH_INDEX.is_file():
        try:
            return float(json.loads(GH_INDEX.read_text(encoding="utf-8")).get("ts", 0) or 0)
        except Exception:
            pass
    return 0.0


def gh_items(force: bool = False, block: bool = False) -> list[dict]:
    """仓库列表：有旧先用旧（立即返回），新的丢后台慢慢抓（与松影同一套机制）。"""
    items, ts = _gh_read_cache()
    # 旧缓存里可能还留着和 LUMIX Lab 重复的目录、以及重复集合目录的副本，读的时候一起滤掉
    items = _gh_clean([r for r in items if not _gh_skip_author(r.get("gh_author"))])
    fresh = ts and (time.time() - ts) < GH_TTL
    if block or force:
        try:
            return _gh_fetch_and_write()
        except Exception:
            return items
    if not fresh:
        threading.Thread(target=_gh_refresh_bg, daemon=True).start()
    return items


def gh_download(rel: str) -> bytes:
    """按相对路径从仓库拉一份源文件（cube / vlt）。

    国内直连 raw.githubusercontent.com 常被重置，优先走 jsDelivr CDN，失败再回退 raw。
    """
    path = quote(rel, safe="/")
    last: Exception | None = None
    for url in (f"{GH_CDN}/{path}", f"{GH_RAW}/{path}"):
        try:
            return _get(url)
        except Exception as exc:
            last = exc
    raise last if last else RuntimeError("下载失败")

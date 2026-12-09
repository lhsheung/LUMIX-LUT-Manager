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
import re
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
                "download_dir", "cache_dir", "download_mode", "target_dir",
                "checked_at", "skip_version", "win_w", "win_h", "style_order",
                "download_autosort", "lut_dir")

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
    return s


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


def sy_items(force: bool = False) -> list[dict]:
    if not force and SY_INDEX.is_file():
        try:
            data = json.loads(SY_INDEX.read_text(encoding="utf-8"))
            if time.time() - float(data.get("ts", 0)) < 6 * 3600:
                return data.get("items", [])
        except Exception:
            pass
    out = []
    for cat, _lcid in CATS:
        try:
            for it in songying_list(cat):
                raw = it["title"].strip()
                parts = raw.split()
                creator = parts[0] if parts else ""
                title = raw[len(creator):].strip() or raw
                out.append({
                    "code": "sy:" + cat + ":" + it["preview"].split("/")[-1],
                    "title": title[:40], "creator_name": creator,
                    "creator_code": "sy:" + cat, "genre": "", "style": "", "country": "",
                    "downloads": 0, "thumb": quote(it["preview"], safe=":/?&=%#"),
                    "thumb_before": "", "overview": "", "kind": "sy", "cat": cat,
                    "preview": it["preview"],
                })
        except Exception:
            continue
    CACHE.mkdir(exist_ok=True)
    SY_INDEX.write_text(json.dumps({"ts": time.time(), "items": out}, ensure_ascii=False),
                        encoding="utf-8")
    return out

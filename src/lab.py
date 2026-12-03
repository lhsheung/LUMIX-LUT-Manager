#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LUMIX Lab 社区 LUT 客户端 —— API 忠实移植 + 本地库（catalog.py）编排。

接口事实来自 MangDao/LumixLutSearch 的 Api.java：
  base  https://lumix-base.jpn.panasonic.com/lutapi/v2/
  头    lutapp-api-key: 111 · Content-Type: application/json · UA LUMIXLab/3.1.0
  方法  全部 POST，无鉴权
  限流  约 20 次连发后连接超时，约 45 秒恢复 → 800ms 节流 + 指数退避
  检索  服务端忽略 filter 的 key，全文检索必须本地做
  排序  服务端忽略 order.key，排序必须本地做
  榜单  top 的空值字段必须整个省略，date_range 只接受 weekly / monthly
  格调  只有 community/lut（详情）返回 photo_style
  题材  filter 不带 genre_code 时返回条目【没有 genre】→ 按 movie/still 各翻一遍
"""
from __future__ import annotations

import io
import json
import threading
import time
import urllib.error
import urllib.request
import zipfile

import catalog

BASE = "https://lumix-base.jpn.panasonic.com/lutapi/v2/"
THROTTLE_MS = 800
TIMEOUT = 90
RETRIES = 4

_lang = "zh-CN"
# 题材：官方当前只提供 movie / still 两个 genre_code，但**不把它当固定字典**。
# 实际遍历集合 = 这两个兜底值 ∪ 本地库已经出现过的 genre_code（见 genres()）。
GENRES = ("movie", "still")
SYNC_PAGE = 100
SYNC_MAX_PAGES = 40                  # 上限保护；正常会因「不足一页」自然结束

_lock = threading.Lock()
_last = [0.0]


class LabError(RuntimeError):
    def __init__(self, msg: str, code: int = 0, fatal: bool = False):
        super().__init__(msg)
        self.code = code
        self.fatal = fatal


def set_lang(language: str) -> None:
    global _lang
    _lang = language


def lang() -> str:
    return _lang


def _throttle() -> None:
    with _lock:
        gap = (time.time() - _last[0]) * 1000
        if gap < THROTTLE_MS:
            time.sleep((THROTTLE_MS - gap) / 1000.0)
        _last[0] = time.time()


def _post(path: str, payload: dict | None, accept: str = "application/json") -> bytes:
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    last: Exception | None = None
    for attempt in range(RETRIES):
        _throttle()
        req = urllib.request.Request(BASE + path, data=body, method="POST")
        req.add_header("lutapp-api-key", "111")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", accept)
        req.add_header("User-Agent", "LUMIXLab/3.1.0")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                msg = e.read().decode("utf-8", "replace")[:400]
            except Exception:
                pass
            if 400 <= e.code < 500:
                raise LabError(f"HTTP {e.code} {msg}", e.code, True)
            last = LabError(f"HTTP {e.code} {msg}", e.code)
        except Exception as e:                     # 超时 / 连接重置，多半是限流
            last = e
        time.sleep(3 * (2 ** attempt))
    raise LabError(f"请求失败：{last}")


def _post_json(path: str, payload: dict | None) -> dict:
    raw = _post(path, payload)
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise LabError(f"响应不是合法 JSON：{e}")


# ────────────────────────────── 字典
def genres() -> list[dict]:
    o = _post_json("community/genres", None)
    return [{"code": g.get("code", ""), "name": g.get("name", "")}
            for g in (o.get("genres") or []) if g.get("code")]


def genre_codes() -> list[str]:
    """同步时要遍历的题材 code。

    以官方 community/genres 接口返回为准（官方加题材会自动跟上）；
    接口异常时退回 GENRES 兜底，保证同步不因题材字典取不到而整个失败。
    """
    try:
        codes = [g["code"] for g in genres() if g.get("code")]
        if codes:
            return codes
    except Exception:
        pass
    return list(GENRES)


def countries() -> list[dict]:
    o = _post_json("community/creators/countries", {})
    return [{"code": c.get("code", ""), "name": c.get("name", "")}
            for c in (o.get("countries") or []) if c.get("code")]


def all_creators() -> list[dict]:
    """官方 community/creators 全量（含头像 icon / 主页 url / 简介），用于回填作者头像。"""
    out: list[dict] = []
    offset = 0
    page = 100
    while True:
        d = _post_json("community/creators", {"limit": page, "offset": offset})
        cs = d.get("creators") or []
        for c in cs:
            icon = c.get("icon") or {}
            out.append({
                "code": c.get("code", ""),
                "name": c.get("name", ""),
                "icon": icon.get("path", "") if isinstance(icon, dict) else "",
                "url": c.get("url", ""),
            })
        total = int(d.get("total") or 0)
        offset += len(cs)
        if not cs or offset >= total:
            break
    return out


# ────────────────────────────── 解析（照搬 Lut.fromList / fromDetail）
def _derive_country(creator_code: str) -> str:
    if not creator_code:
        return ""
    tail = creator_code.rsplit("_", 1)[-1]
    return tail.upper() if 2 <= len(tail) <= 3 else ""


def _norm(it: dict, genre_hint: str = "") -> dict:
    cr = it.get("creator") or {}
    g = it.get("genre")
    th = it.get("thumbnail") or {}
    code = it.get("code", "")
    if isinstance(g, dict):
        gcode = g.get("code", "")
    elif isinstance(g, str):
        gcode = g
    else:
        gcode = ""
    ccode = cr.get("code", "") if isinstance(cr, dict) else ""
    icon = cr.get("icon") if isinstance(cr, dict) else None
    icon_path = (icon or {}).get("path", "") if isinstance(icon, dict) else ""
    thumb = th.get("path", "")
    return {
        "code": code,
        "title": it.get("title", ""),
        "creator_code": ccode,
        "creator_name": cr.get("name", "") if isinstance(cr, dict) else "",
        "creator_icon": icon_path,
        "genre": gcode or genre_hint,
        "style": it.get("photo_style", ""),
        "downloads": int(it.get("download_number", 0) or 0),
        "thumb": thumb,
        "thumb_before": th.get("path_original", ""),
        "country": _derive_country(ccode),
        "overview": it.get("overview", ""),
        "enriched": bool(it.get("overview") or it.get("photo_style")),
    }


def filter_luts(limit: int = 30, offset: int = 0, genre: str = "", creator: str = "",
                country: str = "", language: str | None = None) -> list[dict]:
    b: dict = {
        "language": language or _lang,
        "limit": str(int(limit)),
        "offset": str(int(offset)),
        "order": {"key": "created", "order": "desc"},
    }
    if genre:
        b["genre_code"] = genre
    if creator:
        b["creator_code"] = creator
    if country:
        b["countries"] = [country]
    o = _post_json("community/luts/filter", b)
    return [_norm(it, genre) for it in (o.get("filter") or [])]


def detail(code: str, language: str | None = None) -> dict:
    o = _post_json("community/lut", {"code": code, "language": language or _lang})
    d = _norm(o)
    d["enriched"] = True
    return d


def top(limit: int = 24, genre: str = "", region: str = "", date_range: str = "",
        language: str | None = None) -> list[dict]:
    b: dict = {"limit": int(limit), "language": language or _lang}
    if genre:
        b["genre_code"] = genre
    if region:
        b["region"] = region
    if date_range in ("weekly", "monthly"):
        b["date_range"] = date_range
    o = _post_json("community/luts/top", b)
    return [_norm(it, genre) for it in (o.get("top") or [])]


def download_cube(code: str, key: str = "grid33") -> tuple[str, bytes]:
    raw = _post("community/luts/download", {"code": code, "key": key}, "application/zip")
    if not raw:
        raise LabError("下载内容为空")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [n for n in z.namelist()
                 if n.lower().endswith((".cube", ".vlt")) and not n.endswith("/")
                 and not _is_mac_junk(n)]
        if not names:
            raise LabError(f"包内没有 LUT 文件（条目：{z.namelist()[:6]}）")
        names.sort(key=lambda n: (not n.lower().endswith(".cube"), n))
        return names[0].split("/")[-1], z.read(names[0])


def _is_mac_junk(name: str) -> bool:
    n = name.replace("\\", "/")
    if n.startswith("__MACOSX/") or "/__MACOSX/" in n:
        return True
    return n.rsplit("/", 1)[-1].startswith("._")


# ────────────────────────────── 同步 / 补齐（照搬 Syncer + Store）
_sync_state = {"running": False, "done": 0, "total": 0, "msg": "", "ts": 0.0}
_enrich_state = {"running": False, "done": 0, "total": 0, "msg": "", "ts": 0.0}


def sync_state() -> dict:
    return dict(_sync_state)


def enrich_state() -> dict:
    return dict(_enrich_state)


def sync_catalog() -> int:
    """拉全量目录（按题材各翻到底）写入本地库。只拉列表，不碰详情。"""
    if _sync_state["running"]:
        return 0
    _sync_state.update({"running": True, "done": 0, "total": 0, "msg": "正在拉取社区目录…",
                        "ts": time.time()})
    got = 0
    try:
        for g in genre_codes():
            for page in range(SYNC_MAX_PAGES):
                off = page * SYNC_PAGE
                rows = filter_luts(limit=SYNC_PAGE, offset=off, genre=g)
                if not rows:
                    break
                catalog.upsert_list(rows)
                got += len(rows)
                _sync_state["total"] = got
                _sync_state["msg"] = f"已拉取 {got} 条…"
                if len(rows) < SYNC_PAGE:      # 最后一页，结束该题材
                    break
        if got == 0:                     # 服务端行为变了 → 退回一次全局请求兜底
            rows = filter_luts(limit=SYNC_PAGE, offset=0)
            catalog.upsert_list(rows)
            got = len(rows)
        _sync_state["msg"] = f"目录同步完成，共 {got} 条"
        return got
    except Exception as exc:
        _sync_state["msg"] = f"失败：{exc}"
        raise
    finally:
        _sync_state["running"] = False


def enrich(max_: int | None = None) -> int:
    """逐条补详情（格调 / 简介 / 样张）。max_ 为 None 表示全部待补。"""
    if _enrich_state["running"]:
        return 0
    todo = catalog.pending_enrich(max_ if max_ else (1 << 30))
    _enrich_state.update({"running": True, "done": 0, "total": len(todo),
                          "msg": "补格调…", "ts": time.time()})
    ok = 0
    try:
        for i, code in enumerate(todo, 1):
            try:
                d = detail(code)
                if d and d.get("code"):
                    catalog.upsert_detail(d)
                    ok += 1
            except Exception:
                pass
            _enrich_state["done"] = i
            _enrich_state["msg"] = f"补格调 {i}/{len(todo)}"
        _enrich_state["msg"] = f"完成，补 {ok} 条"
        return ok
    finally:
        _enrich_state["running"] = False

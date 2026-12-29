#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LUMIX Lab 社区目录的本地库 —— 忠实移植 MangDao/LumixLutSearch 的
Db / LutSql / DlSql / Store / Syncer。

关键事实（照搬原项目，改动前先复核）：
  * 服务端无全文检索、不支持排序、filter 不返回格调 → 检索/排序/格调全在本地做。
  * 只有 detail（community/lut）返回 photo_style 与 overview、path_original。
  * filter 不带 genre_code 时返回条目【没有 genre 字段】→ 必须按 movie/still 各翻一遍。
  * 分面计数要「应用其它维度、不应用本维度自己」，否则互斥格调会显示错误条数。

表结构与原项目 catalog.db 完全一致（lut + dl 两张表，字段/索引同名）。
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path


def settings_path() -> Path:
    """settings.json 的固定位置。

    不能放在缓存目录里：用户一改缓存目录，程序就找不到自己的配置了。
    安装版放 %LOCALAPPDATA%\\LuminolAssistant\\settings.json（macOS 放
    ~/Library/Application Support/LuminolAssistant），开发态放项目 src/。
    """
    import compat
    override = os.environ.get("LUMIX_DATA_DIR", "").strip()
    if override:
        base = Path(override)
    elif getattr(sys, "frozen", False):
        base = compat.data_dir()
    else:
        base = Path(__file__).resolve().parent
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        base = Path(tempfile.gettempdir()) / "LuminolAssistant"
        base.mkdir(parents=True, exist_ok=True)
    return base / "settings.json"


def _cache_dir() -> Path:
    """持久缓存目录：设置里指定过就用它，否则 %LOCALAPPDATA%\\LuminolAssistant\\cache。"""
    try:
        custom = str(json.loads(settings_path().read_text(encoding="utf-8")).get("cache_dir") or "")
        if custom:
            q = Path(custom)
            q.mkdir(parents=True, exist_ok=True)
            return q
    except (OSError, ValueError):
        pass
    override = os.environ.get("LUMIX_DATA_DIR", "").strip()
    if override:
        base = Path(override) / "cache"
    elif getattr(sys, "frozen", False):
        import compat
        base = compat.data_dir() / "cache"
    else:
        base = Path(__file__).resolve().parent / "cache"
    base.mkdir(parents=True, exist_ok=True)
    return base


CACHE_DIR = _cache_dir()
DB_FILE = CACHE_DIR / "catalog.db"

# lut 表列（与 LutSql.COLS 同序）
COLS = ("code,title,creator_code,creator_name,genre_code,photo_style,"
        "country_code,downloads,overview,thumb_path,enriched,"
        "thumb_before,thumb_after,creator_icon,first_seen")

SORT_DOWNLOADS = 0
SORT_TITLE = 1

FACET_GENRE = "genre"
FACET_STYLE = "style"
FACET_COUNTRY = "country"

_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_FILE), timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    with _lock:
        con = _connect()
        try:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS lut (
                    code TEXT PRIMARY KEY,
                    title TEXT,
                    creator_code TEXT,
                    creator_name TEXT,
                    genre_code TEXT,
                    photo_style TEXT,
                    country_code TEXT,
                    downloads INTEGER DEFAULT 0,
                    overview TEXT,
                    thumb_path TEXT,
                    thumb_before TEXT,
                    thumb_after TEXT,
                    creator_icon TEXT,
                    first_seen INTEGER DEFAULT 0,
                    enriched INTEGER DEFAULT 0);
                CREATE INDEX IF NOT EXISTS ix_dl ON lut(downloads DESC);
                CREATE INDEX IF NOT EXISTS ix_style ON lut(photo_style);
                CREATE TABLE IF NOT EXISTS dl (
                    code TEXT PRIMARY KEY,
                    cube_name TEXT,
                    bytes INTEGER DEFAULT 0,
                    uri TEXT,
                    display_path TEXT,
                    saved_at INTEGER DEFAULT 0,
                    title TEXT,
                    creator_name TEXT);
                CREATE INDEX IF NOT EXISTS ix_dl_time ON dl(saved_at DESC);
                CREATE TABLE IF NOT EXISTS fav (
                    code TEXT PRIMARY KEY,
                    saved_at INTEGER DEFAULT 0);
            """)
            # 旧库补列（幂等）：creator_icon 作者头像路径；first_seen 首次收录时间
            cols = {r[1] for r in con.execute("PRAGMA table_info(lut)").fetchall()}
            if "creator_icon" not in cols:
                con.execute("ALTER TABLE lut ADD COLUMN creator_icon TEXT")
            if "first_seen" not in cols:
                con.execute("ALTER TABLE lut ADD COLUMN first_seen INTEGER DEFAULT 0")
            # 下载记录补 machine_name：下载后写进卡里的机内名，用于「按命名查重」
            dlcols = {r[1] for r in con.execute("PRAGMA table_info(dl)").fetchall()}
            if "machine_name" not in dlcols:
                con.execute("ALTER TABLE dl ADD COLUMN machine_name TEXT DEFAULT ''")
            con.commit()
        finally:
            con.close()


# ────────────────────────────── 数据模型
class Filter:
    def __init__(self):
        self.keyword = ""
        self.genres: list[str] = []
        self.styles: list[str] = []
        self.countries: list[str] = []
        self.creator = ""
        self.enrichedOnly = False
        self.sort = SORT_DOWNLOADS
        self.limit = 500

    def isEmpty(self) -> bool:
        return (not self.genres and not self.styles and not self.countries
                and not self.creator and not self.keyword.strip())

    def activeCount(self) -> int:
        return len(self.genres) + len(self.styles) + len(self.countries)


class Creator:
    def __init__(self, code="", name="", count=0, downloads=0, icon=""):
        self.code = code
        self.name = name
        self.count = count
        self.downloads = downloads
        self.icon = icon


class Grouped:
    def __init__(self):
        self.byName: list[dict] = []
        self.byDesc: list[dict] = []

    def total(self) -> int:
        return len(self.byName) + len(self.byDesc)


class Dl:
    def __init__(self, code="", cube_name="", bytes_=0, uri="", display_path="",
                 saved_at=0, title="", creator_name=""):
        self.code = code
        self.cubeName = cube_name
        self.bytes = bytes_
        self.uri = uri
        self.displayPath = display_path
        self.savedAt = saved_at
        self.title = title
        self.creatorName = creator_name


def _row_to_lut(r) -> dict:
    d = dict(r) if r is not None else {}
    thumb_after = d.get("thumb_after") or ""
    if not thumb_after:
        thumb_after = d.get("thumb_path") or ""
    return {
        "code": d.get("code") or "",
        "title": d.get("title") or "",
        "creator_code": d.get("creator_code") or "",
        "creator_name": d.get("creator_name") or "",
        "genre": d.get("genre_code") or "",
        "style": d.get("photo_style") or "",
        "country": d.get("country_code") or "",
        "downloads": d.get("downloads") or 0,
        "overview": d.get("overview") or "",
        "thumb": thumb_after,
        "thumb_before": d.get("thumb_before") or "",
        "creator_icon": d.get("creator_icon") or "",
        "first_seen": d.get("first_seen") or 0,
        "enriched": bool(d.get("enriched")),
    }


def _in(w: list[str], p: list[str], col: str, vals: list[str], upper: bool) -> None:
    if not vals:
        return
    w.append(f" AND {col} IN ({','.join('?' * len(vals))})")
    p.extend(v.upper() if upper else v for v in vals)


def _where(f: Filter, w: list[str], p: list[str]) -> None:
    _in(w, p, "genre_code", f.genres, False)
    _in(w, p, "UPPER(photo_style)", f.styles, True)
    _in(w, p, "country_code", f.countries, True)
    if f.creator:
        w.append(" AND creator_code=?")
        p.append(f.creator)
    if f.enrichedOnly:
        w.append(" AND enriched=1")


def _order_by(f: Filter, has_keyword: bool) -> str:
    tie = "title COLLATE NOCASE ASC" if f.sort == SORT_TITLE else "downloads DESC"
    return (" ORDER BY rank ASC, " + tie) if has_keyword else (" ORDER BY " + tie)


# ────────────────────────────── 读（照搬 LutSql）
def query(f: Filter) -> list[dict]:
    w = [" WHERE 1=1"]
    fp: list[str] = []
    _where(f, w, fp)
    kw = f.keyword.strip()
    with _lock:
        con = _connect()
        try:
            if not kw:
                sql = "SELECT " + COLS + " FROM lut" + "".join(w) + \
                      _order_by(f, False) + " LIMIT ?"
                args = fp + [f.limit]
            else:
                pre = kw + "%"
                con_ = "%" + kw + "%"
                args = [pre, pre, con_, con_, con_] + fp + [con_, con_, con_, con_, f.limit]
                sql = ("SELECT " + COLS + ", CASE"
                       " WHEN title LIKE ? THEN 0"
                       " WHEN creator_name LIKE ? THEN 1"
                       " WHEN title LIKE ? THEN 2"
                       " WHEN creator_name LIKE ? THEN 3"
                       " WHEN code LIKE ? THEN 4"
                       " ELSE 5 END AS rank"
                       " FROM lut" + "".join(w)
                       + " AND (title LIKE ? OR creator_name LIKE ?"
                       "      OR code LIKE ? OR overview LIKE ?)"
                       + _order_by(f, True) + " LIMIT ?")
            rows = con.execute(sql, args).fetchall()
            return [_row_to_lut(r) for r in rows]
        finally:
            con.close()


def count_prefix(kw: str) -> int:
    kw = (kw or "").strip()
    if not kw:
        return 0
    pre = kw + "%"
    with _lock:
        con = _connect()
        try:
            r = con.execute(
                "SELECT COUNT(*) FROM lut WHERE title LIKE ? OR creator_name LIKE ?",
                (pre, pre)).fetchone()
            return r[0] if r else 0
        finally:
            con.close()


def suggest(q: str, limit: int = 8) -> list[dict]:
    q = (q or "").strip()
    if not q:
        return []
    prefix = q + "%"
    contains = "%" + q + "%"
    sql = ("SELECT " + COLS + ", CASE "
           "   WHEN title LIKE ? THEN 0 "
           "   WHEN creator_name LIKE ? THEN 1 "
           "   ELSE 2 END AS rank"
           " FROM lut"
           " WHERE title LIKE ? OR creator_name LIKE ?"
           " ORDER BY rank ASC, downloads DESC LIMIT ?")
    with _lock:
        con = _connect()
        try:
            rows = con.execute(sql, (prefix, prefix, contains, contains, limit)).fetchall()
            return [_row_to_lut(r) for r in rows]
        finally:
            con.close()


def count() -> int:
    with _lock:
        con = _connect()
        try:
            return con.execute("SELECT COUNT(*) FROM lut").fetchone()[0]
        finally:
            con.close()


def enriched_count() -> int:
    with _lock:
        con = _connect()
        try:
            return con.execute("SELECT COUNT(*) FROM lut WHERE enriched=1").fetchone()[0]
        finally:
            con.close()


def all_codes() -> list[str]:
    with _lock:
        con = _connect()
        try:
            return [r[0] for r in con.execute(
                "SELECT code FROM lut ORDER BY downloads DESC").fetchall()]
        finally:
            con.close()


def pending_enrich(max_: int) -> list[str]:
    with _lock:
        con = _connect()
        try:
            return [r[0] for r in con.execute(
                "SELECT code FROM lut WHERE enriched=0 OR length(COALESCE(thumb_before,''))=0"
                " ORDER BY downloads DESC LIMIT " + str(max(1, int(max_)))).fetchall()]
        finally:
            con.close()


def pending_enrich_count() -> int:
    with _lock:
        con = _connect()
        try:
            return con.execute(
                "SELECT COUNT(*) FROM lut WHERE enriched=0 OR length(COALESCE(thumb_before,''))=0"
            ).fetchone()[0]
        finally:
            con.close()


def style_stats() -> dict[str, list[int]]:
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT COALESCE(UPPER(photo_style),'?'), COUNT(*), COALESCE(SUM(downloads),0)"
                " FROM lut WHERE enriched=1 GROUP BY 1 ORDER BY 2 DESC").fetchall()
            return {r[0]: [r[1], r[2]] for r in rows}
        finally:
            con.close()


def country_counts() -> list[list[str]]:
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT country_code, COUNT(*) FROM lut"
                " WHERE length(COALESCE(country_code,''))>0 GROUP BY 1 ORDER BY 2 DESC"
            ).fetchall()
            return [[r[0], str(r[1])] for r in rows]
        finally:
            con.close()


def ranking(limit: int, genre: str) -> list[dict]:
    f = Filter()
    if genre:
        f.genres.append(genre)
    return ranking_by(limit, f)


def ranking_by(limit: int, f: Filter) -> list[dict]:
    w = [" WHERE 1=1"]
    args: list[str] = []
    _where(f, w, args)
    sql = ("SELECT " + COLS + " FROM lut" + "".join(w) +
           " ORDER BY downloads DESC LIMIT " + str(max(1, int(limit))))
    with _lock:
        con = _connect()
        try:
            rows = con.execute(sql, args).fetchall()
            return [_row_to_lut(r) for r in rows]
        finally:
            con.close()


def by_code(code: str) -> dict | None:
    if not code:
        return None
    with _lock:
        con = _connect()
        try:
            r = con.execute("SELECT " + COLS + " FROM lut WHERE code=? LIMIT 1",
                            (code,)).fetchone()
            return _row_to_lut(r) if r else None
        finally:
            con.close()


def by_title(title: str) -> dict | None:
    """按标题反查（用于本机已装 LUT 与社区索引对齐，例如补预览图）。"""
    t = (title or "").strip()
    if not t:
        return None
    with _lock:
        con = _connect()
        try:
            r = con.execute("SELECT " + COLS + " FROM lut WHERE UPPER(title)=? "
                            "ORDER BY downloads DESC LIMIT 1", (t.upper(),)).fetchone()
            return _row_to_lut(r) if r else None
        finally:
            con.close()


def all_lite() -> list[dict]:
    """一次取全库轻量字段（编号/标题/格调/预览图），供本机 LUT 与社区条目批量对齐。"""
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT code,title,photo_style,"
                "COALESCE(NULLIF(thumb_after,''),thumb_path,''),thumb_before,downloads "
                "FROM lut ORDER BY downloads DESC").fetchall()
        finally:
            con.close()
    return [{"code": r[0], "title": r[1] or "", "style": r[2] or "",
             "thumb": r[3] or "", "thumb_before": r[4] or "",
             "downloads": r[5] or 0} for r in rows]


def style_counts() -> list[tuple[str, int]]:
    """社区库里出现过的格调及数量（按数量倒序）。"""
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT photo_style, COUNT(*) FROM lut"
                " WHERE length(COALESCE(photo_style,''))>0"
                " GROUP BY photo_style ORDER BY COUNT(*) DESC").fetchall()
            return [(r[0], r[1]) for r in rows]
        finally:
            con.close()


def recent_rows(n: int = 8) -> list[dict]:
    """最近更新（发现页「最近更新」用）。

    官方接口不返回时间字段，所以以「本机首次收录时间 first_seen」为准；
    老数据 first_seen=0，按编号数字倒序兜底（lut_0205 比 lut_0100 新）。
    """
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT " + COLS + " FROM lut"
                " ORDER BY (first_seen > 0) DESC, first_seen DESC,"
                " CAST(substr(code, 5) AS INTEGER) DESC"
                " LIMIT ?", (max(1, int(n)),)).fetchall()
            return [_row_to_lut(r) for r in rows]
        finally:
            con.close()


def random_rows(n: int = 8) -> list[dict]:
    """随机取若干条（发现页「随机探索」用）。"""
    with _lock:
        con = _connect()
        try:
            rows = con.execute("SELECT " + COLS + " FROM lut ORDER BY RANDOM() LIMIT ?",
                               (max(1, int(n)),)).fetchall()
            return [_row_to_lut(r) for r in rows]
        finally:
            con.close()


def top_creators(limit: int, min_count: int, f: Filter) -> list[Creator]:
    w = [" WHERE length(COALESCE(creator_code,''))>0"]
    args: list[str] = []
    _where(f, w, args)
    sql = ("SELECT creator_code, MAX(creator_name), COUNT(*), SUM(downloads),"
           " MAX(COALESCE(creator_icon,''))"
           " FROM lut" + "".join(w)
           + " GROUP BY creator_code HAVING COUNT(*)>=" + str(max(0, int(min_count)))
           + " ORDER BY SUM(downloads) DESC LIMIT " + str(max(1, int(limit))))
    with _lock:
        con = _connect()
        try:
            rows = con.execute(sql, args).fetchall()
            return [Creator(r[0] or "", r[1] or "", r[2] or 0, r[3] or 0, r[4] or "")
                    for r in rows]
        finally:
            con.close()


def count_genre(genre: str) -> int:
    with _lock:
        con = _connect()
        try:
            return con.execute("SELECT COUNT(*) FROM lut WHERE genre_code=?",
                               (genre,)).fetchone()[0]
        finally:
            con.close()


def facet_counts(f: Filter, dim: str) -> dict[str, int]:
    w = [" WHERE 1=1"]
    p: list[str] = []
    if dim != FACET_GENRE:
        _in(w, p, "genre_code", f.genres, False)
    if dim != FACET_STYLE:
        _in(w, p, "UPPER(photo_style)", f.styles, True)
    if dim != FACET_COUNTRY:
        _in(w, p, "country_code", f.countries, True)
    if f.enrichedOnly:
        w.append(" AND enriched=1")
    col = {"genre": "genre_code", "style": "UPPER(photo_style)", "country": "country_code"}[dim]
    with _lock:
        con = _connect()
        try:
            rows = con.execute("SELECT " + col + ", COUNT(*) FROM lut" +
                               "".join(w) + " GROUP BY 1", p).fetchall()
            return {r[0]: r[1] for r in rows if r[0]}
        finally:
            con.close()


def search_grouped(f: Filter, limit_per_group: int = 15) -> Grouped:
    g = Grouped()
    kw = f.keyword.strip()
    if not kw:
        return g
    pre = kw + "%"
    con_ = "%" + kw + "%"
    w = [" WHERE 1=1"]
    fp: list[str] = []
    _where(f, w, fp)

    args_a = [pre, pre, con_, con_, con_] + fp + [con_, con_, con_, limit_per_group]
    sql_a = ("SELECT " + COLS + ", CASE"
             " WHEN title LIKE ? THEN 0"
             " WHEN creator_name LIKE ? THEN 1"
             " WHEN title LIKE ? THEN 2"
             " WHEN creator_name LIKE ? THEN 3"
             " WHEN code LIKE ? THEN 4"
             " ELSE 5 END AS rank"
             " FROM lut" + "".join(w)
             + " AND (title LIKE ? OR creator_name LIKE ? OR code LIKE ?)"
             + " ORDER BY rank ASC, downloads DESC LIMIT ?")

    args_b = fp + [con_, con_, con_, con_, limit_per_group]
    sql_b = ("SELECT " + COLS + " FROM lut" + "".join(w)
             + " AND overview LIKE ?"
             + " AND NOT (title LIKE ? OR creator_name LIKE ? OR code LIKE ?)"
             + " ORDER BY downloads DESC LIMIT ?")

    with _lock:
        con = _connect()
        try:
            g.byName = [_row_to_lut(r) for r in con.execute(sql_a, args_a).fetchall()]
            g.byDesc = [_row_to_lut(r) for r in con.execute(sql_b, args_b).fetchall()]
        finally:
            con.close()
    return g


# ────────────────────────────── 写（照搬 Store）
def upsert_list(items: list[dict]) -> None:
    if not items:
        return
    sql = ("INSERT INTO lut (code,title,creator_code,creator_name,"
           "genre_code,country_code,downloads,thumb_path,thumb_before,thumb_after,creator_icon,first_seen,enriched)"
           " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)"
           " ON CONFLICT(code) DO UPDATE SET"
           " title=excluded.title,"
           " creator_code=excluded.creator_code,"
           " creator_name=excluded.creator_name,"
           " creator_icon=COALESCE(NULLIF(excluded.creator_icon,''), lut.creator_icon),"
           " first_seen=lut.first_seen,"          # 只记首次收录，后续同步不刷新（否则老数据会被全量算成"最新"）
           " genre_code=COALESCE(excluded.genre_code, lut.genre_code),"
           " country_code=COALESCE(excluded.country_code, lut.country_code),"
           " downloads=MAX(excluded.downloads, lut.downloads),"
           " thumb_path=excluded.thumb_path,"
           " thumb_after=excluded.thumb_after,"
           " thumb_before=COALESCE(NULLIF(excluded.thumb_before,''), lut.thumb_before)")
    rows = []
    now = int(time.time())
    for it in items:
        thumb_after = it.get("thumb_after") or it.get("thumb") or ""
        rows.append((it.get("code", ""), it.get("title", ""),
                     it.get("creator_code", ""), it.get("creator_name", ""),
                     it.get("genre") or None, it.get("country") or None,
                     int(it.get("downloads") or 0), it.get("thumb") or "",
                     it.get("thumb_before") or None, thumb_after or None,
                     it.get("creator_icon") or None, now))
    with _lock:
        con = _connect()
        try:
            con.executemany(sql, rows)
            con.commit()
        finally:
            con.close()


def upsert_detail(it: dict) -> None:
    sets = []
    args: list = []
    for col, key in (("photo_style", "style"), ("overview", "overview")):
        sets.append(f"{col}=?")
        args.append(it.get(key) or "")
    sets.append("enriched=1")
    if it.get("title"):
        sets.append("title=?")
        args.append(it["title"])
    if int(it.get("downloads") or 0) > 0:
        sets.append("downloads=?")
        args.append(int(it["downloads"]))
    if it.get("thumb_before"):
        sets.append("thumb_before=?")
        args.append(it["thumb_before"])
    if it.get("thumb_after") or it.get("thumb"):
        sets.append("thumb_after=?")
        args.append(it.get("thumb_after") or it.get("thumb"))
    args.append(it.get("code", ""))
    with _lock:
        con = _connect()
        try:
            con.execute("UPDATE lut SET " + ",".join(sets) + " WHERE code=?", args)
            con.commit()
        finally:
            con.close()


def missing_icon_count() -> int:
    with _lock:
        con = _connect()
        try:
            r = con.execute("SELECT COUNT(DISTINCT creator_code) FROM lut"
                            " WHERE length(COALESCE(creator_code,''))>0"
                            " AND length(COALESCE(creator_icon,''))=0").fetchone()
            return int(r[0] or 0)
        finally:
            con.close()


def set_creator_icons(items: list[dict]) -> int:
    """按 creator_code 批量补头像路径；已存在的不覆盖。返回受影响行数。"""
    rows = [(it.get("icon") or "", it.get("code") or "")
            for it in items if it.get("code") and it.get("icon")]
    if not rows:
        return 0
    with _lock:
        con = _connect()
        try:
            con.executemany(
                "UPDATE lut SET creator_icon=?"
                " WHERE creator_code=? AND length(COALESCE(creator_icon,''))=0", rows)
            con.commit()
            return con.total_changes
        finally:
            con.close()


# ────────────────────────────── 收藏
def fav_codes() -> set[str]:
    with _lock:
        con = _connect()
        try:
            return {r[0] for r in con.execute("SELECT code FROM fav").fetchall()}
        finally:
            con.close()


def fav_toggle(code: str) -> bool:
    """切换收藏，返回切换后的状态（True=已收藏）。"""
    if not code:
        return False
    with _lock:
        con = _connect()
        try:
            has = con.execute("SELECT 1 FROM fav WHERE code=?", (code,)).fetchone()
            if has:
                con.execute("DELETE FROM fav WHERE code=?", (code,))
                on = False
            else:
                con.execute("INSERT OR REPLACE INTO fav (code,saved_at) VALUES (?,?)",
                            (code, int(time.time() * 1000)))
                on = True
            con.commit()
            return on
        finally:
            con.close()


def fav_rows() -> list[dict]:
    """收藏的 LUT 明细（按收藏时间倒序）。"""
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT " + COLS + " FROM lut WHERE code IN (SELECT code FROM fav)"
                " ORDER BY (SELECT saved_at FROM fav WHERE fav.code = lut.code) DESC").fetchall()
            return [_row_to_lut(r) for r in rows]
        finally:
            con.close()


# ────────────────────────────── 下载记录（照搬 DlSql）
def record_download(l: dict, cube_name: str, bytes_: int, uri: str, display_path: str,
                    machine_name: str = "") -> None:
    with _lock:
        con = _connect()
        try:
            code = l.get("code", "")
            if not machine_name:
                # 重复下载没带上机内名时，沿用上次记下的，别把已有信息清空
                row = con.execute(
                    "SELECT COALESCE(machine_name,'') FROM dl WHERE code=?",
                    (code,)).fetchone()
                if row:
                    machine_name = row[0] or ""
            con.execute(
                "INSERT OR REPLACE INTO dl"
                " (code,cube_name,bytes,uri,display_path,saved_at,title,creator_name,machine_name)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (code, cube_name, int(bytes_), uri or "",
                 display_path or "", int(time.time() * 1000),
                 l.get("title", ""), l.get("creator_name", ""), machine_name or ""))
            con.commit()
        finally:
            con.close()


def _norm_name(s: str) -> str:
    """查重用的归一化：去掉所有空白、转小写。"""
    return "".join(str(s or "").lower().split())


def find_download(code: str = "", title: str = "", machine_name: str = "",
                  cube_name: str = "") -> dict | None:
    """按命名查重：code 命中优先，其次机内名 / 社区标题 / cube 文件名。

    数据全在本地 catalog.db，SD 卡没插、文件删了也照样能查到。
    """
    if not any((code, title, machine_name, cube_name)):
        return None
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT code,cube_name,bytes,display_path,saved_at,title,creator_name,"
                "COALESCE(machine_name,'') FROM dl ORDER BY saved_at DESC").fetchall()
        finally:
            con.close()
    nc, nt, nm, nb = (_norm_name(code), _norm_name(title),
                      _norm_name(machine_name), _norm_name(cube_name))
    for r in rows:
        d = {"code": r[0] or "", "cube_name": r[1] or "", "bytes": r[2] or 0,
             "display_path": r[3] or "", "saved_at": r[4] or 0,
             "title": r[5] or "", "creator_name": r[6] or "",
             "machine_name": r[7] or ""}
        if nc and _norm_name(d["code"]) == nc:
            return d
        if nm and _norm_name(d["machine_name"]) == nm:
            return d
        if nt and _norm_name(d["title"]) == nt:
            return d
        if nb and _norm_name(d["cube_name"]) == nb:
            return d
    return None


def list_downloads() -> list[Dl]:
    with _lock:
        con = _connect()
        try:
            rows = con.execute(
                "SELECT code,cube_name,bytes,uri,display_path,saved_at,title,creator_name"
                " FROM dl ORDER BY saved_at DESC").fetchall()
            return [Dl(r[0] or "", r[1] or "", r[2] or 0, r[3] or "", r[4] or "",
                       r[5] or 0, r[6] or "", r[7] or "") for r in rows]
        finally:
            con.close()


def remove_download(code: str) -> None:
    with _lock:
        con = _connect()
        try:
            con.execute("DELETE FROM dl WHERE code=?", (code,))
            con.commit()
        finally:
            con.close()


def clear_downloads() -> None:
    with _lock:
        con = _connect()
        try:
            con.execute("DELETE FROM dl")
            con.commit()
        finally:
            con.close()


def dl_count() -> int:
    with _lock:
        con = _connect()
        try:
            return con.execute("SELECT COUNT(*) FROM dl").fetchone()[0]
        finally:
            con.close()


def _seed_from_bundle() -> None:
    """首次运行时，若用户缓存目录还没有（或只有一个空）catalog.db，就从打包种子库复制。"""
    mei = getattr(sys, "_MEIPASS", "")
    if not mei:
        return
    import compat
    seed = Path(mei) / "cache" / "catalog.db"
    if not seed.is_file():
        alt = compat.find_seed_catalog()
        if alt is None:
            return
        seed = alt
    if not seed.is_file():
        return
    try:
        need = (not DB_FILE.exists()) or DB_FILE.stat().st_size < 4096
    except OSError:
        need = True
    if need:
        try:
            shutil.copy(str(seed), str(DB_FILE))
        except OSError:
            pass


_seed_from_bundle()
init_db()

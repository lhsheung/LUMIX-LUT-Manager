#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SD 卡备份与跨卡复制。

只搬两样东西：**Luminol 插件（MODS 目录）** 与 **机内 LUT（.S5L 目录）**。
卡根的固件（S5___Vxx.BIN 等，动辄几十 MB）不备份 —— 需要时从 Luminol 仓库重新拿。

备份布局（BACKUP_ROOT/<id>/）：
    manifest.json     清单：时间、来源盘、两部分文件数与字节数
    MODS/             Luminol 插件目录（含 LIST.TXT）
    LUT/              机内 LUT 目录（.S5L / S5L.TXT / _MAP.TXT）
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

import catalog

BACKUP_ROOT = catalog.settings_path().parent / "sd_backups"

_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}_[A-Za-z0-9]{1,8}$")


def _safe_id(bid: str) -> str:
    """备份 id 只允许自己生成的那种格式，挡住 ../ 之类的路径穿越。"""
    bid = (bid or "").strip()
    if not _ID_RE.match(bid):
        raise ValueError("备份编号不合法")
    return bid


def _dir_stat(p: Path) -> dict:
    files = 0
    size = 0
    for f in p.rglob("*"):
        if f.is_file():
            files += 1
            try:
                size += f.stat().st_size
            except OSError:
                pass
    return {"files": files, "bytes": size}


def card_ctx(target: str = "", lut: str = "") -> tuple[Path | None, Path | None, str]:
    """解析出 (卡根, LUT 目录, 错误说明)。

    target 是卡根（如 G:\\），lut 是卡上的 LUT 目录（如 G:\\LUT）。
    没给 target 时用 LUT 目录往上推一层。
    """
    lp = Path(lut) if lut else None
    if lp is None or not lp.is_dir():
        return None, None, "当前没有可读取的 LUT 目录"

    tp = Path(target) if target else None
    if tp is None or not tp.is_dir():
        tp = lp.parent
    return tp, lp, ""


def _collect(card_root: Path, lut_dir: Path) -> tuple[dict, list[str]]:
    """收集要备份的两部分：MODS 目录 与 LUT 目录。"""
    parts: dict = {}
    notes: list[str] = []

    mods = card_root / "MODS"
    if mods.is_dir():
        parts["MODS"] = mods
    else:
        notes.append("卡上没有 MODS 目录（未装 Luminol 插件）")

    try:
        rel = lut_dir.relative_to(card_root)
        parts["LUT"] = (rel.as_posix(), lut_dir)
    except ValueError:
        # LUT 目录不在卡根下（用户手动指到别处），按名字单独存
        parts["LUT"] = (lut_dir.name, lut_dir)
        notes.append("LUT 目录不在卡根下，按目录名单独备份")

    return parts, notes


def backup(target: str = "", lut: str = "", note: str = "") -> dict:
    """备份一张卡。返回 {ok, id, ...} 或抛 ValueError。"""
    card_root, lut_dir, err = card_ctx(target, lut)
    if card_root is None:
        raise ValueError(err or "找不到可备份的 SD 卡")

    parts, notes = _collect(card_root, lut_dir)
    if not parts:
        raise ValueError("这张卡上没有可备份的内容（没有 MODS，也没有 LUT）")

    now = time.time()
    drive = (card_root.drive or card_root.name or "X").strip(":\\/") or "X"
    bid = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "_" + drive[:8]
    dest = BACKUP_ROOT / bid
    dest.mkdir(parents=True, exist_ok=True)

    summary: dict[str, dict] = {}
    if "MODS" in parts:
        shutil.copytree(parts["MODS"], dest / "MODS", dirs_exist_ok=True)
        summary["MODS"] = _dir_stat(dest / "MODS")

    if "LUT" in parts:
        rel_name = parts["LUT"][0] or "LUT"
        shutil.copytree(parts["LUT"][1], dest / "LUT", dirs_exist_ok=True)
        summary["LUT"] = {**_dir_stat(dest / "LUT"), "rel": rel_name}

    manifest = {
        "id": bid,
        "created": now,
        "created_text": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
        "source": str(card_root),
        "source_drive": drive,
        "lut_rel": summary.get("LUT", {}).get("rel", "LUT"),
        "note": note,
        "parts": summary,
        "warnings": notes,
    }
    (dest / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, **manifest, "path": str(dest)}


def list_backups() -> list[dict]:
    """列出备份库里的备份，按时间倒序。坏掉的目录直接跳过。"""
    if not BACKUP_ROOT.is_dir():
        return []
    out: list[dict] = []
    for d in BACKUP_ROOT.iterdir():
        if not d.is_dir():
            continue
        mf = d / "manifest.json"
        if not mf.is_file():
            continue
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            continue
        m["path"] = str(d)
        total_f = sum((v or {}).get("files", 0) for v in (m.get("parts") or {}).values())
        total_b = sum((v or {}).get("bytes", 0) for v in (m.get("parts") or {}).values())
        m["total_files"] = total_f
        m["total_bytes"] = total_b
        out.append(m)
    out.sort(key=lambda x: x.get("created") or 0, reverse=True)
    return out


def detail(bid: str) -> dict:
    d = BACKUP_ROOT / _safe_id(bid)
    mf = d / "manifest.json"
    if not mf.is_file():
        raise ValueError("这个备份不存在或已损坏")
    return json.loads(mf.read_text(encoding="utf-8"))


def backup_lut_dir(bid: str) -> Path:
    """返回该备份里的 LUT 文件夹路径（供转移/导出）；没有则报错。"""
    d = BACKUP_ROOT / _safe_id(bid)
    if not (d / "manifest.json").is_file():
        raise ValueError("这个备份不存在或已损坏")
    ld = d / "LUT"
    if not ld.is_dir():
        raise ValueError("这个备份里没有 LUT 文件夹")
    return ld


def restore(bid: str, target: str, parts: list[str] | None = None) -> dict:
    """把备份写进另一张卡。默认写 MODS + LUT。

    只覆盖同名文件，不删除目标卡上已有的其他内容；卡根固件不动。
    """
    bid = _safe_id(bid)
    src_dir = BACKUP_ROOT / bid
    if not (src_dir / "manifest.json").is_file():
        raise ValueError("这个备份不存在或已损坏")

    tp = Path(target or "")
    if not tp or not tp.is_dir():
        raise ValueError("目标卡读不到（读卡器里可能没插卡）")
    if os.name == "nt":
        if not tp.drive:
            raise ValueError("目标必须是一个盘符根目录")
    else:
        if tp.resolve() == Path(tp.anchor or "/"):
            raise ValueError("目标不能是系统根目录，请选择 SD 卡挂载目录（如 /Volumes/卡名）")

    want = set(parts) if parts else {"MODS", "LUT"}
    man = json.loads((src_dir / "manifest.json").read_text(encoding="utf-8"))
    done: dict[str, dict] = {}
    skipped: list[str] = []

    if "MODS" in want and (src_dir / "MODS").is_dir():
        shutil.copytree(src_dir / "MODS", tp / "MODS", dirs_exist_ok=True)
        done["MODS"] = _dir_stat(tp / "MODS")

    lut_rel = man.get("lut_rel") or "LUT"
    if "LUT" in want and (src_dir / "LUT").is_dir():
        shutil.copytree(src_dir / "LUT", tp / lut_rel, dirs_exist_ok=True)
        done["LUT"] = {**_dir_stat(tp / lut_rel), "rel": lut_rel}

    if not done:
        raise ValueError("备份里没有可写入的内容")

    return {"ok": True, "target": str(tp), "done": done,
            "lut_rel": lut_rel, "skipped": skipped}

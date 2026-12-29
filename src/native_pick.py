# -*- coding: utf-8 -*-
"""Windows 原生「资源管理器式」文件夹选择框（IFileDialog 版）。

主程序与安装器共用这一份，避免两处各写一套 COM 调用。

背景（2026-12-10 用户反馈「树形框不好用」后重写）：
  * CLSID_FileOpenDialog 在本机未注册（CLSCTX 三种全 0x80040154），
    所以拿不到 FOS_PICKFOLDERS；但 CLSID_FileSaveDialog 可用，
    弹出来的是同一个现代对话框（地址栏 / 搜索 / 收藏夹 / 文件列表）。
  * 标题、确认按钮文案可改，文件名框塞一个占位值（空值无法确认）。
  * 取值（重要）：GetResult(20) = 当前浏览目录 \\ 文件名占位文本，
    所以真正的「用户所在目录」= GetResult 路径的父目录；
    GetFolder(13) 只会返回 SetFolder 设的初始目录，不跟随导航，别用。
  * 必须在独立 STA 线程里建 COM 对象并 Show；64 位下所有指针显式声明原型。
"""
from __future__ import annotations

import ctypes
import os
import threading
from pathlib import Path

SIGDN_FILESYSPATH = 0x80058000
COINIT_APARTMENTTHREADED = 0x2


class _GUID(ctypes.Structure):
    _fields_ = [("D1", ctypes.c_ulong), ("D2", ctypes.c_ushort),
                ("D3", ctypes.c_ushort), ("D4", ctypes.c_ubyte * 8)]


def _guid(s: str) -> _GUID:
    g = _GUID()
    h = s.strip("{}").split("-")
    g.D1 = int(h[0], 16)
    g.D2 = int(h[1], 16)
    g.D3 = int(h[2], 16)
    for i, b in enumerate(bytes.fromhex(h[3] + h[4])):
        g.D4[i] = b
    return g


CLSID_SAVE = _guid("C0B4E2F3-BA21-4773-8DBA-335EC946EB8B")
IID_IFD = _guid("42F85136-DB7E-439C-85F1-E4075D135FC8")
IID_ISI = _guid("43826D1E-E718-42EE-BC55-A1E261C37BFE")

if os.name == "nt":
    ole32 = ctypes.windll.ole32
    shell32 = ctypes.windll.shell32
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoUninitialize.argtypes = []
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
                                       ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
    shell32.SHCreateItemFromParsingName.argtypes = [
        ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p)]
else:
    ole32 = None
    shell32 = None


def _com(ptr: int, idx: int, restype, argtypes, *args):
    """按 vtable 序号调用 COM 方法（64 位下指针必须是 c_void_p）。"""
    vt = ctypes.cast(ctypes.c_void_p(ptr), ctypes.POINTER(ctypes.c_void_p))[0]
    fp = ctypes.cast(ctypes.c_void_p(vt), ctypes.POINTER(ctypes.c_void_p))[idx]
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(fp)
    return fn(ptr, *args)


def _item_dir(si: int) -> str:
    """IShellItem → 文件系统路径；失败返回空串。"""
    if not si:
        return ""
    try:
        out = ctypes.c_void_p()
        hr = _com(si, 5, ctypes.c_long,
                  [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)],
                  SIGDN_FILESYSPATH, ctypes.byref(out))
        if hr == 0 and out.value:
            path = ctypes.wstring_at(out.value)
            ole32.CoTaskMemFree(out)
            return path
    except Exception:
        pass
    return ""


def pick_folder(initial: str = "", title: str = "选择文件夹",
                ok_label: str = "选择此文件夹", placeholder: str = "选择目录") -> str:
    """弹原生文件夹选择框，返回用户所在目录；取消返回空串。"""
    if os.name != "nt":
        return ""
    result = {"path": ""}

    def _run():
        ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        dlg = ctypes.c_void_p()
        try:
            hr = ole32.CoCreateInstance(ctypes.byref(CLSID_SAVE), None, 0x1,
                                        ctypes.byref(IID_IFD), ctypes.byref(dlg))
            if hr != 0 or not dlg.value:
                return
            if initial:
                item = ctypes.c_void_p()
                h = shell32.SHCreateItemFromParsingName(
                    initial, None, ctypes.byref(IID_ISI), ctypes.byref(item))
                if h == 0 and item.value:
                    _com(dlg.value, 12, ctypes.c_long, [ctypes.c_void_p], item.value)
                    _com(item.value, 2, ctypes.c_ulong, [])      # Release
            _com(dlg.value, 17, ctypes.c_long, [ctypes.c_wchar_p], title)
            _com(dlg.value, 18, ctypes.c_long, [ctypes.c_wchar_p], ok_label)
            _com(dlg.value, 15, ctypes.c_long, [ctypes.c_wchar_p], placeholder)

            hr = _com(dlg.value, 3, ctypes.c_long, [ctypes.c_void_p], None)   # Show
            if hr != 0:
                return

            si = ctypes.c_void_p()
            try:
                h = _com(dlg.value, 20, ctypes.c_long,
                         [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(si))
            except Exception:
                h = -1
            if h == 0 and si.value:
                got = _item_dir(si.value)
                _com(si.value, 2, ctypes.c_ulong, [])            # Release
                if got:
                    parent = str(Path(got).parent)
                    if Path(got).is_dir():
                        result["path"] = got
                    elif parent and Path(parent).is_dir():
                        result["path"] = parent
        finally:
            if dlg.value:
                try:
                    _com(dlg.value, 2, ctypes.c_ulong, [])       # Release IFileDialog
                except Exception:
                    pass
            ole32.CoUninitialize()

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join()
    return result["path"]

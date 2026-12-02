# -*- coding: utf-8 -*-
"""更新 Release v1.0.2：删除旧附件，上传安装版 setup.exe，更新说明。"""
import json
import os
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

OWNER, REPO, TAG = "lhsheung", "LUMIX-LUT-Manager", "v1.0.2"
R = Path(r"D:/Software/NEW ERA/wb data/2026-12-02-07-39-24/lumix-lut-manager")
EXE = R / "dist" / "LUMIX-LUT-Manager-v1.0.2-setup.exe"

BODY = """## LUMIX LUT Manager v1.0.2

面向松下 LUMIX 相机的本地 LUT 管理桌面工具，接入 LUMIX Lab 社区与松影俱乐部等 LUT 资源，打通「浏览 → 下载 → 写入相机」的完整流程。

### 下载
**`LUMIX-LUT-Manager-v1.0.2-setup.exe`** — 安装版，双击安装（装到当前用户，不需要管理员），装完自动创建开始菜单 / 桌面快捷方式，可在「应用和功能」卸载。

### 本版变更
- 改为 **安装版**（Inno 风格安装器：复制文件 + 快捷方式 + 卸载项）
- 顶栏 / 状态栏加入作者署名 `by lhsheung`
- README 增加 5 种语言：简体中文 / 繁體中文 / 粤语 / English / 日本語
- LUT 管理：官方预览图、拖动排序、右键置顶 / 删除
- 下载后机内显示名自动带格调前缀

### 要求
Windows 10 / 11（x64）+ Microsoft Edge WebView2 运行时

> 非官方项目，与 Panasonic 无关联。
"""


def token() -> str:
    p = subprocess.run(["git", "credential", "fill"],
                       input="protocol=https\nhost=github.com\n\n",
                       capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no token")


H = {"Authorization": f"Bearer {token()}", "Accept": "application/vnd.github+json",
     "User-Agent": "lumix-lut-manager"}


def call(method, url, data=None, ctype=None):
    h = dict(H)
    if ctype:
        h["Content-Type"] = ctype
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            b = r.read()
            return r.status, (json.loads(b.decode()) if b else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:300]


st, rel = call("GET", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/tags/{TAG}")
if st != 200:
    raise SystemExit(f"get release {st}: {rel}")
upload = rel["upload_url"].split("{")[0]
keep = EXE.name
for a in rel.get("assets", []):
    if a["name"] != keep:
        s, _ = call("DELETE", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/assets/{a['id']}")
        print("DEL", a["name"], s)
# 更新说明
call("PATCH", f"https://api.github.com/repos/{OWNER}/{REPO}/releases/{rel['id']}",
     json.dumps({"body": BODY, "name": "LUMIX LUT Manager v1.0.2"}).encode(), "application/json")
# 上传安装版
s, a = call("POST", f"{upload}?name={keep}", EXE.read_bytes(), "application/octet-stream")
print("UP", keep, s, (a or {}).get("size") if isinstance(a, dict) else a)

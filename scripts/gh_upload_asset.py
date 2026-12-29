#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 GitHub Actions 内上传附件到指定 Pre-release（幂等，可并发两个架构 job 调用）。

环境变量：GITHUB_TOKEN、GH_REPO（默认 lhsheung/LUMIX-LUT-Manager）、
          RELEASE_TAG、GITHUB_SHA（作为新 tag 的 target_commitish）
参数：要上传的文件路径
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GH_REPO", "lhsheung/LUMIX-LUT-Manager")
    tag = os.environ.get("RELEASE_TAG", "v1.5.3-macos-beta.1")
    sha = os.environ.get("GITHUB_SHA", "mac-port")
    fp = Path(sys.argv[1])
    name = fp.name

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def api(method, path, data=None, raw=False, ctype="application/json"):
        headers = {"Accept": "application/vnd.github+json",
                   "Authorization": "Bearer " + token,
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "LUMIX-LUT-Manager-CI"}
        body = None
        if data is not None:
            body = data if raw else json.dumps(data).encode("utf-8")
            headers["Content-Type"] = ctype
        url = ("https://uploads.github.com" + path) if path.startswith("UPLOAD:") else ("https://api.github.com" + path)
        if path.startswith("UPLOAD:"):
            url = "https://uploads.github.com" + path[len("UPLOAD:"):]
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        with opener.open(req, timeout=300) as r:
            txt = r.read().decode("utf-8")
            return r.status, json.loads(txt) if txt else {}

    def get_or_create_release():
        try:
            _, rel = api("GET", f"/repos/{repo}/releases/tags/{tag}")
            # 已存在：确保是 pre-release（若误建为正式版则改回 pre-release）
            if not rel.get("prerelease"):
                api("PATCH", f"/repos/{repo}/releases/{rel['id']}", {"prerelease": True})
            return rel["id"]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        body = {
            "tag_name": tag,
            "target_commitish": sha,
            "name": f"LUMIX LUT Manager macOS Beta ({tag})",
            "body": (
                "## macOS 测试版（未经 Mac 实机人工验收）\n\n"
                "本预发布包由 GitHub Actions macOS runner 自动构建，并通过以下自动化测试：\n"
                "- `bake_s5l.py` 17³ / 33³ 烘焙测试（文件大小、魔数、CRC32 校验）\n"
                "- 后端 HTTP API 与模拟 SD 卡识别测试\n"
                "- PyInstaller 打包后的二进制 `--bake` 与真实窗口启动测试\n\n"
                "### 包含附件\n"
                "- `...-macos-arm64.dmg`：Apple Silicon（M1/M2/M3/M4 等）机型\n"
                "- `...-macos-x86_64.dmg`：Intel 芯片机型\n\n"
                "### 安装与首次打开\n"
                "1. 下载对应芯片的 `.dmg` 并打开，把 **LUMIX LUT Manager.app** 拖到「应用程序 (Applications)」文件夹。\n"
                "2. 本软件未购买苹果开发者证书（未做苹果公证），首次打开请**右键点击 App → 打开**；若仍提示已损坏/无法验证，可在终端执行：\n"
                "   ```\n"
                "   xattr -dr com.apple.quarantine \"/Applications/LUMIX LUT Manager.app\"\n"
                "   ```\n"
                "3. 首次读写 SD 卡时 macOS 会弹出「允许访问可移动卷宗」授权请求，请点击允许。\n"
                "4. 已知范围：「安装与维护（测试）」页依赖 Windows WinUSB，macOS 版已隐藏；本版专注 LUT 浏览、下载烘焙、改名、SD 卡管理与备份转移。\n"
            ),
            "draft": False,
            "prerelease": True,
        }
        try:
            _, rel = api("POST", f"/repos/{repo}/releases", body)
            return rel["id"]
        except urllib.error.HTTPError as e:
            if e.code == 422:   # 另一并发 job 已创建
                _, rel = api("GET", f"/repos/{repo}/releases/tags/{tag}")
                return rel["id"]
            raise

    rel_id = get_or_create_release()
    _, rel = api("GET", f"/repos/{repo}/releases/{rel_id}")
    for a in rel.get("assets", []):
        if a.get("name") == name:
            api("DELETE", f"/repos/{repo}/releases/assets/{a['id']}")

    data = fp.read_bytes()
    _, out = api("POST", f"UPLOAD:/repos/{repo}/releases/{rel_id}/assets?name={urllib.parse.quote(name)}",
                 data=data, raw=True, ctype="application/octet-stream")
    print("uploaded:", out.get("browser_download_url"), "size:", out.get("size"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

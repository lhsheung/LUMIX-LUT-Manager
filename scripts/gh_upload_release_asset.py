#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""向已存在的 GitHub Release 幂等上传附件，不修改 prerelease 标记。"""
from __future__ import annotations
import json, os, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path

def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GH_REPO", "lhsheung/LUMIX-LUT-Manager")
    tag = os.environ.get("RELEASE_TAG", "")
    fp = Path(sys.argv[1])
    assert token and tag, "GITHUB_TOKEN and RELEASE_TAG required"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def api(method, path, data=None, raw=False, ctype="application/json"):
        headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "LUMIX-LUT-Manager-CI"}
        body = None
        if data is not None:
            body = data if raw else json.dumps(data).encode("utf-8")
            headers["Content-Type"] = ctype
        url = ("https://uploads.github.com" + path[len("UPLOAD:"):]) if path.startswith("UPLOAD:") else ("https://api.github.com" + path)
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        with opener.open(req, timeout=300) as r:
            txt = r.read().decode("utf-8")
            return r.status, json.loads(txt) if txt else {}
    _, rel = api("GET", f"/repos/{repo}/releases/tags/{tag}")
    for a in rel.get("assets", []):
        if a.get("name") == fp.name:
            api("DELETE", f"/repos/{repo}/releases/assets/{a['id']}")
    _, out = api("POST", f"UPLOAD:/repos/{repo}/releases/{rel['id']}/assets?name={urllib.parse.quote(fp.name)}",
                 data=fp.read_bytes(), raw=True, ctype="application/octet-stream")
    print("uploaded to", tag, ":", out.get("browser_download_url"), "size:", out.get("size"), flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())

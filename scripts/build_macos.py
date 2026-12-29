#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 macOS（GitHub Actions runner）上构建 .app 与 .dmg。

前提：
- 运行环境必须是 macOS，已 `pip install pyinstaller pywebview`。
- 烘焙脚本已由 workflow 从 GitHub Actions Secret 还原到 lumen/luminol-build 路径：
  lumen = 项目根/luminol-build/Luminol/tools/bake_s5l.py
- 本脚本不打包任何 LUT 数据（遵守「不预载社区内容」红线）。

用法： python3 scripts/build_macos.py <macos-arm64|macos-x86_64>
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
BUILD = ROOT / "_build_mac"
DIST = ROOT / "dist" / "mac"


def run(cmd, **kw):
    print(">>", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def make_icns(out_icns: Path) -> None:
    # 优先用高清 PNG（docs/icon.png 如果太小则从本地 app.ico 取不到 mac 原生大小，先用现有 PNG）
    png = ROOT / "docs" / "icon.png"
    if not png.is_file():
        raise SystemExit("缺少图标源 docs/icon.png")
    iconset = BUILD / "AppIcon.iconset"
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir(parents=True)
    # macOS 自带 sips 生成各尺寸（源 PNG 较小则 sips 会放大，保证 icns 结构合规可用）
    sizes = [16, 32, 64, 128, 256, 512]
    for s in sizes:
        run(["sips", "-z", str(s), str(s), str(png), "--out", str(iconset / f"icon_{s}x{s}.png")])
        if s * 2 <= 1024:
            run(["sips", "-z", str(s * 2), str(s * 2), str(png), "--out", str(iconset / f"icon_{s}x{s}@2x.png")])
    run(["iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)])


def main() -> int:
    if sys.platform != "darwin":
        raise SystemExit("build_macos.py 只能在 macOS 上运行")

    plat_tag = sys.argv[1] if len(sys.argv) > 1 else (
        "macos-arm64" if platform.machine() == "arm64" else "macos-x86_64")
    target_arch = "arm64" if plat_tag == "macos-arm64" else "x86_64"
    import re
    m = re.search(r'^APP_VER\s*=\s*"([^"]+)"', (ROOT / "src" / "server.py").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("无法从 src/server.py 读取 APP_VER")
    version = m.group(1)
    app_name = "LUMIX LUT Manager"

    bake = ROOT / "luminol-build" / "Luminol" / "tools" / "bake_s5l.py"
    if not bake.is_file():
        raise SystemExit(f"未找到烘焙脚本 {bake}（请确认 CI 已从 Secret 还原）")

    out_dir = DIST / plat_tag
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    BUILD.mkdir(exist_ok=True)

    icns = BUILD / "app.icns"
    make_icns(icns)

    sep = os.pathsep   # macOS 是 ':'
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed", "--onedir",
        "--target-arch", target_arch,
        "--name", app_name,
        "--icon", str(icns),
        "--distpath", str(BUILD / "dist"),
        "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD / "spec"),
        "--paths", str(SRC),
        "--add-data", f"{SRC / 'web'}{sep}web",
        "--add-data", f"{SRC / 'app.ico'}{sep}.",
        "--add-data", f"{ROOT / 'luminol-build' / 'Luminol' / 'tools'}{sep}luminol-build/Luminol/tools",
        "--hidden-import", "webview.platforms.cocoa",
        str(SRC / "app_main.py"),
    ]
    run(cmd, cwd=str(ROOT))

    app_path = BUILD / "dist" / f"{app_name}.app"
    if not app_path.is_dir():
        raise SystemExit("PyInstaller 未产出 .app")

    # ad-hoc 签名（免费分发；先清旧签再深签所有内部二进制，保证 .app 在 Apple Silicon 上能跑）
    run(["codesign", "--force", "--deep", "--sign", "-", "--timestamp=none", str(app_path)])
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_path)])

    # 校验包内烘焙脚本确实存在（Contents/Resources 或 Contents/Frameworks）
    found_bake = list(app_path.rglob("bake_s5l.py"))
    found_web = list(app_path.rglob("app.html"))
    if not found_bake or not found_web:
        raise SystemExit(f".app 内缺少关键资源：bake={found_bake}, web={found_web}")
    print("bundle bake:", [str(p.relative_to(app_path)) for p in found_bake], flush=True)
    print("bundle web :", [str(p.relative_to(app_path)) for p in found_web], flush=True)

    # 准备 DMG staging：应用 + Applications 软链接（用户拖入即安装）
    staging = BUILD / f"staging-{plat_tag}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    run(["ditto", str(app_path), str(staging / f"{app_name}.app")])
    os.symlink("/Applications", staging / "Applications")

    dmg_name = f"LUMIX-LUT-Manager-v{version}-{plat_tag}.dmg"
    dmg_path = out_dir / dmg_name
    run(["hdiutil", "create", "-volname", f"LUMIX LUT Manager v{version}",
         "-srcfolder", str(staging), "-ov", "-format", "UDZO", str(dmg_path)])

    # 挂载测试，确认 DMG 可读且内容完整后卸载
    cp = subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", str(dmg_path)],
                        capture_output=True, text=True, check=True)
    print(cp.stdout, flush=True)
    mount_point = None
    for line in cp.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and "/Volumes/" in parts[-1]:
            mount_point = parts[-1].strip()
            break
    if not mount_point or not (Path(mount_point) / f"{app_name}.app").is_dir():
        raise SystemExit("DMG 挂载后找不到 .app")
    subprocess.run(["hdiutil", "detach", mount_point, "-quiet"], check=False)
    print(f"DMG ready: {dmg_path} ({dmg_path.stat().st_size} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

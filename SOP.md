# LUMIX LUT Manager 四版本发布 SOP

> 基于 **v1.5.4**（`src/server.py: APP_VER`、`installer.py: APP_VERSION` 必须一致）制作并发布 4 个安装包到**同一个正式 GitHub Release**。
> 仓库：`lhsheung/LUMIX-LUT-Manager`；本机项目根目录：`D:\Software\NEW ERA\wb data\2026-12-02-07-39-24\lumix-lut-manager`（下文简称 `ROOT`）。

## 一、四个发布产物

| # | 文件名 | 平台 | 构建环境 | 制作方式 |
|---|---|---|---|---|
| 1 | `LUMIX-LUT-Manager-v{VER}-setup.exe` | Windows 10/11 x64 安装版 | 本机 Windows | `_tmp/build_release.py` |
| 2 | `LUMIX-LUT-Manager-v{VER}-portable.zip` | Windows 10/11 x64 便携版 | 本机 Windows | 由第 1 步的 `LUMIX LUT Manager.exe` + `README.txt` + `LICENSE` 打 zip |
| 3 | `LUMIX-LUT-Manager-v{VER}-macos-arm64.dmg` | macOS 12+ Apple Silicon | GitHub Actions `macos-latest` | `scripts/build_macos.py macos-arm64` |
| 4 | `LUMIX-LUT-Manager-v{VER}-macos-x86_64.dmg` | macOS 12+ Intel | GitHub Actions `macos-15-intel` | `scripts/build_macos.py macos-x86_64` |

统一上传到 `https://github.com/lhsheung/LUMIX-LUT-Manager/releases/tag/v{VER}`（`prerelease: false`）。安装包**不进 git 仓库**，README 只放 Release 附件链接引用。

## 二、前置条件

1. **版本一致**：`src/server.py` 的 `APP_VER` 与 `installer.py` 的 `APP_VERSION` 同为当前版本号；`README.md` / `README.txt` 更新日志同步。
2. **本地 Python**：`D:\Software\Tool\python\python.exe`（Windows 构建用）。
3. **GitHub 凭据**：
   - `git:https://github.com`：普通 `repo` token，用于源码推送、Release 附件上传。
   - `LUMIX-LUT-Manager:github-workflow-token`：带 `repo + workflow` 的永久 OAuth token（存 Windows 凭据管理器，DPAPI 加密），**只有它能写 `.github/workflows/`**。GitHub 特别禁止缺 `workflow` scope 的 token 写 workflow 目录（Git Data / Contents / GraphQL 三条路全部拦截）。
   - 通用推送工具：`_ci_state/push_files.py`（在会话工作区 `_ci_state` 下，优先读永久凭据）。
4. **网络**：本机 `api.github.com` 直连正常，**必须绕过环境变量代理**：`urllib.request.build_opener(urllib.request.ProxyHandler({}))`。本机直连 `github.com` 主站会被 SNI 干扰，Device Flow 兜底通道为合法等价 SNI `github.com.` + 完整 CA 链校验并手动核对证书域名为 `github.com`（详见 `_ci_state/run_final_pipeline.py`）。
5. **Actions Secret**：`BAKE_S5L_B64`——`luminol-build/Luminol/tools/bake_s5l.py` 的 gzip+base64+libsodium 密封盒密文。`.gitignore` 排除 `luminol-build/`，CI 必须靠该 Secret 还原并核对 sha256 `7aa09ed51bd2f01874c49a60488db8917eba6c7746e181b744e389bee585cad2`，否则打出的包无法烘焙 S5L。

## 三、Windows 两个版本（本机）

### 3.1 构建安装版
```bash
"D:/Software/Tool/python/python.exe" _tmp/build_release.py
```
- 脚本会先执行 `app_main._patch_webview_browser_args()`（保证 WebView2 关 GPU 白屏保护生效），再打 onefile 主程序和安装器。
- 产物落在 `dist/v{VER}/`：`LUMIX LUT Manager.exe` 与 `LUMIX-LUT-Manager-v{VER}-setup.exe`。
- 本机有删除保护：同名旧文件由 `place()` 自动改名 `.old-<时间戳>` 留存，**不做删除**。

### 3.2 打便携版 zip
zip 结构（与 v1.5.3 一致）：
```
LUMIX-LUT-Manager-v{VER}-portable/
  LUMIX LUT Manager.exe        # 来自 dist/v{VER}/，与安装版同一二进制
  README.txt                   # 版本号改 v{VER}，Run 段写「解压直接运行，无需安装」
  LICENSE
```
压缩方式 `ZIP_DEFLATED`；产物 `dist/v{VER}/LUMIX-LUT-Manager-v{VER}-portable.zip`（约 27 MB）。

### 3.3 自检
- `python -m py_compile src/*.py scripts/*.py`
- `python scripts/test_platform.py`（本机 Windows 回归 25/25 全过，含烘焙 CRC、目录库、SD 卡备份恢复、HTTP 接口）
- 确认 `APP_VER` 与 `installer.APP_VERSION` 一致。

## 四、macOS 两个版本（GitHub Actions）

workflow：`.github/workflows/build-macos.yml`（已合入 `main`）。两个 job 并行跑各自 runner 池，避免互相排队。

### 4.1 触发
通过 GitHub API 触发（使用永久 workflow token）：
```python
POST /repos/lhsheung/LUMIX-LUT-Manager/actions/workflows/build-macos.yml/dispatches
{"ref": "main", "inputs": {"publish": true, "tag": "v{VER}"}}
```
- `build-arm64`：`macos-latest`（Apple Silicon 官方主推标签；`macos-14` 已退役，`macos-15` 公共池常因容量排队 15 分钟被取消）
- `build-intel`：`macos-15-intel`

### 4.2 CI 内部流程（每架构相同）
1. `actions/setup-python@v5`（3.12）→ 安装 `pywebview==6.2.1`、`pyinstaller>=6.10,<7`、`pyobjc`、`pyobjc-framework-WebKit`。
2. 从 `secrets.BAKE_S5L_B64` 还原 `bake_s5l.py` 并校验 sha256。
3. `python scripts/test_platform.py` + `scripts/smoke_mac_gui.py`：真 WKWebView 窗口、在线同步、`#labCards .hotcard` 真实卡片 > 0、三个页签渲染、JS 0 报错、按窗口 ID 截纯净图（排除 macOS TCC 弹窗遮挡）。
4. `python scripts/build_macos.py macos-arm64|macos-x86_64`：从 `src/server.py` 动态读 `APP_VER`，`sips`/`iconutil` 生成 `.icns` → PyInstaller `--windowed --onedir` → `codesign --force --deep --sign -` ad-hoc 签名 → 校验包内 `bake_s5l.py` 与 `web/` → `hdiutil create` 打 DMG（内含 `/Applications` 软链接）并挂载验证。
5. `scripts/test_frozen_app.py`：运行打包后 `.app` 二进制的 `--bake` 子模式 + 真实启动 HTTP 接口 + 模拟 SD 卡识别。
6. 上传测试报告与截图为 Actions Artifact；全过后 `scripts/gh_upload_release_asset.py "$DMG"` 幂等上传到 `inputs.tag` 指定的**已有正式 Release**（该文件**不修改 `prerelease` 标记**；旧脚本 `gh_upload_asset.py` 仅用于 beta pre-release，勿混用）。

### 4.3 已知坑
- PyInstaller 6 macOS `.app` 的纯数据文件可能在 `Contents/Resources` 而非 `_MEIPASS`，`src/compat.py` 已做多路径 `resource_path()` 兜底。
- macOS 未公证（不花 $99 开发者账号）：首次打开需**右键 → 打开**，或 `xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"`。
- 首次启动弹「允许查找本地网络上的设备」（本机 `127.0.0.1` 后端服务触发）、读写 SD 卡弹「可移动卷宗」授权，均点允许。
- 拉 Actions 日志/artifact 时 GitHub 返回 302 到 Azure 存储，**必须剥离 `Authorization` 头**，否则 Azure 报 401。

## 五、上传 Windows 两个包 & 更新 Release 正文

1. 上传到同一 Release `v{VER}`（幂等：先删同名旧附件再 POST `uploads.github.com/repos/.../releases/{id}/assets?name=...`）：
   - `dist/v{VER}/LUMIX-LUT-Manager-v{VER}-setup.exe`（约 37 MB）
   - `dist/v{VER}/LUMIX-LUT-Manager-v{VER}-portable.zip`（约 27.6 MB）
   - 参考脚本：`_tmp/release_154.py`（安装版）、`_tmp/add_portable_153.py`（便携版与正文说明）。
2. Release 正文用 `PATCH /repos/.../releases/{id}` 更新，保留 `prerelease: false`，写明四个附件、Windows 要求、macOS 首次打开说明与权限弹窗说明。

## 六、README 维护

只动两处，其余内容一字不改：
1. 顶部下载区：Windows 安装版下方放 macOS 引用块，两行分别指向 Apple Silicon (arm64) 与 Intel (x86_64) 附件，均指向 `releases/download/v{VER}/...`，附 Release 首次打开说明链接。不把安装包放进仓库。
2. 十语言「更新内容 → 新增」末尾同步加一条 macOS 适配说明，准确描述支持范围（「安装与维护」依赖 WinUSB 仅 Windows 提供）。
3. 首次使用须知独立存放在 `docs/FIRST_RUN.md`（macOS 未公证右键打开/xattr、本地网络与可移动卷宗权限、WinUSB 页隐藏，Windows WebView2 与数据目录，首次同步行为）；README **正文不追加章节**，仅在顶部 macOS 下载块用 `<a href="docs/FIRST_RUN.md">首次使用须知</a>` 引用该文件。

推送方式：Contents API `PUT /contents/README.md` 带当前 blob `sha`，`branch: main`。

## 七、发版验收清单

- [ ] `GET /repos/.../releases/tags/v{VER}` 的 `prerelease == false`
- [ ] 四个附件齐备，state 均为 `uploaded`，大小与 sha256 已记录
- [ ] GitHub Actions 两个 macOS job 均 `success`（25/25 单测 + GUI 有内容截图 + 打包后 `.app` 测试）
- [ ] `main` 分支包含合并后的跨平台源码、`.github/workflows/build-macos.yml`、`scripts/`、`src/compat.py`
- [ ] README 顶部四下载链接与十语言导航锚点可用、十语言内容一致、`docs/FIRST_RUN.md` 多语言须知同步、其他段落未改动
- [ ] `v1.5.3-macos-beta.1` 旧预发布保留不删，供历史回溯

## 八、v1.5.4 执行记录

- 基线：GitHub 三方合并 PR #3（`mac-port` → `main`，合并提交 `c56a7c46`），保留线上 v1.5.4 提交，纳入 macOS 跨平台源码。
- Windows setup.exe：本机 `15:18` 构建，37,069,883 B，已在 `v1.5.4` Release（`prerelease: false`）。
- Windows portable.zip：27,654,746 B，已上传 `v1.5.4` Release。
- macOS Intel DMG：`LUMIX-LUT-Manager-v1.5.4-macos-x86_64.dmg`，13,343,287 B，CI run `52473302643` `build-intel` 全绿后上传。
- macOS Apple Silicon DMG：`LUMIX-LUT-Manager-v1.5.4-macos-arm64.dmg`，12,556,612 B，CI run `52473302643` `build-arm64`（首次因公共 arm64 池容量取消，用 `POST /actions/jobs/{id}/rerun` 单 job 重试后全绿）自动上传。
- 验收：`v1.5.4` Release `prerelease: false`，四个附件齐备且 state 均为 `uploaded`。

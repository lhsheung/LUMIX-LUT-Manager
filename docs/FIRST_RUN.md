# 首次使用须知 / First-run notes

## macOS（未公证分发，无需付费开发者账号）

1. 打开 `.dmg`，把 **LUMIX LUT Manager.app** 拖到「应用程序 (Applications)」。首次打开请**右键点击 App → 打开**。若系统提示「已损坏 / 无法验证开发者」，在终端执行：
   ```bash
   xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"
   ```
2. 首次启动若弹出「允许 LUMIX LUT Manager 查找本地网络上的设备」，请点**允许**——程序只在 `127.0.0.1` 起本机服务承载界面，不会扫描局域网。
3. 首次读写 SD 卡时弹出的「允许访问可移动卷宗」也请点**允许**，否则无法写入 LUT / `_MAP.TXT`。
4. macOS 版隐藏「安装与维护」页（依赖 Windows WinUSB 驱动，仅 Windows 可用）；社区浏览下载、S5L 烘焙、本地 LUT 管理、SD 卡装机与备份转移均可用。

## Windows

- 安装版双击 `setup.exe` 即可（当前用户安装，无需管理员）；便携版解压后直接运行 `LUMIX LUT Manager.exe`。
- 需要 Microsoft Edge WebView2 运行时（Win11 自带，Win10 一般随 Edge 已装）。
- 配置、目录库与预览图缓存统一保存在 `%LOCALAPPDATA%\LuminolAssistant`，升级或卸载不会删除你自己 LUT 目录里的文件。

## 首次同步

- 首次进入「LUMIX 社区」会自动拉取目录（也可点「同步索引」）；预览图按本地缓存优先，只有新条目或来源换图才联网下载。

---

## English

**macOS** (ad-hoc signed, not notarized): drag the app to Applications, then **right-click → Open** on first launch. If macOS reports "damaged / cannot be verified", run `xattr -dr com.apple.quarantine "/Applications/LUMIX LUT Manager.app"`. Allow the "find devices on local networks" prompt (loopback `127.0.0.1` service only, no LAN scanning) and the "removable volumes" prompt when accessing an SD card. The "Installation and maintenance" tab depends on the Windows WinUSB driver and is hidden on macOS.

**Windows**: run `setup.exe` or unzip the portable build and launch `LUMIX LUT Manager.exe`. Requires Microsoft Edge WebView2 Runtime (bundled with Windows 11). Data and caches live in `%LOCALAPPDATA%\LuminolAssistant`.

**First sync**: the LUMIX Community tab fetches the index on first open (or click "Sync index"); preview images are cache-first.

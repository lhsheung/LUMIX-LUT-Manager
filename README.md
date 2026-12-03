<p align="center">
  <a href="#简体中文">简体中文</a> ·
  <a href="#繁體中文">繁體中文</a> ·
  <a href="#粵語">粵語</a> ·
  <a href="#english">English</a> ·
  <a href="#日本語">日本語</a>
</p>

<h1 align="center">LUMIX LUT Manager</h1>

<p align="center">
  <img src="docs/icon.png" width="120" height="120" alt="LUMIX LUT Manager">
</p>

<p align="center">
  面向松下 LUMIX 相机的 <b>LUT 管理工具</b>。它基于 <a href="https://github.com/LumiMod/Luminol">Luminol</a> 等第三方扩展固件所开放的能力，<br>
  把 <a href="https://lumix-base.jpn.panasonic.com/">LUMIX Lab</a> 社区的官方 LUT 资源接入本地，完成「浏览 → 筛选 → 下载 → 烘焙成机内 S5L → 装机」的闭环。
</p>

<p align="center">
  <a href="https://github.com/lhsheung/LUMIX-LUT-Manager/releases/latest/download/LUMIX-LUT-Manager-setup.exe"><b>⬇️ 下载安装版 · Download for Windows</b></a><br>
  <sub>Windows 10 / 11 x64 · 需要 Microsoft Edge WebView2</sub>
</p>

<p align="center">
  <sub>非官方项目，与 Panasonic 无关联 ｜ <a href="https://github.com/lhsheung/LUMIX-LUT-Manager">GitHub 仓库</a> ｜ <a href="https://github.com/lhsheung/LUMIX-LUT-Manager/releases">全部版本</a></sub>
</p>

---

## 简体中文

面向松下 LUMIX 相机的 **LUT 管理工具**。它基于 [Luminol](https://github.com/LumiMod/Luminol) 等第三方扩展固件所开放的能力，把 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社区的官方 LUT 资源接入本地，完成「浏览 → 筛选 → 下载 → 烘焙成机内 S5L → 装机」的闭环。

> 非官方项目，与 Panasonic 无任何关联。数据来自 LUMIX Lab 公开接口，本项目**不打包、不分发任何 LUT 文件**。

### v1.3.0 更新内容

- **LUT 收藏**：详情面板、列表星标、右键菜单均可收藏，侧栏「收藏」集中查看。
- **看该作者**：作者榜或详情面板一键列出该作者全部作品，筛选条显示作者头像。
- **作者榜头像**：作者榜显示社区头像。
- **发现页「最近更新」**：按收录时间展示最新入仓的 LUT。
- **排行默认方格**：进入排行页即为方格视图，可切回列表。
- **安装到 SD 卡**：详情、我的下载、右键菜单一键写入相机卡；本地有 S5L 直接复制，只有 .cube 时现场转换。
- **首次下载引导**：首次下载先选择「写入 SD 卡」或「只存下载文件夹」。
- **窗口尺寸**：默认 1600×1050，手动调整后自动记住。

### 功能

- **LUMIX 社区**
  - 发现：热门推荐（按下载量）、**随机探索**（仓库随机 + 换一批）、格调分类宫格（按真实`photo_style`分类）
  - 排行：**LUT 榜**（按下载量）/ **作者榜**（按作者总下载量）；列表 / 方格视图切换
  - **最近更新**：按收录时间展示最新入仓的 LUT
  - **收藏**：星标 / 右键收藏，侧栏「收藏」集中查看
  - **看该作者**：列出该作者全部作品，筛选条带作者头像
  - 筛选：来源 / 题材 / 格调 / 国家，多选 + 实时分面计数，可折叠
  - 搜索：标题 / 作者 / 简介，实时建议
  - 一键下载并烘焙入库，或直接**安装到 SD 卡**
- **LUT 管理**
  - 本地 S5L 列表、机内显示名改名、排序、删除、重建 `S5L.TXT`
  - **同步社区信息**（批量对齐格调 / 预览图 / 编号）、**一键改名**（格调 + 社区标题）
  - 导出对照表、格调标注
  - 下载件自动套用官方预览图（没有则用渐变占位）
- **下载即用**
  - 下载官方 `.cube` 后自动烘焙为相机可认的 `.S5L`
  - 机内显示名自动带格调前缀，例如 `STD-Autumn Dawn`
- **桌面原生窗口**
  - 基于 WebView2 的真正桌面窗口，不是浏览器套壳
- **数据即时拉取**
  - 首次启动自动从 LUMIX Lab 拉目录，之后按设置的频率增量更新
  - 打包内附带一份目录种子库，首次打开即可用

### 安装

下载 [`LUMIX-LUT-Manager-v1.3.0-setup.exe`](https://github.com/lhsheung/LUMIX-LUT-Manager/releases/download/v1.3.0/LUMIX-LUT-Manager-v1.3.0-setup.exe)，双击安装。默认装到
`%LOCALAPPDATA%\Programs\LUMIX LUT Manager`，并创建开始菜单 / 桌面快捷方式。
可在 Windows「应用和功能」中卸载。

### 使用

1. 打开后进「LUMIX 社区」，等待首次同步完成（或点「同步索引」）。
2. 「发现」看热门 / 随机探索 / 格调；「排行」按下载量看 LUT 榜 / 作者榜，可切换列表 / 方格；「筛选」按来源 / 题材 / 格调 / 国家过滤，可收起。
3. 选中一条 → 「下载 .cube」，会自动烘焙成 S5L 并排入本地槽位。
4. 「LUT 管理」里调整机内名字与顺序，可用「同步社区信息」批量补全资料、「一键改名」统一命名；把 `S5L.TXT` 和 `*.S5L` 拷到相机的 `LUT\` 目录即可。

> 机内 LUT 槽位上限受相机 / 固件限制（本项目按 `MAX_SD_LUTS` 与 `S5L.TXT` 清单管理）。
> 超过 100 个时必须依赖 `S5L.TXT` 清单，程序会自动重建。

### 环境

- Windows 10 / 11 x64
- 需要 Microsoft Edge **WebView2 运行时**（Win11 自带；Win10 一般随 Edge 已装）

### 参考 / 致谢

- **[MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch)** —— LUMIX Lab 社区客户端与本地目录库（同步、分面计数、检索排序、下载）均**忠实移植**自它。`catalog.db` 表结构、SQL 语义、`Api` 接口约定均以其源码为准。
- **[LumiMod/Luminol](https://github.com/LumiMod/Luminol)** —— 松下 DC-S5 / S5D 第三方扩展固件。S5L LUT 容器格式、插件机制、相机侧能力均来自它。
- **[changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs)** —— LUT 资源与格式参考。
- **[Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one)** —— 同源旧版固件整合，部分能力参考。
- **LUMIX Lab 官方接口**（公开、无鉴权）与 **松影俱乐部** 公开页面。

### 许可

MIT，见 [LICENSE](LICENSE)。

本项目仅用于个人学习，通过公开接口访问数据；不托管、不打包、不分发任何 LUT 文件，所有下载均直连官方接口。与 Panasonic 及 LUMIX Lab 无任何关联。「LUMIX」为 Panasonic 的商标，此处仅作描述性使用。

---

## 繁體中文

這是一套面向 Panasonic LUMIX 相機的 **LUT 管理工具**。它以 [Luminol](https://github.com/LumiMod/Luminol) 等第三方擴充固件所開放的能力為基礎，把 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社群的官方 LUT 資源接入本機，完成「瀏覽 → 篩選 → 下載 → 烘焙成機內 S5L → 裝機」的完整流程。

> 非官方專案，與 Panasonic 無任何關聯。資料來自 LUMIX Lab 公開介面，本專案**不打包、不分發任何 LUT 檔案**。

### v1.3.0 更新內容

- **LUT 收藏**：詳情面板、列表星標、右鍵選單均可收藏，側欄「收藏」集中查看。
- **看該作者**：作者榜或詳情面板一鍵列出該作者全部作品，篩選列顯示作者頭像。
- **作者榜頭像**：作者榜顯示社群頭像。
- **發現頁「最近更新」**：依收錄時間展示最新入庫的 LUT。
- **排行預設方格**：進入排行頁即為方格檢視，可切回列表。
- **安裝到 SD 卡**：詳情、我的下載、右鍵選單一鍵寫入相機卡；本機有 S5L 直接複製，只有 .cube 時現場轉換。
- **首次下載引導**：首次下載先選擇「寫入 SD 卡」或「只存下載資料夾」。
- **視窗尺寸**：預設 1600×1050，手動調整後自動記住。

### 功能

- **LUMIX 社群**
  - 探索：熱門推薦（依下載量）、風格分類宮格（依真實`photo_style`分類）
  - 排行：**LUT 榜**（依下載量）/ **作者榜**（依作者總下載量）
  - **最近更新**：依收錄時間展示最新入庫的 LUT
  - **收藏**：星標 / 右鍵收藏，側欄「收藏」集中查看
  - **看該作者**：列出該作者全部作品，篩選列帶作者頭像
  - 篩選：來源 / 題材 / 風格 / 國家，可多選 + 即時分面計數
  - 搜尋：標題 / 作者 / 簡介，即時建議
  - 一鍵下載並烘焙入庫
- **LUT 管理**
  - 本機 S5L 清單、機內顯示名稱改名、排序、刪除、重建 `S5L.TXT`
  - 匯出對照表、風格標註
  - 下載項目自動套用官方預覽圖（沒有則以漸層佔位）
- **下載即用**
  - 下載官方 `.cube` 後自動烘焙為相機可辨識的 `.S5L`
  - 機內顯示名稱自動加上風格前綴，例如 `STD-Autumn Dawn`
- **原生桌面視窗**
  - 以 WebView2 打造的真正桌面視窗，不是瀏覽器外殼
- **資料即時抓取**
  - 首次啟動自動從 LUMIX Lab 抓取目錄，之後依設定頻率增量更新
  - 安裝包內附一份目錄種子庫，首次開啟即可使用

### 安裝

下載 [`LUMIX-LUT-Manager-v1.3.0-setup.exe`](https://github.com/lhsheung/LUMIX-LUT-Manager/releases/download/v1.3.0/LUMIX-LUT-Manager-v1.3.0-setup.exe)，雙擊安裝。預設安裝到
`%LOCALAPPDATA%\Programs\LUMIX LUT Manager`，並建立開始功能表 / 桌面捷徑。
可在 Windows「應用程式與功能」中解除安裝。

### 使用

1. 開啟後進入「LUMIX 社群」，等待首次同步完成（或點「同步索引」）。
2. 「探索」看熱門 / 風格；「排行」依下載量看 LUT 榜 / 作者榜；「篩選」依來源 / 題材 / 風格 / 國家過濾。
3. 選取一筆 → 「下載 .cube」，會自動烘焙成 S5L 並排入本機槽位。
4. 在「LUT 管理」調整機內名稱與順序；把 `S5L.TXT` 與 `*.S5L` 複製到相機的 `LUT\` 目錄即可。

> 機內 LUT 槽位上限受相機 / 固件限制（本專案依 `MAX_SD_LUTS` 與 `S5L.TXT` 清單管理）。
> 超過 100 個時必須依賴 `S5L.TXT` 清單，程式會自動重建。

### 環境

- Windows 10 / 11 x64
- 需要 Microsoft Edge **WebView2 執行階段**（Win11 內建；Win10 通常隨 Edge 已安裝）

### 參考 / 致謝

- **[MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch)** —— LUMIX Lab 社群客戶端與本機目錄庫（同步、分面計數、檢索排序、下載）均**忠實移植**自它。`catalog.db` 表結構、SQL 語意、`Api` 介面約定均以其原始碼為準。
- **[LumiMod/Luminol](https://github.com/LumiMod/Luminol)** —— Panasonic DC-S5 / S5D 第三方擴充固件。S5L LUT 容器格式、外掛機制、相機端能力均來自它。
- **[changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs)** —— LUT 資源與格式參考。
- **[Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one)** —— 同源舊版固件整合，部分能力參考。
- **LUMIX Lab 官方介面**（公開、無驗證）與 **松影俱樂部** 公開頁面。

### 授權

MIT，見 [LICENSE](LICENSE)。

本專案僅供個人學習，透過公開介面存取資料；不託管、不打包、不分發任何 LUT 檔案，所有下載均直連官方介面。與 Panasonic 及 LUMIX Lab 無任何關聯。「LUMIX」為 Panasonic 的商標，此處僅作描述性使用。

---

## 粵語

呢個係一套專為 Panasonic LUMIX 相機而設嘅 **LUT 管理工具**。佢建基於 [Luminol](https://github.com/LumiMod/Luminol) 等第三方擴展固件開放嘅能力，將 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社群嘅官方 LUT 資源駁入本機，打通「瀏覽 → 篩選 → 下載 → 烘焙成機內 S5L → 裝機」嘅完整流程。

> 非官方項目，同 Panasonic 完全無關。資料嚟自 LUMIX Lab 公開接口，本項目**唔會打包、唔會分發任何 LUT 檔案**。

### v1.3.0 更新內容

- **LUT 收藏**：詳情面板、列表星標、右鍵選單都收藏得，側欄「收藏」集中睇。
- **睇嗰個作者**：作者榜或者詳情面板一撳就列出佢全部作品，篩選欄有作者頭像。
- **作者榜頭像**：作者榜顯示社群頭像。
- **發現頁「最近更新」**：按收錄時間展示最新入倉嘅 LUT。
- **排行預設方格**：入排行頁直接係方格，可以切返列表。
- **安裝到 SD 卡**：詳情、我的下載、右鍵選單一撳就寫入相機卡；本機有 S5L 直接複製，淨係得 .cube 就即場轉。
- **首次下載引導**：第一次下載先問你「寫入 SD 卡」定「淨係存下載資料夾」。
- **窗口尺寸**：預設 1600×1050，手動調完會記住。

### 功能

- **LUMIX 社群**
  - 發現：熱門推薦（按下載量）、格調分類宮格（按真實`photo_style`分類）
  - 排行：**LUT 榜**（按下載量）/ **作者榜**（按作者總下載量）
  - **最近更新**：按收錄時間展示最新入倉嘅 LUT
  - **收藏**：星標 / 右鍵收藏，側欄「收藏」集中睇
  - **睇嗰個作者**：列出佢全部作品，篩選欄有作者頭像
  - 篩選：來源 / 題材 / 格調 / 國家，可以多選 + 即時分面計數
  - 搜尋：標題 / 作者 / 簡介，即時建議
  - 一鍵下載再烘焙入庫
- **LUT 管理**
  - 本機 S5L 清單、改機內顯示名、排次序、刪除、重建 `S5L.TXT`
  - 匯出對照表、格調標註
  - 下載返嚟嘅會自動套用官方預覽圖（冇嘅話用漸變頂住）
- **下載即用**
  - 下載官方 `.cube` 之後自動烘焙成相機認得嘅 `.S5L`
  - 機內顯示名自動加格調前綴，例如 `STD-Autumn Dawn`
- **原生桌面窗口**
  - 用 WebView2 做嘅真正桌面窗口，唔係瀏覽器套殼
- **資料即時拉取**
  - 第一次開自動由 LUMIX Lab 拉目錄，之後按你設定嘅頻率增量更新
  - 安裝包入面跟一份目錄種子庫，第一次開就有得用

### 安裝

下載 [`LUMIX-LUT-Manager-v1.3.0-setup.exe`](https://github.com/lhsheung/LUMIX-LUT-Manager/releases/download/v1.3.0/LUMIX-LUT-Manager-v1.3.0-setup.exe)，雙擊安裝。預設裝去
`%LOCALAPPDATA%\Programs\LUMIX LUT Manager`，會幫你開開始選單 / 桌面捷徑。
可以喺 Windows「應用程式與功能」度解除安裝。

### 使用

1. 開咗之後入「LUMIX 社群」，等第一次同步完（或者撳「同步索引」）。
2. 「發現」睇熱門 / 格調；「排行」按下載量睇 LUT 榜 / 作者榜；「篩選」按來源 / 題材 / 格調 / 國家過濾。
3. 揀一條 → 「下載 .cube」，會自動烘焙成 S5L 再排入本機槽位。
4. 喺「LUT 管理」度調機內名字同次序；將 `S5L.TXT` 同 `*.S5L` 抄去相機嘅 `LUT\` 目錄就得。

> 機內 LUT 槽位上限睇相機 / 固件（本項目按 `MAX_SD_LUTS` 同 `S5L.TXT` 清單管理）。
> 過 100 個就一定要靠 `S5L.TXT` 清單，程式會自動重建。

### 環境

- Windows 10 / 11 x64
- 要 Microsoft Edge **WebView2 執行階段**（Win11 本身有；Win10 通常跟 Edge 已經裝咗）

### 參考 / 致謝

- **[MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch)** —— LUMIX Lab 社群客戶端同本機目錄庫（同步、分面計數、檢索排序、下載）都係**忠實移植**自佢。`catalog.db` 表結構、SQL 語意、`Api` 接口約定全部以佢源碼為準。
- **[LumiMod/Luminol](https://github.com/LumiMod/Luminol)** —— Panasonic DC-S5 / S5D 第三方擴展固件。S5L LUT 容器格式、插件機制、相機側能力都係出自佢。
- **[changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs)** —— LUT 資源同格式參考。
- **[Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one)** —— 同源舊版固件整合，部分能力參考。
- **LUMIX Lab 官方接口**（公開、免驗證）同 **松影俱樂部** 公開頁面。

### 授權

MIT，見 [LICENSE](LICENSE)。

本項目只作個人學習用途，透過公開接口攞資料；唔託管、唔打包、唔分發任何 LUT 檔案，所有下載都係直連官方接口。同 Panasonic 及 LUMIX Lab 完全無關。「LUMIX」係 Panasonic 嘅商標，呢度只係描述性使用。

---

## English

A **LUT management tool** for Panasonic LUMIX cameras. Built on the capabilities exposed by third-party custom firmware such as [Luminol](https://github.com/LumiMod/Luminol), it brings official LUT resources from the [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) community to your desktop, completing the whole loop: browse → filter → download → bake into in-camera S5L → install.

> Unofficial project, not affiliated with Panasonic in any way. Data comes from public LUMIX Lab APIs. This project does **not bundle or redistribute any LUT files**.

### What's New in v1.3.0

- **Favorites**: star LUTs from the detail panel, list rows or the context menu, and review them in the Favorites view.
- **View this creator**: list everything a creator published, with their avatar shown in the filter bar.
- **Creator avatars**: the creator board now shows community avatars.
- **Recently added**: a section on Discover ordered by when each LUT was first indexed.
- **Grid by default on Ranking**: opens in grid view; switch back to list anytime.
- **Install to SD card**: install from the detail panel, My Downloads or the context menu. Existing S5L files are copied; a .cube is converted on the spot.
- **First-download guide**: choose "write to SD card" or "keep the .cube only" on the first download.
- **Window size**: defaults to 1600×1050 and remembers manual resizing.

### Features

- **LUMIX Community**
  - Discover: trending picks (by downloads), style grid (grouped by the real `photo_style`)
  - Ranking: **LUT board** (by downloads) / **Creator board** (by total downloads)
  - **Recently added**: newest LUTs by index time
  - **Favorites**: star or right-click to favorite, collected in the Favorites view
  - **View this creator**: list a creator's works, with their avatar in the filter bar
  - Filter: source / genre / style / country, multi-select with live facet counts
  - Search: title / creator / description, with live suggestions
  - One-click download and bake into your library
- **LUT Management**
  - Local S5L list, rename in-camera titles, reorder, delete, rebuild `S5L.TXT`
  - Export mapping tables and style tags
  - Downloaded items automatically use the official preview image (gradient placeholder if none)
- **Ready to Use After Download**
  - Official `.cube` files are baked into camera-readable `.S5L` automatically
  - In-camera titles get a style prefix automatically, e.g. `STD-Autumn Dawn`
- **Native Desktop Window**
  - A real desktop window built on WebView2 — not a browser wrapper
- **Live Data Fetching**
  - Pulls the catalog from LUMIX Lab on first launch, then updates incrementally at your configured interval
  - Ships with a catalog seed database, so it works on first open

### Installation

Download [`LUMIX-LUT-Manager-v1.3.0-setup.exe`](https://github.com/lhsheung/LUMIX-LUT-Manager/releases/download/v1.3.0/LUMIX-LUT-Manager-v1.3.0-setup.exe) and run it. It installs to
`%LOCALAPPDATA%\Programs\LUMIX LUT Manager` by default and creates Start Menu / Desktop shortcuts.
You can uninstall it from Windows "Apps & features".

### Usage

1. Open the app and go to "LUMIX Community", then wait for the first sync (or click "Sync Index").
2. "Discover" shows trending / styles; "Ranking" shows the LUT board and creator board by downloads; "Filter" narrows by source / genre / style / country.
3. Select an item → "Download .cube". It is baked into S5L and placed into a local slot.
4. In "LUT Management", adjust in-camera titles and order; then copy `S5L.TXT` and `*.S5L` into the camera's `LUT\` folder.

> The number of in-camera LUT slots depends on the camera / firmware (this project manages it via `MAX_SD_LUTS` and the `S5L.TXT` manifest).
> Beyond 100 entries the `S5L.TXT` manifest is mandatory; the app rebuilds it automatically.

### Requirements

- Windows 10 / 11 x64
- Microsoft Edge **WebView2 Runtime** (bundled with Windows 11; usually already present on Windows 10 via Edge)

### Credits

- **[MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch)** — the LUMIX Lab client and local catalog (sync, facet counts, search & sorting, download) are **faithfully ported** from it. The `catalog.db` schema, SQL semantics, and `Api` conventions follow its source code.
- **[LumiMod/Luminol](https://github.com/LumiMod/Luminol)** — third-party custom firmware for the Panasonic DC-S5 / S5D. The S5L LUT container format, plugin mechanism, and camera-side capabilities all come from it.
- **[changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs)** — LUT resources and format reference.
- **[Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one)** — an earlier integration of the same firmware lineage; some capabilities referenced.
- **LUMIX Lab public APIs** (open, no auth) and public pages of **松影俱乐部** (Songying Club).

### License

MIT, see [LICENSE](LICENSE).

This project is for personal learning only. It accesses data through public APIs; it does not host, bundle, or redistribute any LUT files, and all downloads connect directly to the official APIs. Not affiliated with Panasonic or LUMIX Lab. "LUMIX" is a trademark of Panasonic and is used here descriptively only.

---

## 日本語

Panasonic LUMIX カメラ向けの **LUT 管理ツール**です。[Luminol](https://github.com/LumiMod/Luminol) などのサードパーティ製カスタムファームウェアが開放する機能を基盤に、[LUMIX Lab](https://lumix-base.jpn.panasonic.com/) コミュニティの公式 LUT リソースをローカルに取り込み、「閲覧 → 絞り込み → ダウンロード → カメラ内 S5L へ書き出し → 導入」までを一気通貫で行えます。

> 非公式プロジェクトであり、Panasonic とは一切関係ありません。データは LUMIX Lab の公開 API から取得しており、本プロジェクトは **LUT ファイルの同梱・再配布を一切行いません**。

### v1.3.0 更新内容

- **LUT お気に入り**：詳細パネル・一覧の星・右クリックメニューから登録でき、「お気に入り」でまとめて確認できます。
- **この作者を見る**：作者ランキングや詳細パネルから、その作者の全作品を一覧表示。フィルターバーに作者アイコンが表示されます。
- **作者ランキングのアイコン**：各作者のコミュニティアイコンを表示します。
- **「最近追加」**：登録日時の新しい順に表示するセクションを「検出」に追加しました。
- **ランキングはグリッドが既定**：グリッド表示で開き、いつでもリストに切り替えられます。
- **SD カードへインストール**：詳細パネル・マイダウンロード・右クリックメニューから書き込み可能。S5L があればコピー、.cube のみならその場で変換します。
- **初回ダウンロードの案内**：初回は「SD カードへ書き込む」か「.cube のみ保存」かを選択できます。
- **ウィンドウサイズ**：既定は 1600×1050。手動で変更すると記憶されます。

### 機能

- **LUMIX コミュニティ**
  - 発見：人気ランキング（ダウンロード数順）、スタイル別グリッド（実際の `photo_style` で分類）
  - ランキング：**LUT ランキング**（ダウンロード数順）/ **作者ランキング**（作者の総ダウンロード数順）
  - **最近追加**：登録日時の新しい順に表示
  - **お気に入り**：星・右クリックで登録し、「お気に入り」でまとめて確認
  - **この作者を見る**：作者の全作品を一覧表示、フィルターバーにアイコン
  - フィルタ：ソース / ジャンル / スタイル / 国、複数選択 + リアルタイムのファセット件数
  - 検索：タイトル / 作者 / 説明、リアルタイム候補表示
  - ワンクリックでダウンロードし、ライブラリへ書き出し
- **LUT 管理**
  - ローカル S5L 一覧、カメラ内表示名の変更、並べ替え、削除、`S5L.TXT` の再構築
  - 対応表の書き出し、スタイルタグ
  - ダウンロードした項目は公式プレビュー画像を自動適用（無い場合はグラデーションで代替）
- **ダウンロードしてすぐ使える**
  - 公式 `.cube` をダウンロードすると、カメラが認識できる `.S5L` へ自動変換
  - カメラ内表示名にはスタイル名が自動で付与されます（例：`STD-Autumn Dawn`）
- **ネイティブデスクトップウィンドウ**
  - WebView2 による本物のデスクトップウィンドウ。ブラウザのラッパーではありません
- **データの即時取得**
  - 初回起動時に LUMIX Lab からカタログを取得し、以降は設定した頻度で差分更新
  - カタログのシードデータを同梱しているため、初回起動からすぐ使えます

### インストール

[`LUMIX-LUT-Manager-v1.3.0-setup.exe`](https://github.com/lhsheung/LUMIX-LUT-Manager/releases/download/v1.3.0/LUMIX-LUT-Manager-v1.3.0-setup.exe) をダウンロードして実行してください。既定では
`%LOCALAPPDATA%\Programs\LUMIX LUT Manager` にインストールされ、スタートメニュー / デスクトップにショートカットが作成されます。
Windows の「アプリと機能」からアンインストールできます。

### 使い方

1. 起動して「LUMIX コミュニティ」を開き、初回同期の完了を待ちます（「インデックス同期」を押しても可）。
2. 「発見」で人気 / スタイルを確認、「ランキング」でダウンロード数順の LUT ランキング・作者ランキング、「フィルタ」でソース / ジャンル / スタイル / 国による絞り込みができます。
3. 項目を選んで「.cube をダウンロード」すると、自動で S5L に変換されローカルのスロットに配置されます。
4. 「LUT 管理」でカメラ内の名前と順序を調整し、`S5L.TXT` と `*.S5L` をカメラの `LUT\` フォルダへコピーすれば完了です。

> カメラ内 LUT スロット数はカメラ / ファームウェアによって制限されます（本プロジェクトは `MAX_SD_LUTS` と `S5L.TXT` マニフェストで管理します）。
> 100 件を超える場合は `S5L.TXT` マニフェストが必須で、アプリが自動的に再構築します。

### 動作環境

- Windows 10 / 11 x64
- Microsoft Edge **WebView2 ランタイム**が必要（Windows 11 は標準搭載、Windows 10 も Edge と共に導入済みのことがほとんどです）

### 謝辞

- **[MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch)** —— LUMIX Lab クライアントとローカルカタログ（同期、ファセット件数、検索・並べ替え、ダウンロード）は同プロジェクトから**忠実に移植**しています。`catalog.db` のスキーマ、SQL の意味論、`Api` の取り決めはすべてそのソースコードに準拠します。
- **[LumiMod/Luminol](https://github.com/LumiMod/Luminol)** —— Panasonic DC-S5 / S5D 向けサードパーティ製カスタムファームウェア。S5L LUT コンテナ形式、プラグイン機構、カメラ側の機能はすべてここに由来します。
- **[changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs)** —— LUT リソースとフォーマットの参考。
- **[Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one)** —— 同系統の旧版ファームウェア統合版。一部機能の参考。
- **LUMIX Lab 公式 API**（公開・認証不要）および **松影倶楽部** の公開ページ。

### ライセンス

MIT、[LICENSE](LICENSE) を参照。

本プロジェクトは個人の学習目的のみです。公開 API を通じてデータを取得しており、LUT ファイルの保管・同梱・再配布は行いません。ダウンロードはすべて公式 API へ直接接続します。Panasonic および LUMIX Lab とは一切関係ありません。「LUMIX」は Panasonic の商標であり、ここでは記述的な目的でのみ使用しています。

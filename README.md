# LUMIX LUT Manager
> 版本 **v1.0.2** ｜ 仓库 https://github.com/lhsheung/LUMIX-LUT-Manager ｜ by lhsheung
> 非官方项目，与 Panasonic 无关联 · Unofficial, not affiliated with Panasonic

[简体中文](#简体中文) ｜ [繁體中文](#繁體中文) ｜ [粤语](#粤语) ｜ [English](#english) ｜ [日本語](#日本語)

---

## 简体中文

面向松下 LUMIX 相机的本地 **LUT 管理桌面工具**。基于 [Luminol](https://github.com/LumiMod/Luminol) 等第三方扩展固件能力，把 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社区与松影俱乐部的 LUT 资源接入本地，打通「浏览选片 → 下载 → 写入相机」的完整流程。原生桌面窗口，不是浏览器套壳。

### 核心功能
- **发现**：热门推荐（按下载量）、格调分类宫格，一屏看清社区流行什么，点格调即可按风格筛选。
- **排行**：LUT 榜（按下载量）与作者榜（按作者总下载量），快速找到高人气素材和靠谱作者。
- **筛选 / 搜索**：按 来源 · 题材 · 格调 · 国家 任意组合筛选，带实时分面计数；支持标题 / 作者 / 简介关键词搜索与实时建议。
- **一键下载**：选中即下载，自动转成相机可直接使用的 S5L；机内显示名自动带格调前缀（如 `STD-Autumn Dawn`）。
- **LUT 管理**：本地槽位一目了然，改名、拖动排序、右键置顶 / 删除、多选、导出对照表、重建加载清单 `S5L.TXT`、显示官方预览图。
- **安装与维护**：内置 Luminol 固件的刷写步骤与日常维护指引（备份 EEPROM、配卡、解锁、刷入、救砖）。

### 安装
1. 下载 `LUMIX-LUT-Manager-v1.0.2-setup.exe`。
2. 双击安装（默认装到当前用户，**不需要管理员权限**）。
3. 安装完成后自动创建开始菜单 / 桌面快捷方式，并启动程序。

**系统要求**：Windows 10 / 11（x64）+ Microsoft Edge WebView2 运行时（Win11 自带；Win10 一般随 Edge 已装）。
> 首次启动需少量可用磁盘空间用于 WebView2 缓存，请确保系统盘不是 0 字节。

### 使用
1. 从开始菜单 / 桌面启动，首次打开会自动同步 LUMIX Lab 目录（约 30 秒，之后按设置频率更新）。
2. 在「发现 / 排行」浏览，或用「筛选」按来源 · 题材 · 格调 · 国家过滤。
3. 选中一条 → 「下载 .cube」，自动烘焙成 S5L 并排入本地槽位。
4. 「LUT 管理」里调整机内名与顺序；把 `S5L.TXT` 和 `*.S5L` 拷到相机的 `LUT\` 目录即可。

### 常见问题
- **格调显示 `VLOG` / `CNED2` / `709L` 这些代号？** 这是松下官方的格调代号（对应 Vivid / CineLike D2 / Like709 等），程序按官方原值显示，不做翻译。
- **窗口打不开 / 提示缺少 WebView2？** 安装 Microsoft Edge WebView2 运行时后重试；同时确认系统盘有可用空间。
- **不想要某个 LUT？** 「LUT 管理」里右键 → 删除，或选中后按 Del。
- **数据存在哪？如何卸载？** 数据在 `%LOCALAPPDATA%\LuminolAssistant`（卸载不删）；卸载走「设置 → 应用 → LUMIX LUT Manager」，或用安装目录里的 `Uninstall.cmd`。

---

## 繁體中文

面向松下 LUMIX 相機的本地 **LUT 管理桌面工具**。基於 [Luminol](https://github.com/LumiMod/Luminol) 等第三方擴展固件能力，將 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社群與松影俱樂部的 LUT 資源接入本地，打通「瀏覽選片 → 下載 → 寫入相機」的完整流程。原生桌面視窗，非瀏覽器外殼。

### 核心功能
- **發現**：熱門推薦（依下載量）、格調分類宮格，一屏看清社群流行什麼，點格調即可依風格篩選。
- **排行**：LUT 榜（依下載量）與作者榜（依作者總下載量），快速找到高人氣素材與可靠作者。
- **篩選 / 搜尋**：依 來源 · 題材 · 格調 · 國家 任意組合篩選，帶即時分面計數；支援標題 / 作者 / 簡介關鍵字搜尋與即時建議。
- **一鍵下載**：選中即下載，自動轉成相機可直接使用的 S5L；機內名稱自動帶格調前綴（如 `STD-Autumn Dawn`）。
- **LUT 管理**：本地槽位一目瞭然，改名、拖曳排序、右鍵置頂 / 刪除、多選、匯出對照表、重建載入清單 `S5L.TXT`、顯示官方預覽圖。
- **安裝與維護**：內建 Luminol 固件的刷寫步驟與日常維護指引（備份 EEPROM、配卡、解鎖、刷入、救磚）。

### 安裝
1. 下載 `LUMIX-LUT-Manager-v1.0.2-setup.exe`。
2. 雙擊安裝（預設裝到目前使用者，**不需要管理員權限**）。
3. 安裝完成後自動建立開始功能表 / 桌面捷徑，並啟動程式。

**系統需求**：Windows 10 / 11（x64）+ Microsoft Edge WebView2 執行階段（Win11 內建；Win10 通常隨 Edge 已安裝）。
> 首次啟動需少量可用磁碟空間作為 WebView2 快取，請確認系統碟不是 0 位元組。

### 使用
1. 從開始功能表 / 桌面啟動，首次開啟會自動同步 LUMIX Lab 目錄（約 30 秒，之後依設定頻率更新）。
2. 在「發現 / 排行」瀏覽，或用「篩選」依來源 · 題材 · 格調 · 國家過濾。
3. 選中一筆 → 「下載 .cube」，自動烘焙成 S5L 並排入本地槽位。
4. 在「LUT 管理」調整機內名稱與順序；將 `S5L.TXT` 與 `*.S5L` 複製到相機的 `LUT\` 目錄即可。

### 常見問題
- **格調顯示 `VLOG` / `CNED2` / `709L` 這些代號？** 這是松下官方格調代號（對應 Vivid / CineLike D2 / Like709 等），程式依官方原值顯示，不翻譯。
- **視窗打不開 / 提示缺少 WebView2？** 安裝 Microsoft Edge WebView2 執行階段後重試；並確認系統碟有可用空間。
- **不要某個 LUT？** 「LUT 管理」右鍵 → 刪除，或選中後按 Del。
- **資料存哪？如何卸載？** 資料在 `%LOCALAPPDATA%\LuminolAssistant`（卸載不刪）；卸載走「設定 → 應用 → LUMIX LUT Manager」，或用安裝目錄的 `Uninstall.cmd`。

---

## 粤语

呢個係松下 LUMIX 相機嘅本地 **LUT 管理桌面工具**。基於 [Luminol](https://github.com/LumiMod/Luminol) 等第三方擴展固件嘅能力，將 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社區同松影俱樂部嘅 LUT 資源接入本地，打通「睇片揀 → 下載 → 寫入相機」成條流程。係真正嘅桌面窗口，唔係瀏覽器殼。

### 核心功能
- **發現**：熱門推薦（按下載量）、格調分類宮格，一版睇晒社區興乜，撳格調就即刻按風格篩。
- **排行**：LUT 榜（按下載量）同作者榜（按作者總下載量），快手搵高人氣素材同靠譜作者。
- **篩選 / 搜尋**：按 來源 · 題材 · 格調 · 國家 任意組合篩，有即時分面計數；支援標題 / 作者 / 簡介關鍵字搜尋同即時建議。
- **一鍵下載**：揀中就下載，自動轉做相機用得到嘅 S5L；機內名自動帶格調前綴（例如 `STD-Autumn Dawn`）。
- **LUT 管理**：本地槽位一目瞭然，改名、拖動排序、右鍵置頂 / 刪除、多選、匯出對照表、重建 `S5L.TXT`、顯示官方預覽圖。
- **安裝同維護**：內置 Luminol 固件嘅刷寫步驟同日常維護指引（備份 EEPROM、配卡、解鎖、刷入、救磚）。

### 安裝
1. 下載 `LUMIX-LUT-Manager-v1.0.2-setup.exe`。
2. 雙擊安裝（預設裝喺目前使用者，**唔使管理員權限**）。
3. 裝完會自動整開始選單 / 桌面捷徑，然後開機。

**系統要求**：Windows 10 / 11（x64）+ Microsoft Edge WebView2 執行時（Win11 內置；Win10 通常跟 Edge 已經裝咗）。
> 第一次開要用少少磁碟空間做 WebView2 快取，請確保系統盤唔係 0 位元組。

### 點樣用
1. 喺開始選單 / 桌面開，第一次會自動同步 LUMIX Lab 目錄（大約 30 秒，之後按設定頻率更新）。
2. 喺「發現 / 排行」睇，或者用「篩選」按來源 · 題材 · 格調 · 國家過濾。
3. 揀中一條 → 「下載 .cube」，自動烘焙成 S5L 排入本地槽位。
4. 喺「LUT 管理」調機內名同次序；將 `S5L.TXT` 同 `*.S5L` copy 去相機 `LUT\` 目錄就用得。

### 常見問題
- **格調顯示 `VLOG` / `CNED2` / `709L` 呢啲代號？** 係松下官方格調代號（對應 Vivid / CineLike D2 / Like709 等），程式照官方原值顯示，唔翻譯。
- **窗口開唔到 / 話冇 WebView2？** 裝返 Microsoft Edge WebView2 執行時再試；同時睇下系統盤有冇位。
- **唔想要某個 LUT？** 「LUT 管理」右鍵 → 刪除，或者揀中撳 Del。
- **啲資料擺喺邊？點卸載？** 資料喺 `%LOCALAPPDATA%\LuminolAssistant`（卸載唔會刪）；卸載去「設定 → 應用 → LUMIX LUT Manager」，或者用安裝目錄嘅 `Uninstall.cmd`。

---

## English

A local **LUT management desktop tool** for Panasonic LUMIX cameras. Built on [Luminol](https://github.com/LumiMod/Luminol) custom firmware, it brings [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) community and Songying-club LUT resources to your desktop — browse, filter, download, and write straight to the camera. A native desktop window, not a browser shell.

### Highlights
- **Discover**: trending picks (by downloads) and a Photo-Style grid — see what's hot at a glance and click a style to filter.
- **Rank**: a LUT chart (by downloads) and a creator chart (by total downloads) to find popular assets and reliable authors.
- **Filter / search**: combine source · genre · style · country with live facet counts; keyword search across title / creator / description with suggestions.
- **One-click download**: pick an item and it's downloaded and auto-baked into a camera-ready S5L, with the style prefixed in the in-camera name (e.g. `STD-Autumn Dawn`).
- **LUT manager**: clear local slot list — rename, drag to reorder, right-click pin / delete, multi-select, export a cross-reference table, rebuild `S5L.TXT`, and show official preview thumbnails.
- **Install & maintenance**: built-in Luminol firmware flashing steps and upkeep guide (backup EEPROM, prep SD, unlock, flash, rescue).

### Install
1. Download `LUMIX-LUT-Manager-v1.0.2-setup.exe`.
2. Run it — installs for the current user, **no admin rights required**.
3. Start-Menu / Desktop shortcuts are created automatically, then the app launches.

**Requirements**: Windows 10/11 (x64) + Microsoft Edge WebView2 Runtime (built into Win11; usually present on Win10 via Edge).
> First launch needs a little free disk space for the WebView2 cache — make sure the system drive is not at 0 bytes.

### Usage
1. Launch from the Start Menu / Desktop; the catalog syncs LUMIX Lab automatically on first launch (~30s, then updates per your settings).
2. Browse in Discover / Rank, or use Filter by source · genre · style · country.
3. Select an item → **Download .cube**; it is baked into S5L and placed in a local slot.
4. In **LUT manager**, adjust the in-camera name and order; copy `S5L.TXT` and `*.S5L` to the camera's `LUT\` folder.

### FAQ
- **Why do styles show codes like `VLOG` / `CNED2` / `709L`?** Those are Panasonic's official Photo-Style codes (Vivid / CineLike D2 / Like709, etc.). The app shows the official values verbatim, no translation.
- **Window won't open / says WebView2 is missing?** Install the Microsoft Edge WebView2 Runtime and retry; also make sure the system drive has free space.
- **Remove a LUT?** In LUT manager, right-click → Delete, or select and press Del.
- **Where is my data / how to uninstall?** Data lives in `%LOCALAPPDATA%\LuminolAssistant` (kept on uninstall). Uninstall via Settings → Apps → LUMIX LUT Manager, or run `Uninstall.cmd` in the install folder.

---

## 日本語

Panasonic LUMIX カメラ向けのローカル **LUT 管理デスクトップツール**。[Luminol](https://github.com/LumiMod/Luminol) などのサードパーティ製カスタムファームウェアを前提に、[LUMIX Lab](https://lumix-base.jpn.panasonic.com/) コミュニティと松影クラブの LUT リソースを取り込み、「閲覧 → ダウンロード → カメラへ書き込み」までを一気通貫で行えます。ブラウザのラッパーではなく、ネイティブなデスクトップウィンドウです。

### 主な機能
- **発見（Discover）**：人気のおすすめ（ダウンロード数順）と写真スタイル別グリッド。流行がひと目で分かり、スタイルをクリックすればそのまま絞り込み。
- **ランキング**：LUT ランキング（ダウンロード数）とクリエイターランキング（合計ダウンロード数）で、人気素材と信頼できる作者を素早く発見。
- **フィルター / 検索**：ソース · ジャンル · スタイル · 国 を自由に組み合わせ（リアルタイムのファセット件数付き）。タイトル / 作者 / 説明のキーワード検索とサジェストに対応。
- **ワンクリックダウンロード**：選ぶだけでダウンロードし、カメラで使える S5L に自動変換。機内名にはスタイル接頭辞が付きます（例 `STD-Autumn Dawn`）。
- **LUT 管理**：ローカルスロットを一覧表示。名前変更、ドラッグで並べ替え、右クリックでピン留め / 削除、複数選択、対照表の書き出し、`S5L.TXT` の再構築、公式プレビュー画像の表示。
- **インストールとメンテナンス**：Luminol ファームウェアの書き込み手順と日常メンテのガイドを内蔵（EEPROM バックアップ、SD 準備、ロック解除、書き込み、レスキュー）。

### インストール
1. `LUMIX-LUT-Manager-v1.0.2-setup.exe` をダウンロード。
2. 実行してインストール（現在のユーザー向け、**管理者権限は不要**）。
3. スタートメニュー / デスクトップのショートカットが自動作成され、アプリが起動します。

**動作環境**：Windows 10/11（x64）+ Microsoft Edge WebView2 ランタイム（Win11 は標準搭載、Win10 は通常 Edge と共に導入済み）。
> 初回起動時、WebView2 キャッシュ用に少しの空き容量が必要です。システムドライブが 0 バイトになっていないか確認してください。

### 使い方
1. スタートメニュー / デスクトップから起動。初回は LUMIX Lab のカタログを自動同期します（約 30 秒、以降は設定した頻度で更新）。
2. 「発見 / ランキング」で閲覧、または「フィルター」でソース · ジャンル · スタイル · 国 を指定。
3. 項目を選んで **Download .cube**。S5L に自動変換され、ローカルスロットに配置されます。
4. 「LUT 管理」で機内名と並び順を調整。`S5L.TXT` と `*.S5L` をカメラの `LUT\` フォルダへコピーすれば完了です。

### よくある質問
- **スタイルが `VLOG` / `CNED2` / `709L` などのコードで表示される？** これは Panasonic 公式の写真スタイルコード（Vivid / CineLike D2 / Like709 など）です。アプリは公式値をそのまま表示し、翻訳はしません。
- **ウィンドウが開かない / WebView2 が無いと言われる？** Microsoft Edge WebView2 ランタイムを導入して再試行してください。システムドライブの空き容量も確認を。
- **LUT を消したい**：「LUT 管理」で右クリック → 削除、または選択して Del。
- **データの場所 / アンインストール方法**：データは `%LOCALAPPDATA%\LuminolAssistant`（アンインストールしても残ります）。「設定 → アプリ → LUMIX LUT Manager」またはインストール先の `Uninstall.cmd` から削除できます。

---

## 参考 / 致谢 · Credits

- [MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch) — LUMIX Lab community client & local catalog logic
- [LumiMod/Luminol](https://github.com/LumiMod/Luminol) — Panasonic DC-S5 / S5D custom firmware (S5L format & camera-side capability)
- [changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs) · [Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one) — references

## 免责 · Disclaimer

本项目仅用于个人学习，通过公开接口访问数据，不托管、不打包、不分发任何 LUT 文件。与 Panasonic 无关联；「LUMIX」为 Panasonic 商标，此处仅作描述性使用。
For personal learning only. Data is accessed through public endpoints; no LUT files are hosted, bundled or redistributed. Not affiliated with Panasonic. "LUMIX" is a trademark of Panasonic, used here descriptively only.

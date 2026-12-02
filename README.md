# LUMIX LUT Manager

> 版本：**v1.0.2** ｜ 仓库：<https://github.com/lhsheung/LUMIX-LUT-Manager> ｜ 非官方，与 Panasonic 无关联。

面向松下 LUMIX 相机的本地 **LUT 管理桌面工具**。基于 [Luminol](https://github.com/LumiMod/Luminol) 等第三方扩展固件能力，把 [LUMIX Lab](https://lumix-base.jpn.panasonic.com/) 社区与松影俱乐部等 LUT 资源接入本地，打通从浏览选LUT到写入相机的完整流程。

## 核心功能

- **发现**：热门推荐、按格调分类浏览，一屏看清社区里都在流行什么。
- **排行**：LUT 榜（按下载量）、作者榜（按作者总量），快速找到高人气素材。
- **筛选与搜索**：按来源 / 题材 / 格调 / 国家 任意组合筛选，支持关键词全文搜索。
- **一键下载**：选中即下载并转成相机可直接使用的 S5L，机内显示名自动带格调（如 `STD-Autumn Dawn`）。
- **LUT 管理**：本地列表一目了然，改名、拖动排序、置顶 / 删除，支持官方预览图。
- **安装与维护**：内置 Luminol 固件的安装与日常维护指引（备份、刷机、救砖）。

## 使用

1. 下载 **安装版**，双击运行。
2. 安装完成后从桌面或开始菜单启动。
3. 首次打开会自动同步社区目录，之后按设置频率更新。

> Windows 10 / 11（x64）。安装到 `%LOCALAPPDATA%\Programs\LUMIX LUT Manager`，可在「应用和功能」中卸载。

## 参考 / 致谢

- [MangDao/LumixLutSearch](https://github.com/MangDao/LumixLutSearch) —— LUMIX Lab 社区客户端与本地目录逻辑
- [LumiMod/Luminol](https://github.com/LumiMod/Luminol) —— 松下 DC-S5 / S5D 第三方扩展固件（S5L 格式与相机侧能力）
- [changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs)、[Lucas-Qh-Lai/lumix-s5-all-in-one](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one) —— 资源与能力参考

## 免责

本项目仅用于个人学习，通过公开接口访问数据，不托管、不打包、不分发任何 LUT 文件。与 Panasonic 无关联；「LUMIX」为 Panasonic 商标，此处仅作描述性使用。

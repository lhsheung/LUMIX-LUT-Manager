# Luminol 固件与配套文件

> ⚠️ **本目录只是编包当时的一份资料快照，可能已经落后于上游。**
> 刷机前请务必以 [Luminol 官方仓库](https://github.com/LumiMod/Luminol) 的最新 Release 与文档为准。

LUMIX LUT Manager 本身只是个**电脑端的 LUT 管理器**——它负责下载、转换、整理、往 SD 卡里写文件。
真正让相机认识 `S5L` 槽位、开放这些能力的是 **Luminol** 第三方扩展固件。

---

## 1. 上游（唯一权威来源）

| 项目 | 地址 | 说明 |
|---|---|---|
| Luminol 仓库 | <https://github.com/LumiMod/Luminol> | 源码、文档、Issue |
| Luminol Releases | <https://github.com/LumiMod/Luminol/releases> | 官方编译产物 |
| 适用机型 | DC-S5 / S5D | 其他机型请先确认兼容性 |

## 2. 本项目 Release 里的编译成品

作者（lhsheung）编译好的固件与配套文件，放在本项目的 Releases 页面：

- <https://github.com/lhsheung/LUMIX-LUT-Manager/releases>

> 同样**可能不是最新**。看到上游有更新时，优先用上游的。

## 3. 本程序实际用到的能力

对应 `src/server.py` 里的动作映射，全部依赖 Luminol 提供的 `deploy_sd.py` 与工具链：

| 能力 | 程序内动作名 | 作用 |
|---|---|---|
| 烘焙 S5L | `bake_s5l.py` | 把 `.cube` 转成相机认得的 `.S5L` 容器 |
| 槽位清单 | `S5L.TXT` | 槽位超过 100 个时，相机靠这份清单找文件 |
| 刷机首卡 | `stage-first-flash` | 制作首次刷机用的 SD 卡 |
| 插件同步 | `sync-mods` | 把 mods 同步到卡上 |
| SD 卡体检 | `audit` | 检查目录结构与文件完整性 |
| 救砖卡 | `make-rescue` | 需要官方固件 `S5___V29.bin` |

## 4. 相机 SD 卡目录约定

```
<SD 根>/
├── LUT/
│   ├── 001.S5L
│   ├── 002.S5L
│   ├── ...
│   ├── S5L.TXT        ← 槽位清单，本程序自动维护
│   └── _MAP.TXT       ← 本程序的内部映射（原始文件名 / 格调 / 来源）
└── ...
```

## 5. 风险提示

- 改固件、写固件都有**变砖风险**。动手前先备份 EEPROM 和原始 SD 卡内容。
- 本目录**不存放任何二进制固件**，避免过期文件被误刷。固件请自行从上游 Release 下载并校验。
- 本项目与 Panasonic、Luminol 上游均无隶属关系，也不对其内容负责。

---

*本文件由 LUMIX LUT Manager 维护，仅作索引与说明用途。*

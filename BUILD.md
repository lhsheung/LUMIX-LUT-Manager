# 构建说明

## 依赖

- Python 3.13（x64）
- `pip install pywebview pythonnet`（WebView2 原生窗口）
- `pip install pyinstaller`（打包）
- 可选：`bake_s5l.py`（来自 [Luminol](https://github.com/LumiMod/Luminol) 的 `tools/`，用于把 `.cube` 烘焙成相机 S5L）

## 开发运行

```bash
cd src
python app_main.py
```

## 打包

```bash
python -m PyInstaller --onefile --noconsole --name "LUMIX LUT Manager" \
  --icon src/app.ico \
  --add-data "src/web;web" \
  --add-data "src/app.ico;." \
  --add-data "src/cache/catalog.db;cache" \
  --add-data "path/to/bake_s5l.py;tools" \
  --collect-all webview --collect-all pythonnet --collect-all clr_loader \
  --hidden-import bottle --hidden-import proxy_tools \
  --exclude-module tkinter --exclude-module numpy \
  src/app_main.py
```

> 注意：`--add-data` 的源路径必须是绝对路径（用了 `--specpath` 时相对路径会解析到 `_build/` 下）。

## 数据位置

- 便携版：exe 同目录存在 `portable.txt` → 数据在 `cache/`
- 安装版：数据在 `%LOCALAPPDATA%\LuminolAssistant\cache`

## 说明

`src/cache/catalog.db` 是可选的**种子库**（打包时预先写入一份目录）。没有它也能跑，只是首次启动要等一次在线同步。

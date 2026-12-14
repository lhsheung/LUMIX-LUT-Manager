# -*- coding: utf-8 -*-
"""LUMIX LUT Manager 安装器。

打包：PyInstaller --onefile --noconsole --name "LUMIX-LUT-Manager-setup" \
        --icon src/app.ico --add-data "payload;payload" installer.py

安装：把 payload/ 完整复制到 %LOCALAPPDATA%\\Programs\\LUMIX LUT Manager，
      建桌面/开始菜单快捷方式，写「应用和功能」卸载项，装完启动。
卸载：installer.exe --uninstall（由注册表的 UninstallString 调用）。
"""
import ctypes
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

APP_NAME = "LUMIX LUT Manager"
APP_VERSION = "1.5.1"
PUBLISHER = "lhsheung"
URL = "https://github.com/lhsheung/LUMIX-LUT-Manager"
EXE_NAME = "LUMIX LUT Manager.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LUMIXLUTManager"


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)          # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def target_dir() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / APP_NAME


def msg(text: str, title: str = APP_NAME, icon: int = 0x40) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, icon)
    except Exception:
        pass


def make_shortcut(lnk: Path, target: Path) -> None:
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('" + str(lnk) + "');"
        "$s.TargetPath='" + str(target) + "';"
        "$s.WorkingDirectory='" + str(target.parent) + "';"
        "$s.IconLocation='" + str(target) + ",0';"
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   creationflags=0x08000000)


def write_uninstall_cmd(tgt: Path) -> Path:
    cmd = tgt / "Uninstall.cmd"
    script = (
        "@echo off\r\n"
        "if not \"%~1\"==\"--go\" (\r\n"
        "  copy /Y \"%~f0\" \"%TEMP%\\lumix_lut_uninstall.cmd\" >nul\r\n"
        "  start \"\" /min cmd /c \"\"%TEMP%\\lumix_lut_uninstall.cmd\" --go\"\r\n"
        "  exit /b\r\n"
        ")\r\n"
        "reg delete \"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LUMIXLUTManager\" /f >nul 2>nul\r\n"
        "del \"%USERPROFILE%\\Desktop\\LUMIX LUT Manager.lnk\" >nul 2>nul\r\n"
        "del \"%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\LUMIX LUT Manager.lnk\" >nul 2>nul\r\n"
        "rmdir /S /Q \"%LOCALAPPDATA%\\Programs\\LUMIX LUT Manager\"\r\n"
        "del \"%TEMP%\\lumix_lut_uninstall.cmd\" >nul 2>nul\r\n"
    )
    cmd.write_text(script, encoding="mbcs", errors="replace")
    return cmd


def write_registry(tgt: Path, uninst: Path) -> None:
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY)
    for name, val, typ in [
        ("DisplayName", APP_NAME, winreg.REG_SZ),
        ("DisplayVersion", APP_VERSION, winreg.REG_SZ),
        ("Publisher", PUBLISHER, winreg.REG_SZ),
        ("URLInfoAbout", URL, winreg.REG_SZ),
        ("DisplayIcon", str(tgt / EXE_NAME), winreg.REG_SZ),
        ("InstallLocation", str(tgt), winreg.REG_SZ),
        ("UninstallString", f'"{uninst}"', winreg.REG_SZ),
        ("NoModify", 1, winreg.REG_DWORD),
        ("NoRepair", 1, winreg.REG_DWORD),
    ]:
        winreg.SetValueEx(key, name, 0, typ, val)
    winreg.CloseKey(key)


def install() -> int:
    tgt = target_dir()
    payload = app_dir() / "payload"
    if not (payload / EXE_NAME).is_file():
        msg("安装包损坏：缺少程序文件。", icon=0x10)
        return 1
    try:
        tgt.mkdir(parents=True, exist_ok=True)
        for item in payload.iterdir():
            dst = tgt / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)

        exe = tgt / EXE_NAME
        make_shortcut(Path(os.environ["USERPROFILE"]) / "Desktop" / f"{APP_NAME}.lnk", exe)
        make_shortcut(Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk", exe)
        uninst = write_uninstall_cmd(tgt)
        write_registry(tgt, uninst)

        subprocess.Popen([str(exe)], cwd=str(tgt))
        return 0
    except Exception as e:
        msg(f"安装失败：{e}", icon=0x10)
        return 1


def uninstall() -> int:
    tgt = target_dir()
    try:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
        except OSError:
            pass
        for lnk in [
            Path(os.environ["USERPROFILE"]) / "Desktop" / f"{APP_NAME}.lnk",
            Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk",
        ]:
            try:
                lnk.unlink()
            except OSError:
                pass
        if tgt.exists():
            shutil.rmtree(tgt, ignore_errors=True)
        msg("已卸载。你的目录数据保留在 %LOCALAPPDATA%\\LuminolAssistant（如需清理请手动删除）。")
        return 0
    except Exception as e:
        msg(f"卸载失败：{e}", icon=0x10)
        return 1


def main() -> int:
    if "--uninstall" in sys.argv:
        return uninstall()
    return install()


if __name__ == "__main__":
    sys.exit(main())

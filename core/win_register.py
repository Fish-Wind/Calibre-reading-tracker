"""core/win_register.py — Windows“打开方式”菜单与桌面快捷方式注册（仅 HKCU，免管理员）。"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from typing import Tuple

APP_PROG_ID = "CalibreReadingTracker.Book"
APP_KEY_NAME = "CalibreReadingTracker.Launcher"
FRIENDLY_NAME = "Calibre 计时阅读"
SUPPORTED_EXTENSIONS: Tuple[str, ...] = (".epub", ".azw3", ".mobi", ".pdf", ".fb2", ".kfx", ".txt")


def _notify_shell_change() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
        except Exception:
            pass


def _resolve_python_runner() -> Path:
    py_exe = Path(sys.executable)
    pythonw = py_exe.with_name("pythonw.exe")
    return pythonw if pythonw.exists() else py_exe


def resolve_launch_command(app_dir: Path) -> Tuple[str, str]:
    runner = _resolve_python_runner()
    launcher_py = app_dir / "launcher.py"
    return f'"{runner}" "{launcher_py}" "%1"', f'"{runner}" "{launcher_py}"'


def register_open_with(app_dir: Path, icon_path: Path) -> None:
    if os.name != "nt":
        raise RuntimeError("此注册功能仅支持 Windows 系统。")
    import winreg

    open_cmd, _ = resolve_launch_command(app_dir)
    icon_str = f'"{icon_path}",0' if icon_path.exists() else ""

    for base in (rf"Software\Classes\{APP_PROG_ID}", rf"Software\Classes\Applications\{APP_KEY_NAME}"):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as key:
            winreg.SetValueEx(key, "FriendlyAppName", 0, winreg.REG_SZ, FRIENDLY_NAME)
            if base.endswith(APP_PROG_ID):
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, FRIENDLY_NAME)
        if icon_str:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\DefaultIcon") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, icon_str)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\shell\open") as key:
            winreg.SetValueEx(key, "FriendlyAppName", 0, winreg.REG_SZ, FRIENDLY_NAME)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\shell\open\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, open_cmd)

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\Applications\{APP_KEY_NAME}\SupportedTypes") as key:
        for ext in SUPPORTED_EXTENSIONS:
            winreg.SetValueEx(key, ext, 0, winreg.REG_SZ, "")
    for ext in SUPPORTED_EXTENSIONS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithProgids") as key:
            winreg.SetValueEx(key, APP_PROG_ID, 0, winreg.REG_NONE, b"")
    _notify_shell_change()


def _delete_reg_tree(root, subkey: str) -> None:
    import winreg
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_ALL_ACCESS) as key:
            while True:
                try:
                    _delete_reg_tree(root, rf"{subkey}\{winreg.EnumKey(key, 0)}")
                except OSError:
                    break
        winreg.DeleteKey(root, subkey)
    except OSError:
        pass


def unregister_open_with() -> None:
    if os.name != "nt":
        return
    import winreg
    for key_name in (APP_KEY_NAME, "CalibreReadingTracker.exe"):
        _delete_reg_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\Applications\{key_name}")
    _delete_reg_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{APP_PROG_ID}")
    for ext in SUPPORTED_EXTENSIONS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithProgids", 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, APP_PROG_ID)
        except OSError:
            pass
    _notify_shell_change()


def create_desktop_shortcut(app_dir: Path, icon_path: Path) -> Path:
    if os.name != "nt":
        raise RuntimeError("桌面快捷方式仅支持 Windows。")
    desktop = Path.home() / "Desktop"
    lnk_path = desktop / "Calibre 阅读账本.lnk"
    runner = _resolve_python_runner()
    arguments = f'"{app_dir / "launcher.py"}"'
    ps = (
        '$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{lnk_path}"); '
        f'$sc.TargetPath = "{runner}"; '
        f'$sc.Arguments = \'{arguments}\'; '
        f'$sc.WorkingDirectory = "{app_dir}"; '
        f'$sc.IconLocation = "{icon_path}"; '
        '$sc.Save()'
    )
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], check=True)
    return lnk_path

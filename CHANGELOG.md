# CHANGELOG

## v0.1.0 (2026-12-21)
- **统一版本号为 v0.1.0**，整理并清理项目以适合上传 GitHub。
- **新增严格只读 Calibre 书库读取模块**（`core/calibre_reader.py`）：使用 SQLite URI `mode=ro` 与 `PRAGMA query_only = ON` 安全读取 `metadata.db` 的书名、作者与标签，绝不写入或锁定 Calibre 书库；支持在「设置与系统集成」中手动指定或自动探测书库目录。
- **移除 EXE 打包方案**：删除 `打包成独立EXE.bat`，并清理 `launcher.py`、`core/watcher.py`、`core/win_register.py` 与 `打开阅读账本.bat` 中所有 PyInstaller / `.exe` 分支，统一为纯 Python 模块化运行。
- **删除旧版单文件遗留**：移除根目录不再使用的 `gui.py`、`storage.py`、`watcher.py`、`win_register.py`。
- **补全 GitHub `README.md`**：补充运行原理、只读安全说明、Calibre 兼容范围、快速开始、目录结构、隐私隔离与卸载指南。
- 保留原有模块化插件架构（`core/`、`ui/`、`features/`）与完整卸载工具（`core/uninstaller.py`、`tools/uninstall_cli.py`、`完全卸载.bat`）。

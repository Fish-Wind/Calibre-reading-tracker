# Calibre 计时阅读（CalibreReadingTracker）v0.1.0

一个不装 Calibre 插件、不改 Calibre 本体、**严格只读**访问 Calibre 书库 `metadata.db` 的轻量阅读计时器与可插拔阅读账本。

## 它是怎么运作的？

本项目**不打包成独立 EXE**，直接基于本机 Python + PyQt6 运行，采用外部“启动器套壳 + 只读元数据读取”方式工作：

1. **打开阅读账本**：双击 `打开阅读账本.bat` 或桌面快捷方式 `Calibre 阅读账本.lnk`（无参数运行 `launcher.py`），打开主窗口并自动加载 `features/` 下的玩法模块。
2. **计时阅读**：在 Windows 中右键电子书 → 打开方式 → **Calibre 计时阅读**（带文件路径参数运行 `launcher.py`），或从主窗口点击「打开电子书并计时」。程序会：
   - 优先以 **SQLite 严格只读模式**（`mode=ro` + `PRAGMA query_only = ON`）查询 Calibre 书库的 `metadata.db`，读取准确的书名、作者和标签；未命中时自动回退到 `.epub` 内部 OPF 元数据或文件名；
   - 剥离当前 Python / PyQt6 环境变量（防止与 Calibre 自带 Qt 冲突），通过命令行静默拉起原版 `ebook-viewer.exe`；
   - 在后台每 1 秒轮询阅读器进程状态，关闭阅读器（或达到单次计时上限）后，将本次时长写入**独立外部数据库**。

> **关于 Calibre 安全（只读原则）**：程序绝不会向 Calibre 的 `metadata.db` 写入、修改或加写锁，只会在你自己的独立目录（默认 `%APPDATA%\CalibreReadingTracker\`）维护 `reading_tracker.sqlite` 和 `config.json`。

## 兼容范围

- **Calibre 阅读器版本**：代码未写死任何版本号。只要支持命令行 `ebook-viewer.exe <电子书路径>` 启动并在窗口关闭后退出的版本（安装版或 Portable 便携版）均可使用。
- **自动探测路径**：系统 `PATH`，以及 Windows 常见路径（`C:\Program Files\Calibre2`、`C:\Program Files (x86)\Calibre2`、`D:\Calibre2`、`D:\Calibre Portable\Calibre`、`C:\Calibre Portable\Calibre`）。其他位置可在「设置与系统集成」中手动指定。
- **支持格式**：`.epub`、`.azw3`、`.mobi`、`.pdf`、`.fb2`、`.kfx`、`.txt`。
- **已知限制**：若阅读器启用了单实例转交（新进程打开后立刻把书交给已有窗口并退出），当前基于进程退出的计时方式会误判阅读结束。

## 快速开始（Windows）

环境要求：Python 3.10+。

1. 双击 **`安装到打开方式和桌面.bat`**（自动执行 `pip install -r requirements.txt`、在当前用户注册表 `HKCU` 添加右键“打开方式”、并创建桌面快捷方式，**无需管理员权限**）。
2. 双击桌面 **Calibre 阅读账本**（或目录内的 `打开阅读账本.bat`）。
3. 进入「设置与系统集成」，确认：
   - **Calibre 阅读器路径**（`ebook-viewer.exe`）
   - **Calibre 书库目录（只读）**（可选，包含 `metadata.db` 的目录）
   - **独立隐私数据目录**（默认 `%APPDATA%\CalibreReadingTracker\`）
4. 之后右键任意电子书 → 打开方式 → **Calibre 计时阅读** 即可自动计时。

> 提示：桌面快捷方式与右键菜单指向当前源码目录，请勿随意移动或删除该文件夹；移动后重新运行一次 `安装到打开方式和桌面.bat` 即可。

## 目录结构

```text
CalibreReadingTracker/
├── launcher.py                 # 无状态启动总入口（Python 直接运行）
├── requirements.txt            # 依赖清单（PyQt6）
├── assets/                     # 应用图标
├── core/                       # 底层单职责小模块
│   ├── config.py               # 外部配置与路径探测
│   ├── calibre_reader.py       # Calibre metadata.db 严格只读读取
│   ├── models.py               # 数据结构与格式化
│   ├── store.py                # 独立 SQLite 阅读记录存储
│   ├── exporter.py             # Markdown / CSV 报告导出
│   ├── watcher.py              # 环境变量净化与阅读器进程计时
│   ├── win_register.py         # Windows HKCU 右键与桌面快捷方式
│   ├── feature_loader.py       # 可插拔玩法模块自动加载器
│   └── uninstaller.py          # 完整卸载逻辑
├── ui/                         # 轻量化 PyQt6 主界面外壳
│   ├── main_window.py
│   ├── calendar_widget.py
│   ├── dialogs.py
│   └── worker.py
├── features/                   # 可插拔玩法目录（删掉或加 _ 前缀即可关闭）
│   ├── ledger_tab.py           # 日历热力图与可编辑阅读账本
│   ├── ranking_tab.py          # 排行榜与完结状态切换
│   └── bookshelf_3d/           # 3D 互动书架（HTML / CSS / JS / builder）
├── tools/
│   ├── pack_code_only.py       # 打包纯源码（自动剔除隐私数据）
│   └── uninstall_cli.py        # 交互式完整卸载入口
├── 安装到打开方式和桌面.bat
├── 打开阅读账本.bat
├── 卸载右键入口.bat
├── 完全卸载.bat
└── 打包纯源码_不含隐私.bat
```

## 隐私与源码分离

- 源码目录**绝不保存**你的真实书库、阅读数据库、个人备注或配置。
- 需要备份或分享代码前，可双击 `打包纯源码_不含隐私.bat`，自动过滤 `.sqlite / .db / config.json / bookshelf_3d.html / .csv / .zip` 等一切私人或临时文件。

## 卸载方式

- **仅移除右键入口**：双击 `卸载右键入口.bat`。
- **完整卸载**：双击 `完全卸载.bat`（移除右键入口与桌面快捷方式，并可自选是否删除外部阅读数据目录；默认保留）。

## Roadmap

- `v0.1.x`：持续打磨 3D 书架互动、摆书物理/动画与更多好玩的小玩法模块。

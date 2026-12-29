# Calibre 计时阅读（CalibreReadingTracker）v0.1.0

一个不装 Calibre 插件、不改 Calibre 本体、**严格只读**访问 Calibre 书库 `metadata.db` 的轻量阅读计时器与可插拔阅读账本。

## 它是怎么运作的？

本项目**不打包成独立 EXE**，直接基于本机 Python + PyQt6 运行，采用外部“启动器套壳 + 只读元数据读取”方式工作：

1. **打开阅读账本**：双击 `打开阅读账本.bat`（或运行 `python launcher.py`），打开主窗口并自动加载 `features/` 下的玩法模块。
2. **计时阅读与日常记账**：支持以下核心入口：
   - **书库选书（推荐）**：点击主窗口「书库选书」，自由选择或切换 Calibre 书库目录（自动只读校验 `metadata.db`），直接浏览并搜索书目、选择格式后拉起 `ebook-viewer.exe` 阅读（不复制原书、不写入原书库），也可点击「+ 加入想读」编辑信息后登记到想读清单。
   - **直接打开文件**：点击主窗口「打开电子书并计时」（或通过命令行带文件路径参数运行 `launcher.py`）。
   - **新增补录与预登记想读**：点击主窗口「+ 新增补录」录入纸质书或离线阅读记录；新增时将状态选为 `想读` 或直接点击「加入想读清单」，无需填写阅读时间与时长，编辑完书名/作者/标签/备注即可存入独立想读清单。
   - **按书按日合并与明细管理**：在「日历与账本」页支持一键切换「按书按日合并」与逐条明细视图（偏好自动保存）；多条记录的合并行双击或编辑可进入当日明细弹窗逐条修改/删除，删除时提供单条管理或批量删除当日记录的确认选项。
   - **状态精简与存档刷新**：阅读状态统一精简为 `在读` / `读完` / `想读`（自动兼容历史库中的旧状态）；顶部工具栏提供「刷新存档」按钮（快捷键 `F5`），可重新读取本地配置与 SQLite 存档并刷新所有统计与标签页。
   程序会：
   - 优先以 **SQLite 严格只读模式**（`mode=ro` + `PRAGMA query_only = ON`）查询 Calibre 书库的 `metadata.db`，读取准确的书名、作者、标签与书籍标识；
   - 对 Windows 路径进行大小写与分隔符归一化，并明确区分三种诊断状态：**库内命中 (`library_hit`)**、**库外安全回退 (`outside_library`)**、**库损坏/不可读 (`library_error`)**，未命中时自动回退到 `.epub` 内部 OPF 元数据或文件名；
   - 剥离当前 Python / PyQt6 环境变量（防止与 Calibre 自带 Qt 冲突），通过命令行静默拉起原版 `ebook-viewer.exe`；
   - 对同一本书进行重复拉起去重；在启动、运行（每 30 秒心跳）与退出时实时维护 `SessionRecord`（含起止时间、时长、书库归属与书籍标识），关闭阅读器或达到单次上限后落库，低于最短阈值的临时记录自动清理。

> **关于 Calibre 安全（只读原则）**：程序绝不会向 Calibre 的 `metadata.db` 写入、修改或加写锁，只会在你自己的独立目录（默认 `%APPDATA%\CalibreReadingTracker\`）维护 `reading_tracker.sqlite`、`config.json` 与封面贴图缓存 `book_assets/`。

## 兼容范围

- **Calibre 阅读器版本**：代码未写死任何版本号。只要支持命令行 `ebook-viewer.exe <电子书路径>` 启动并在窗口关闭后退出的版本（安装版或 Portable 便携版）均可使用。
- **自动探测路径**：系统 `PATH`，以及 Windows 常见路径（`C:\Program Files\Calibre2`、`C:\Program Files (x86)\Calibre2`、`D:\Calibre2`、`D:\Calibre Portable\Calibre`、`C:\Calibre Portable\Calibre`）。其他位置可在「设置与系统集成」中手动指定。
- **支持格式**：`.epub`、`.azw3`、`.mobi`、`.pdf`、`.fb2`、`.kfx`、`.txt`。
- **已知限制**：若阅读器启用了单实例转交（新进程打开后立刻把书交给已有窗口并退出），当前基于进程退出的计时方式会误判阅读结束。

## 快速开始（Windows）

环境要求：Python 3.10+。

1. 在项目目录执行 `pip install -r requirements.txt` 安装依赖（`PyQt6`、`Pillow`、`numpy`）。
2. 双击目录内的 **`打开阅读账本.bat`**（或命令行运行 `python launcher.py`）启动主窗口。
3. 进入「设置与系统集成」，确认：
   - **Calibre 阅读器路径**（`ebook-viewer.exe`）
   - **Calibre 书库目录（只读）**（可选，包含 `metadata.db` 的目录）
   - **独立隐私数据目录**（默认 `%APPDATA%\CalibreReadingTracker\`）
4. 推荐点击主窗口 **「书库选书」** → **「选择/切换书库...」** 定位你的 Calibre 书库目录，校验通过后双击书目或点击「启动阅读并计时」即可自动记账；也可点击「打开电子书并计时」选择任意库外电子书。
5. （可选）环境变量支持：`CALIBRE_TRACKER_DATA_DIR` 指定独立数据目录，`CALIBRE_LIBRARY_DIR` 指定默认 Calibre 书库目录。

## 验证命令

```powershell
# 语法编译检查
python -m py_compile launcher.py core\*.py ui\*.py features\*.py

# 运行自动化单元测试（无头 PyQt6，使用临时目录，不触碰真实存档）
$env:QT_QPA_PLATFORM='offscreen'; python -m unittest discover -s tests -v

# 只读书库列表 / 库内命中 / 库外回退 / 损坏库诊断冒烟检查
python -c "from core.calibre_reader import validate_calibre_library, list_library_books_with_diagnostics, lookup_book_meta_with_diagnostics; print('reader module OK')"
```

## 目录结构

```text
CalibreReadingTracker/
├── launcher.py                 # 无状态启动总入口（Python 直接运行）
├── requirements.txt            # 依赖清单（PyQt6 / Pillow / numpy）
├── assets/                     # 应用图标与 3D 书架参数（bookshelf_params.json）
├── core/                       # 底层单职责小模块
│   ├── config.py               # 外部配置读取/重载与路径探测
│   ├── calibre_reader.py       # Calibre metadata.db 严格只读读取
│   ├── book_assets.py          # 只读封面与元数据提取、三面贴图生成与缓存
│   ├── models.py               # 阅读记录、按书按日汇总与想读书单数据模型
│   ├── store.py                # 独立 SQLite 阅读记录与想读清单存储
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
│   ├── ledger_tab.py           # 日历热力图、按书按日合并与可编辑阅读账本
│   ├── ranking_tab.py          # 排行榜与读完状态切换
│   ├── wishlist_tab.py         # 想读清单（独立预登记书单、进度对照与一键开读）
│   └── bookshelf_3d/           # 3D 互动书架（HTML / CSS / JS / builder / vendor/three.min.js）
├── tests/                      # 自动化单元测试（合并展示、状态精简、存档刷新与想读清单）
│   ├── test_daily_book_merge.py
│   └── test_wishlist.py
├── tools/
│   └── uninstall_cli.py        # 交互式完整卸载入口
└── 打开阅读账本.bat
```

## 隐私与源码分离

- 源码目录**绝不保存**你的真实书库、阅读数据库、个人备注或配置。
- 仓库通过 `.gitignore` 严格忽略 `.sqlite / .db / config.json / bookshelf_3d.html / book_assets/ / .csv / .zip` 等私人或临时文件，日常可直接复制或通过 Git 同步代码。

## 卸载方式

- **直接删除**：删除项目文件夹即可。
- **清理阅读数据（可选）**：如需一并删除历史记录、配置与封面缓存，手动删除 `%APPDATA%\CalibreReadingTracker\`。

## Roadmap

- `v0.1.x`：持续打磨 3D 书架互动、摆书物理/动画与更多好玩的小玩法模块。

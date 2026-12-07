# Desktop Basketball Pet（桌面图标蔡徐坤 - Win64 纯视觉组合动画版）

一个轻量级 Windows 10/11 (Win64) 桌面趣味工具：打开小巧控制窗，点击 **【▶ 开始】** 后，软件会非破坏性地临时隐藏原桌面图标并读取桌面上的**全部图标图案**，在透明且**鼠标点击穿透**的置顶悬浮层上飞入聚集，**1:1 复刻 Bilibili `BV15g411r7Av` 24 秒背带裤打篮球与经典舞蹈动作**，并将选中的桌面图标直接作为无边框篮球在掌心间运球、绕颈、背传与踢球互动！

> **零桌面破坏设计**：采用“原桌面 `SysListView32` 窗口临时隐藏 + 悬浮层图标马赛克聚集/归位动画”方案，**不重启 `explorer.exe`、不修改注册表、不破坏真实桌面图标坐标，也不挑系统“自动排列图标 / 将图标与网格对齐”设置**；点击 **【⏸ 暂停】** 或 **【↺ 一键复原】** 会先播放 `0.85s` 图标平滑散开归位动画再恢复桌面图标显示，再次点击 **【↺ 一键复原】** 或按下全局热键 `Ctrl+Alt+R` 可立即强行停动画并复原。

---

## 核心特性

- **全图标飞入组合（1:1 复刻 `BV15g411r7Av`）**：
  - 银灰中分头、黑色高领毛衣 + 银牌吊坠、白色背带裤（10.4s–23.2s 自动滑落右肩带）、灰调长裤与黑靴；
  - 42 通道立方 Hermite 样条插值 + 掌心锚定物理接触（运球砸地、胯下换手、绕颈接球、背后换手、高抛甩手、180° 转身铁山靠、高踢腿踢球接球、抖肩收尾），24 秒无缝循环；
  - 支持在下拉框任选一个桌面图标（或默认经典篮球）作为手里**无框纯图标**篮球。
- **高性能低占用绘制**：
  - 桌面图标目录单次扫描建索引与 `QIcon` 复用缓存（避免重复遍历桌面目录）；
  - 稳态图块预烘焙缓存（`30×30` 合成缓存）+ `bisect` 关键帧定位与零字典分配热点路径。
- **Win64 多重安全兜底**：
  1. **只读环境与坐标保障**：声明 `Per-Monitor V2` DPI 感知，支持多屏偏移与 64 位对齐 `LVITEMW`（88 字节）跨进程内存读写；
  2. **显隐防丢锁 + 历史快照自愈**：隐藏桌面图标时写入 `icon_visibility.lock`，异常退出后下次启动或执行 `--restore` 自动恢复显示，并自动处理遗留 `icon_backup.json`；
  3. **多级紧急恢复**：`Ctrl+Alt+R`（冲突自动降级 `Ctrl+Shift+F9` / `Alt+Shift+F10`）、`atexit` / `sys.excepthook` / `SIGINT`/`SIGTERM` 钩子，以及命令行 `--restore`。

---

## 项目结构

```text
DesktopBasketballPet/
├── .github/workflows/
│   └── build-exe.yml                 # GitHub Actions：语法校验、Win64 自动打包与 Tag Release 发布
├── assets/                           # 素材目录（可放 bgm.mp3/.wav 等音频及可选 app.ico 打包图标）
├── src/
│   └── desktop_basketball_pet/       # 标准 PEP 621 src-layout 分层包结构
│       ├── __init__.py
│       ├── __main__.py               # python -m desktop_basketball_pet 入口
│       ├── cli.py                    # 参数解析（GUI / --check / --restore）与路径定位
│       ├── core/
│       │   ├── assets.py             # 音频素材扫描、桌面图标批量索引提取与缓存
│       │   ├── audio.py              # 循环 BGM 播放器（QtMultimedia + winsound 回退）
│       │   └── choreography.py       # BV15g411r7Av 24s 42 通道关键帧与掌心锁球编排
│       ├── ui/
│       │   ├── main_window.py        # 紧凑控制窗 UI（390×285）、缓存调度与一键复原
│       │   └── overlay.py            # 透明点击穿透悬浮层、预烘焙图块渲染与还原动画
│       └── win32/
│           ├── desktop_icons.py      # Win64 SysListView32 发现、显隐控制与统一恢复
│           └── hotkey_guard.py       # Win32 WM_HOTKEY 全局热键与异常退出守卫
├── .gitignore
├── LICENSE                           # MIT License
├── pyproject.toml                    # 项目元数据、依赖、pytest 与 ruff 配置
├── README.md
├── run.bat                           # 【根目录】双击或命令行直接源码启动
├── 一键生成EXE.bat                   # 【根目录】双击全中文自动打包，直接在根目录生成 EXE
└── DesktopBasketballPet.exe          # 【根目录】打包生成的单文件程序（本地构建，不入库）
```

---

## 快速运行（Win64）

```powershell
# 1. 直接双击或命令行通过源码启动控制窗
.\run.bat

# 2. 只读预检桌面 SysListView32 环境（不改动任何图标或状态）
.\run.bat --check

# 3. 命令行无界面紧急恢复桌面图标显示与备份位置
.\run.bat --restore
```

也可直接双击根目录的 **[DesktopBasketballPet.exe](DesktopBasketballPet.exe)**（或从 Releases 下载），命令行应急恢复可执行 `DesktopBasketballPet.exe --restore`。

---

## 自定义素材（`assets/`）

- **循环 BGM**：放入 `assets/bgm.mp3` / `.wav` / `.ogg` / `.m4a`（或任意同格式音频文件），启动时自动循环播放，控制窗支持开关与音量调节；
- **自定义 EXE 图标（可选）**：在打包前放入 `assets/app.ico`，运行打包脚本时会自动嵌入可执行文件图标。

---

## 一键打包 Win64 单文件 EXE

直接双击项目根目录的 **[一键生成EXE.bat](一键生成EXE.bat)**：
1. 若无 `.venv` 或缺少依赖/打包工具，自动通过 `uv`（或回退 `venv` + `ensurepip`/`pip`）补齐环境并安装 `PySide6` 与 `PyInstaller`；
2. 自动剔除未使用的 `QtWebEngine` / `QtPdf` / `Qt3D` / `QtQuick` 等重型模块，**直接在当前根目录生成单文件 [DesktopBasketballPet.exe](DesktopBasketballPet.exe)**（约 `57 MB`），并清理临时 `build/` 与 `.spec` 文件；
3. 命令行自动化调用可附加 `--no-pause` 参数跳过结尾按键暂停。

@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title 桌面篮球桌宠 - 一键生成 EXE 工具

set "NO_PAUSE=0"
if /i "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ========================================================
echo       桌面篮球桌宠 - Win64 单文件 EXE 一键打包工具
echo ========================================================
echo.

set "ERR=0"
set "VENV_PY=.venv\Scripts\python.exe"
set "HAS_UV=0"
where uv >nul 2>nul
if %errorlevel% equ 0 set "HAS_UV=1"

if not exist "assets" mkdir "assets"

if not exist "%VENV_PY%" (
    echo [1/4] 正在创建 Win64 虚拟环境 ^(.venv^)...
    if "%HAS_UV%"=="1" (
        uv venv --python ">=3.11" .venv
    ) else (
        where python >nul 2>nul
        if not errorlevel 1 (
            python -m venv .venv
        ) else (
            py -3 -m venv .venv
        )
    )
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认已安装 64 位 Python 3.11+ 或 uv。
        set "ERR=1"
    )
)

if "%ERR%"=="0" (
    "%VENV_PY%" -B -c "import platform, sys; sys.exit(0 if platform.architecture()[0] == '64bit' else 1)"
    if errorlevel 1 (
        echo [错误] 需要 64 位 Python ^(Win64^)，请重新安装 64 位版本。
        set "ERR=1"
    )
)

if "%ERR%"=="0" (
    "%VENV_PY%" -B -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PySide6') else 1)"
    if errorlevel 1 (
        echo [1/4] 正在安装项目运行依赖 ^(PySide6^)...
        if "%HAS_UV%"=="1" (
            uv pip install --python "%VENV_PY%" "PySide6>=6.7.0"
        ) else (
            "%VENV_PY%" -B -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('pip') else 1)"
            if errorlevel 1 "%VENV_PY%" -B -m ensurepip --upgrade >nul 2>nul
            "%VENV_PY%" -m pip install "PySide6>=6.7.0"
        )
        if errorlevel 1 (
            echo [错误] 安装项目运行依赖失败，请检查网络连接或 Python 环境。
            set "ERR=1"
        )
    )
)

if "%ERR%"=="0" (
    "%VENV_PY%" -B -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
    if errorlevel 1 (
        echo [2/4] 正在自动安装打包工具 PyInstaller...
        if "%HAS_UV%"=="1" (
            uv pip install --python "%VENV_PY%" pyinstaller
        ) else (
            "%VENV_PY%" -B -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('pip') else 1)"
            if errorlevel 1 "%VENV_PY%" -B -m ensurepip --upgrade >nul 2>nul
            "%VENV_PY%" -m pip install pyinstaller
        )
        if errorlevel 1 (
            echo [错误] 安装 PyInstaller 失败。
            set "ERR=1"
        )
    ) else (
        echo [2/4] 已检测到 PyInstaller，准备打包...
    )
)

set "ICON_OPT="
if exist "assets\app.ico" set "ICON_OPT=--icon assets\app.ico"

if "%ERR%"=="0" (
    echo [3/4] 正在打包生成 Win64 单文件 EXE，请稍候...
    "%VENV_PY%" -B -m PyInstaller ^
        --noconfirm ^
        --clean ^
        --windowed ^
        --onefile ^
        --distpath "." ^
        --paths "src" ^
        --name "DesktopBasketballPet" ^
        --add-data "assets;assets" ^
        --hidden-import "PySide6.QtMultimedia" ^
        %ICON_OPT% ^
        --exclude-module "PySide6.QtWebEngineCore" ^
        --exclude-module "PySide6.QtWebEngineWidgets" ^
        --exclude-module "PySide6.QtWebEngineQuick" ^
        --exclude-module "PySide6.QtPdf" ^
        --exclude-module "PySide6.QtPdfWidgets" ^
        --exclude-module "PySide6.Qt3DCore" ^
        --exclude-module "PySide6.Qt3DRender" ^
        --exclude-module "PySide6.Qt3DInput" ^
        --exclude-module "PySide6.Qt3DLogic" ^
        --exclude-module "PySide6.Qt3DAnimation" ^
        --exclude-module "PySide6.Qt3DExtras" ^
        --exclude-module "PySide6.QtQuick" ^
        --exclude-module "PySide6.QtQuickWidgets" ^
        --exclude-module "PySide6.QtQuick3D" ^
        --exclude-module "PySide6.QtQml" ^
        --exclude-module "PySide6.QtCharts" ^
        --exclude-module "PySide6.QtDataVisualization" ^
        --exclude-module "PySide6.QtSensors" ^
        --exclude-module "PySide6.QtSerialPort" ^
        --exclude-module "PySide6.QtBluetooth" ^
        --exclude-module "PySide6.QtNfc" ^
        --exclude-module "PySide6.QtPositioning" ^
        --exclude-module "PySide6.QtLocation" ^
        --exclude-module "pytest" ^
        src/desktop_basketball_pet/__main__.py
    if errorlevel 1 (
        echo [错误] PyInstaller 打包失败；若之前正在运行 DesktopBasketballPet.exe，请先关闭后再重试。
        set "ERR=1"
    )
)

set "EXE_OUT=%~dp0DesktopBasketballPet.exe"
if "%ERR%"=="0" if not exist "%EXE_OUT%" (
    echo [错误] 未找到生成的 EXE 文件：%EXE_OUT%
    set "ERR=1"
)

if "%ERR%"=="0" (
    if exist "DesktopBasketballPet.spec" del /f /q "DesktopBasketballPet.spec" >nul 2>nul
    if exist "build" rmdir /s /q "build" >nul 2>nul
    echo.
    "%VENV_PY%" -B -c "import os; p='DesktopBasketballPet.exe'; print(f'[4/4] 打包成功！文件大小：{os.path.getsize(p)/1048576:.2f} MB')"
    echo       EXE 文件位置：%EXE_OUT%
    echo       无界面紧急复原命令："%EXE_OUT%" --restore
)

echo.
if "%ERR%"=="0" (
    echo [完成] 已自动生成 EXE 文件，可直接双击 DesktopBasketballPet.exe 运行。
) else (
    echo [失败] 打包未完成，请根据上方中文提示排查。
)

if "%NO_PAUSE%"=="0" (
    echo.
    echo 按任意键关闭窗口...
    pause >nul
)

exit /b %ERR%

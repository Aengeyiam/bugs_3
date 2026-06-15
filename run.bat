@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo    耳机评论分析 Dashboard
echo ============================================
echo.

REM ---- 检查 Python ----
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Python，请先安装 Python 3.9+
    echo        下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM ---- 检查/创建虚拟环境 ----
if not exist ".venv\Scripts\python.exe" (
    echo [设置] 首次运行，正在创建虚拟环境...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [错误] 虚拟环境创建失败
        pause
        exit /b 1
    )
    echo [设置] 虚拟环境创建完成
)

REM ---- 激活虚拟环境 ----
call .venv\Scripts\activate.bat
if %errorlevel% neq 0 (
    echo [错误] 虚拟环境激活失败
    pause
    exit /b 1
)

REM ---- 检查依赖 ----
python -c "import flask" >nul 2>&1
if %errorlevel% neq 0 (
    echo [设置] 正在安装依赖包（可能需要几分钟）...
    pip install -r requirements.txt -q
    if %errorlevel% neq 0 (
        echo [错误] 依赖安装失败，请手动执行: pip install -r requirements.txt
        pause
        exit /b 1
    )
    echo [设置] 依赖安装完成
)

echo [启动] 正在启动 Dashboard 服务...
echo.
echo    打开浏览器访问: http://127.0.0.1:5000
echo    按 Ctrl+C 停止服务
echo.

REM ---- 启动 Flask ----
python app.py

REM ---- 退出时清理 ----
call deactivate
pause

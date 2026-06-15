#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================"
echo "   耳机评论分析 Dashboard"
echo "============================================"
echo ""

# ---- 检查 Python ----
if ! command -v python3 &>/dev/null && ! command -v python &>/dev/null; then
    echo "[错误] 未找到 Python，请先安装 Python 3.9+"
    echo "       macOS: brew install python3"
    echo "       Ubuntu/Debian: sudo apt install python3 python3-venv"
    exit 1
fi

PYTHON=$(command -v python3 || command -v python)

# ---- 检查/创建虚拟环境 ----
VENV_PYTHON=""
if [[ "$OSTYPE" == "msys" || "$OSTYPE" == "cygwin" ]]; then
    VENV_PYTHON=".venv/Scripts/python"
else
    VENV_PYTHON=".venv/bin/python"
fi

if [ ! -f "$VENV_PYTHON" ]; then
    echo "[设置] 首次运行，正在创建虚拟环境..."
    $PYTHON -m venv .venv
    echo "[设置] 虚拟环境创建完成"
fi

# ---- 激活虚拟环境 ----
if [[ "$OSTYPE" == "msys" || "$OSTYPE" == "cygwin" ]]; then
    source .venv/Scripts/activate
else
    source .venv/bin/activate
fi

# ---- 检查依赖 ----
if ! python -c "import flask" &>/dev/null; then
    echo "[设置] 正在安装依赖包（可能需要几分钟）..."
    pip install -r requirements.txt -q
    echo "[设置] 依赖安装完成"
fi

# ---- 检查中文字体 ----
if [[ "$OSTYPE" == "darwin"* ]]; then
    # macOS: 通常自带中文字体
    :
elif [[ "$OSTYPE" == "linux"* ]]; then
    # Linux: 检查是否有中文字体
    if [ ! -f "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc" ] && \
       [ ! -f "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc" ] && \
       [ ! -f "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc" ]; then
        echo "[提示] 未检测到中文字体，词云中文可能显示为方框"
        echo "       Ubuntu/Debian: sudo apt install fonts-wqy-zenhei fonts-wqy-microhei"
        echo "       CentOS/Fedora: sudo yum install wqy-zenhei-fonts wqy-microhei-fonts"
        echo ""
    fi
fi

echo "[启动] 正在启动 Dashboard 服务..."
echo ""
echo "    打开浏览器访问: http://127.0.0.1:5000"
echo "    按 Ctrl+C 停止服务"
echo ""

# ---- 启动 Flask ----
python app.py

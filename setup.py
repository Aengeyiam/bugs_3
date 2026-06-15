# setup.py —— 首次安装向导
# 用法：python setup.py
# 自动完成：环境检查 → 虚拟环境 → 依赖安装 → 字体检查 → 提示证书
import os
import sys
import subprocess
import platform
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent

def run(cmd, **kwargs):
    """运行命令并返回是否成功。"""
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, **kwargs)
        return result.returncode == 0
    except Exception:
        return False

def check_python():
    """检查 Python 版本。"""
    v = sys.version_info
    if v.major < 3 or (v.major == 3 and v.minor < 9):
        print("[ERROR] Python 3.9+ required, found {}.{}".format(v.major, v.minor))
        return False
    print(f"  [OK] Python {v.major}.{v.minor}.{v.micro}")
    return True

def check_pip():
    """检查 pip 是否可用。"""
    if run("python -m pip --version"):
        print("  [OK] pip available")
        return True
    print("  [WARN] pip not found, trying to install...")
    return run("python -m ensurepip --upgrade")

def setup_venv():
    """创建或验证虚拟环境。"""
    is_win = sys.platform == "win32"
    venv_python = PROJECT_DIR / ".venv" / ("Scripts" if is_win else "bin") / ("python.exe" if is_win else "python")

    if venv_python.exists():
        print("  [OK] Virtual environment found")
        return True, str(venv_python)

    print("  Creating virtual environment...")
    if run(f'python -m venv "{PROJECT_DIR / ".venv"}"'):
        print("  [OK] Virtual environment created")
        return True, str(venv_python)
    print("  [ERROR] Failed to create virtual environment")
    return False, None

def install_deps(venv_python):
    """安装依赖。"""
    req_file = PROJECT_DIR / "requirements.txt"
    if not req_file.exists():
        print("  [WARN] requirements.txt not found, skipping")
        return True

    print("  Installing dependencies (this may take a few minutes)...")
    # 使用 venv 的 pip
    pip_cmd = f'"{venv_python}" -m pip install -r "{req_file}" -q'
    if run(pip_cmd, timeout=600):
        print("  [OK] Dependencies installed")
        # 验证关键包
        for pkg in ["flask", "jieba", "matplotlib", "wordcloud", "mitmproxy"]:
            if run(f'"{venv_python}" -c "import {pkg}"'):
                print(f"  [OK] {pkg}")
            else:
                print(f"  [WARN] {pkg} import failed, may need manual install")
        return True
    print("  [ERROR] Dependency installation failed")
    print("  Please try manually: pip install -r requirements.txt")
    return False

def check_font():
    """检查中文字体。"""
    from config import CHINESE_FONT_PATH, IS_WINDOWS, IS_MAC, IS_LINUX
    if CHINESE_FONT_PATH:
        print(f"  [OK] Chinese font found: {os.path.basename(CHINESE_FONT_PATH)}")
        return True

    print("  [WARN] No Chinese font detected!")
    if IS_WINDOWS:
        print("         Windows: Install Chinese language pack from Settings")
    elif IS_MAC:
        print("         macOS: Chinese fonts are usually pre-installed. Check System Preferences > Font Book")
    elif IS_LINUX:
        print("         Ubuntu/Debian: sudo apt install fonts-wqy-zenhei fonts-wqy-microhei")
        print("         CentOS/Fedora: sudo yum install wqy-zenhei-fonts wqy-microhei-fonts")
    print("         Without Chinese font, word clouds will show boxes instead of characters.")
    return False

def print_mitmproxy_guide():
    """打印 mitmproxy 证书安装指南。"""
    print()
    print("=" * 60)
    print("  mitmproxy 证书安装指南")
    print("=" * 60)
    print()
    print("  采集功能需要 mitmproxy 解密 HTTPS 流量。")
    print("  首次使用请按以下步骤安装证书：")
    print()
    print("  1. 启动 Dashboard 后，点击「开始采集」")
    print("  2. 打开浏览器访问 http://mitm.it")
    print("  3. 下载对应平台的证书并安装：")
    print("     - Windows: 下载 .cer 文件，双击安装到「受信任的根证书颁发机构」")
    print("     - macOS: 下载并安装到钥匙串，设为「始终信任」")
    print("     - Linux: 下载 .pem 文件到 /usr/local/share/ca-certificates/")
    print("  4. 重启浏览器")
    print()
    print("  注意：不安装证书则无法采集 HTTPS 网站（小红书、知乎等）的评论。")
    print()

def main():
    print("=" * 60)
    print("   耳机评论分析 Dashboard — 安装向导")
    print("=" * 60)
    print(f"   操作系统: {platform.system()} {platform.release()}")
    print(f"   项目目录: {PROJECT_DIR}")
    print()

    # 1. Python 检查
    print("[1/5] Checking Python...")
    if not check_python():
        sys.exit(1)
    if not check_pip():
        print("  [WARN] pip not fully working, continuing anyway")

    # 2. 虚拟环境
    print()
    print("[2/5] Setting up virtual environment...")
    ok, venv_python = setup_venv()
    if not ok:
        sys.exit(1)

    # 3. 依赖安装
    print()
    print("[3/5] Installing dependencies...")
    if not install_deps(venv_python):
        print("  You can still try running, but some features may not work.")

    # 4. 字体检查
    print()
    print("[4/5] Checking Chinese fonts...")
    check_font()

    # 5. 完成
    print()
    print("[5/5] Setup complete!")
    print()
    print("=" * 60)
    print("   启动方式：")
    if sys.platform == "win32":
        print("     双击 run.bat 或在终端运行: run.bat")
    else:
        print("     终端运行: ./run.sh")
    print()
    print("   打开浏览器访问: http://127.0.0.1:5000")
    print("=" * 60)

    print_mitmproxy_guide()

    input("Press Enter to exit...")

if __name__ == "__main__":
    main()

# config.py —— 跨平台配置中心
# 自动检测运行环境，适配不同操作系统的差异
import os
import sys
import platform
from pathlib import Path

# =============================================
# 项目根目录
# =============================================
PROJECT_DIR = Path(__file__).resolve().parent

# =============================================
# 平台检测
# =============================================
IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# =============================================
# 中文字体自动检测（跨平台）
# =============================================
def _detect_chinese_font() -> str:
    """自动查找系统中可用的中文字体。按优先级检测。"""
    candidates = []

    if IS_WINDOWS:
        candidates = [
            "C:/Windows/Fonts/simhei.ttf",          # 黑体（最佳）
            "C:/Windows/Fonts/msyh.ttc",            # 微软雅黑
            "C:/Windows/Fonts/simsun.ttc",          # 宋体
            "C:/Windows/Fonts/simkai.ttf",          # 楷体
            "C:/Windows/Fonts/STKAITI.TTF",         # 华文楷体
        ]
    elif IS_MAC:
        candidates = [
            "/System/Library/Fonts/PingFang.ttc",           # 苹方
            "/System/Library/Fonts/STHeiti Light.ttc",      # 华文黑体
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",   # 冬青黑体
            "/Library/Fonts/Arial Unicode.ttf",              # Arial Unicode
            "/System/Library/Fonts/Supplemental/Songti.ttc", # 宋体
        ]
    elif IS_LINUX:
        candidates = [
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",     # 文泉驿正黑
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",   # 文泉驿微米黑
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
            "/usr/share/fonts/truetype/arphic/uming.ttc",       # AR PL UMing
            "/usr/share/fonts/truetype/arphic/ukai.ttc",        # AR PL UKai
        ]

    for f in candidates:
        if os.path.exists(f):
            return f
    return None

CHINESE_FONT_PATH = _detect_chinese_font()

# matplotlib 字体列表（供 rcParams 使用）
if IS_WINDOWS:
    MATPLOTLIB_FONT_NAMES = ['SimHei', 'Microsoft YaHei', 'SimSun', 'KaiTi']
elif IS_MAC:
    MATPLOTLIB_FONT_NAMES = ['PingFang SC', 'Heiti SC', 'STHeiti', 'Heiti TC', 'Arial Unicode MS']
elif IS_LINUX:
    MATPLOTLIB_FONT_NAMES = ['WenQuanYi Zen Hei', 'WenQuanYi Micro Hei', 'Noto Sans CJK SC', 'Droid Sans Fallback']

# =============================================
# 网络代理设置（Windows 独占，其他平台提示手动）
# =============================================
PROXY_PORT = 8080
PROXY_HOST = "127.0.0.1"

SUPPORTS_SYSTEM_PROXY = IS_WINDOWS  # 只有 Windows 支持自动代理设置

# =============================================
# Flask 服务器配置
# =============================================
FLASK_HOST = "127.0.0.1"  # 不要改成 0.0.0.0，会触发 Windows 防火墙
FLASK_PORT = 5000

# =============================================
# 文件路径
# =============================================
RAW_CSV = str(PROJECT_DIR / "raw_comments.csv")
CLEANED_CSV = str(PROJECT_DIR / "cleaned_comments.csv")
STOPWORDS_FILE = str(PROJECT_DIR / "chinese_stopwords.txt")
OUTPUT_DIR = str(PROJECT_DIR / "outputs")
BACKUP_DIR = str(PROJECT_DIR / "backups")

# =============================================
# 启动时打印环境信息
# =============================================
def print_env_info():
    """打印运行环境诊断信息，方便排查问题。"""
    try:
        print(f"   [OS] {platform.system()} {platform.release()}")
        print(f"   [Python] {sys.version.split()[0]}")
        print(f"   [Dir] {PROJECT_DIR}")
        if CHINESE_FONT_PATH:
            print(f"   [Font] {os.path.basename(CHINESE_FONT_PATH)} OK")
        else:
            print(f"   [Font] NOT FOUND - Chinese will show as boxes!")
        if SUPPORTS_SYSTEM_PROXY:
            print(f"   [Proxy] Auto-config OK")
        else:
            print(f"   [Proxy] Manual config required")
    except UnicodeEncodeError:
        # 某些 Windows 终端不支持 emoji
        pass


if __name__ == "__main__":
    print_env_info()

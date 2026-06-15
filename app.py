# app.py —— Flask Web Dashboard 服务器
import os
import sys
import traceback
import atexit

# 必须在任何 matplotlib 导入前设置
os.environ.setdefault("MPLCONFIGDIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".matplotlib"))

from flask import Flask, render_template, request, jsonify

# 确保工作目录为项目根目录
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from config import (
    FLASK_HOST, FLASK_PORT, SUPPORTS_SYSTEM_PROXY, print_env_info,
    RAW_CSV, CLEANED_CSV,
)

from analysis_functions import (
    load_data, ensure_sentiment_columns, ensure_topic_column,
    extract_keywords_from_df, extract_weighted_keywords,
    generate_wordcloud_image, plot_sentiment_bar,
    plot_topic_pie, plot_sentiment_timeline,
    plot_likes_vs_sentiment, plot_topic_sentiment_heatmap,
    get_top_comments, get_dataset_summary,
    INPUT_CSV, TOPK_KEYWORDS, DEFAULT_ALGO
)
from clean_comments import CommentCleaner
from capture_manager import get_capture_manager

app = Flask(__name__)
# 确保模板不被缓存（开发环境）
app.config['TEMPLATES_AUTO_RELOAD'] = True
# 全局禁用浏览器缓存，防止加载旧版页面
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

@app.after_request
def add_no_cache_headers(response):
    """所有响应添加禁用缓存头，确保浏览器始终加载最新内容。"""
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

# ---- 会话管理 ----
import time as _time
_session_info = {
    "clean_count": 0,
    "last_clean_time": None,
    "clean_times": [],  # [(序号, 时间字符串), ...]
}

def _record_clean():
    _session_info["clean_count"] += 1
    ts = _time.strftime("%m-%d %H:%M")
    _session_info["last_clean_time"] = ts
    _session_info["clean_times"].append((_session_info["clean_count"], ts))

# 退出时自动恢复代理
def _cleanup_proxy():
    mgr = get_capture_manager()
    if mgr._running:
        try:
            mgr.stop()
        except Exception:
            pass
atexit.register(_cleanup_proxy)

# ---- 启动时自动检测并修复代理残留 ----
def _startup_proxy_recovery():
    """Flask 启动时检测并修复代理残留问题。非 Windows 跳过代理操作。"""
    if not SUPPORTS_SYSTEM_PROXY:
        print("[启动检查] 非 Windows 系统，跳过代理修复（请手动配置）")
        return

    mgr = get_capture_manager()
    from capture_manager import LISTEN_PORT
    import socket as _socket

    # 检查 8080 端口是否有进程监听
    port_alive = False
    try:
        s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        s.settimeout(0.5)
        s.connect(("127.0.0.1", LISTEN_PORT))
        s.close()
        port_alive = True
    except Exception:
        pass

    if not mgr._running:
        if port_alive:
            print(f"[启动检查] 检测到端口 {LISTEN_PORT} 有残留进程，正在清理...")
            try:
                mgr._kill_process_on_port(LISTEN_PORT)
            except Exception:
                pass
        try:
            mgr._save_current_proxy()
            mgr._set_windows_proxy(False)
        except Exception:
            pass
        print("[启动检查] 启动前代理状态已检查修复。")

_startup_proxy_recovery()

# ===========================
# 页面路由
# ===========================
@app.route("/")
def index():
    """主 Dashboard 页面"""
    return render_template("dashboard.html")

# ===========================
# 数据状态 API
# ===========================
@app.route("/api/status")
def api_status():
    """获取当前数据状态。"""
    has_raw = os.path.exists("raw_comments.csv")
    has_cleaned = os.path.exists(INPUT_CSV)
    summary = None
    if has_cleaned:
        try:
            df = load_data(INPUT_CSV)
            summary = get_dataset_summary(df)
        except Exception:
            pass
    return jsonify({
        "has_raw": has_raw,
        "has_cleaned": has_cleaned,
        "summary": summary
    })

# ===========================
# 评论清洗 API
# ===========================
@app.route("/api/clean", methods=["POST"])
def api_clean():
    """执行评论清洗。"""
    raw_csv = "raw_comments.csv"
    clean_csv = INPUT_CSV
    if not os.path.exists(raw_csv):
        return jsonify({"ok": False, "error": f"源文件 {raw_csv} 不存在"})
    if not os.path.exists("chinese_stopwords.txt"):
        return jsonify({"ok": False, "error": "停用词文件 chinese_stopwords.txt 缺失"})
    try:
        cleaner = CommentCleaner(raw_csv, clean_csv)
        cleaner.process()
        _record_clean()
        df = load_data(clean_csv)
        summary = get_dataset_summary(df)
        return jsonify({"ok": True, "summary": summary, "session": _session_info})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# ===========================
# 分析 API
# ===========================
def _load_df():
    """统一加载清洗后数据的辅助函数。"""
    if not os.path.exists(INPUT_CSV):
        return None
    return load_data(INPUT_CSV)

@app.route("/api/wordcloud")
def api_wordcloud():
    """词云：?algo=tfidf&topk=50&weighted=1"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在，请先执行评论清洗"})
    algo = request.args.get("algo", DEFAULT_ALGO)
    topk = int(request.args.get("topk", TOPK_KEYWORDS))
    weighted = request.args.get("weighted", "0") == "1"
    try:
        if weighted:
            keywords = extract_weighted_keywords(df, algo=algo, topK=topk)
            title = f"点赞加权词云 ({algo.upper()}, Top{topk})"
        else:
            keywords = extract_keywords_from_df(df, algo=algo, topK=topk)
            title = f"词云 ({algo.upper()}, Top{topk})"
        if not keywords:
            return jsonify({"ok": False, "error": "未能提取到关键词"})
        b64 = generate_wordcloud_image(keywords)
        if b64 is None:
            return jsonify({"ok": False, "error": "词云生成失败"})
        return jsonify({"ok": True, "image": b64, "title": title})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/sentiment")
def api_sentiment():
    """情感柱状图：?by_platform=1"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在"})
    by_platform = request.args.get("by_platform", "0") == "1"
    try:
        df2 = ensure_sentiment_columns(df)
        b64 = plot_sentiment_bar(df2, by_platform=by_platform)
        title = "情感倾向柱状图" + (" (按平台分组)" if by_platform else " (总览)")
        return jsonify({"ok": True, "image": b64, "title": title})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/topic")
def api_topic():
    """话题扇形图"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在"})
    try:
        df2 = ensure_topic_column(df)
        b64 = plot_topic_pie(df2)
        return jsonify({"ok": True, "image": b64, "title": "评论话题占比分析"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# --- 交叉分析 ---
@app.route("/api/topic_sentiment")
def api_topic_sentiment():
    """话题 × 情感交叉分析 — 一眼看出各维度口碑"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在"})
    try:
        b64 = plot_topic_sentiment_heatmap(df)
        if b64 is None:
            return jsonify({"ok": False, "error": "数据不足"})
        return jsonify({"ok": True, "image": b64, "title": "话题 × 情感交叉分析 (哪个维度口碑最好/最差)"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# --- 时间维度 ---
@app.route("/api/sentiment_timeline")
def api_sentiment_timeline():
    """情感时间趋势"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在"})
    try:
        b64 = plot_sentiment_timeline(df)
        if b64 is None:
            return jsonify({"ok": False, "error": "时间或情感数据不可用"})
        return jsonify({"ok": True, "image": b64, "title": "情感趋势时间线 (窥探口碑变化)"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# --- 点赞维度 ---
@app.route("/api/likes_sentiment")
def api_likes_sentiment():
    """点赞数 vs 情感得分"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在"})
    try:
        b64 = plot_likes_vs_sentiment(df)
        if b64 is None:
            return jsonify({"ok": False, "error": "数据不足，无法生成分析"})
        return jsonify({"ok": True, "image": b64, "title": "点赞数与情感关联 (高赞评论在说什么)"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/hot_comments")
def api_hot_comments():
    """热门评论 Top N"""
    df = _load_df()
    if df is None:
        return jsonify({"ok": False, "error": "清洗后数据不存在"})
    n = int(request.args.get("n", 10))
    try:
        comments = get_top_comments(df, n=n)
        return jsonify({"ok": True, "comments": comments, "title": f"热门评论 Top{n} (按点赞数)"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# --- 会话信息 ---
@app.route("/api/session")
def api_session():
    """返回清洗会话历史。"""
    return jsonify({"ok": True, "session": _session_info})

# ===========================
# 🆕 数据采集 API
# ===========================
@app.route("/api/capture/start", methods=["POST"])
def api_capture_start():
    """启动数据采集——自动清理旧状态再启动。"""
    mgr = get_capture_manager()
    # 强制自动恢复僵尸状态（进程已死但 _running=True）
    mgr._auto_recover_if_zombie()
    # 额外保险：如果 _running 仍为 True 但进程不存在，强制重置
    if mgr._running and not mgr._is_process_alive():
        mgr._cleanup_process()
        mgr._running = False
        try:
            mgr._set_windows_proxy(False)
        except Exception:
            pass
    # 再次确保端口无残留
    from capture_manager import LISTEN_PORT
    mgr._kill_process_on_port(LISTEN_PORT)
    result = mgr.start()
    return jsonify(result)

@app.route("/api/capture/stop", methods=["POST"])
def api_capture_stop():
    """停止数据采集——关闭 mitmdump + 恢复代理。"""
    mgr = get_capture_manager()
    result = mgr.stop()
    return jsonify(result)

@app.route("/api/capture/status")
def api_capture_status():
    """查询采集状态。"""
    mgr = get_capture_manager()
    return jsonify(mgr.status())

# ===========================
# 数据管理 API
# ===========================
# ---- 安全文件删除（Windows 兼容，带重试）----
def _safe_remove_with_retries(filepath: str, retries: int = 3, delay: float = 0.3) -> bool:
    """尝试删除文件，失败后重试。解决 Windows 上 shutil.copy2 后文件句柄未释放的问题。"""
    import time as _time
    for attempt in range(retries):
        try:
            os.remove(filepath)
            return True
        except PermissionError:
            if attempt < retries - 1:
                _time.sleep(delay)
        except FileNotFoundError:
            return True  # 文件已不存在，算成功
    return False


@app.route("/api/clear_data", methods=["POST"])
def api_clear_data():
    """清空采集数据和清洗数据——从头开始。操作前自动备份到 backups/ 目录。"""
    import shutil
    import glob as globmod
    from datetime import datetime
    mgr = get_capture_manager()

    # 1) 强制停止采集（不管状态如何，确保 mitmdump 进程被终止）
    if mgr._running or mgr._process:
        try:
            mgr.stop()
        except Exception:
            pass
    # 额外：暴力终止端口上的残留进程
    mgr._cleanup_process()
    from capture_manager import LISTEN_PORT
    mgr._kill_process_on_port(LISTEN_PORT)
    # 强制恢复代理（带超时保护，已在 stop() 中调过，这里做二次确认）
    try:
        mgr._set_windows_proxy(False)
    except Exception:
        pass
    # 重置所有采集状态
    mgr._running = False
    mgr._process = None
    mgr._comment_count_start = 0
    mgr._start_time = None

    # 2) 自动备份 + 安全删除（带重试，解决 Windows 文件锁问题）
    backup_dir = "backups"
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backed_up = []
    cleared = []
    failed = []

    for f in ["raw_comments.csv", "cleaned_comments.csv"]:
        if not os.path.exists(f):
            continue

        # 先备份
        backup_name = f"{ts}_{f}"
        backup_path = os.path.join(backup_dir, backup_name)
        try:
            shutil.copy2(f, backup_path)
            backed_up.append(backup_name)
        except Exception as ex:
            failed.append(f"备份 {f} 失败: {ex}")
            continue

        # 再删除 —— Windows 上 copy2 后文件句柄可能未释放，加重试
        deleted = _safe_remove_with_retries(f, retries=3, delay=0.3)
        if deleted:
            cleared.append(f)
        else:
            failed.append(f"无法删除 {f} (文件可能被其他进程占用)")

    # 3) 清空 outputs 目录中所有生成的图片
    outputs_dir = "outputs"
    if os.path.isdir(outputs_dir):
        try:
            for item in os.listdir(outputs_dir):
                item_path = os.path.join(outputs_dir, item)
                try:
                    if os.path.isfile(item_path) or os.path.islink(item_path):
                        os.unlink(item_path)
                    elif os.path.isdir(item_path):
                        shutil.rmtree(item_path, ignore_errors=True)
                except Exception:
                    pass
            cleared.append(f"{outputs_dir}/ (所有图表)")
        except Exception:
            pass

    # 4) 清理 matplotlib 字体缓存
    mpl_cache = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".matplotlib")
    if os.path.isdir(mpl_cache):
        try:
            for item in os.listdir(mpl_cache):
                item_path = os.path.join(mpl_cache, item)
                try:
                    if os.path.isfile(item_path):
                        os.unlink(item_path)
                    elif os.path.isdir(item_path):
                        shutil.rmtree(item_path, ignore_errors=True)
                except Exception:
                    pass
        except Exception:
            pass

    # 5) 清理 __pycache__ 中的过期 .pyc（避免代码更新后执行旧逻辑）
    pycache = os.path.join(os.path.dirname(os.path.abspath(__file__)), "__pycache__")
    if os.path.isdir(pycache):
        for item in os.listdir(pycache):
            if item.endswith(".pyc"):
                try:
                    os.unlink(os.path.join(pycache, item))
                except Exception:
                    pass

    # 6) 重置会话
    global _session_info
    _session_info = {"clean_count": 0, "last_clean_time": None, "clean_times": []}

    return jsonify({
        "ok": True,
        "cleared": cleared,
        "backed_up": backed_up,
        "failed": failed,
        "backup_dir": backup_dir,
        "message": "数据已清空（已自动备份到 backups/），可以开始新的采集"
    })


@app.route("/api/capture/proxy_info")
def api_capture_proxy_info():
    """返回代理配置信息（供手动配置参考）。"""
    mgr = get_capture_manager()
    return jsonify({
        "proxy_host": "127.0.0.1",
        "proxy_port": 8080,
        "proxy_address": "127.0.0.1:8080",
        "cert_url": "http://mitm.it",
        "instruction": "请打开浏览器访问 http://mitm.it 安装 mitmproxy 证书，否则 HTTPS 流量无法解密。",
    })

@app.route("/api/capture/reset", methods=["POST"])
def api_capture_reset():
    """强制重置采集状态——修复卡死问题。彻底清理进程、端口、代理。"""
    mgr = get_capture_manager()
    # 1) 终止管理的进程
    mgr._cleanup_process()
    # 2) 杀掉端口上所有残留进程
    from capture_manager import LISTEN_PORT
    mgr._kill_process_on_port(LISTEN_PORT)
    # 3) 恢复代理
    try:
        mgr._set_windows_proxy(False)
    except Exception:
        pass
    # 4) 重置全部状态
    mgr._running = False
    mgr._process = None
    mgr._start_time = None
    mgr._comment_count_start = 0
    mgr._stdout_thread = None
    return jsonify({
        "ok": True,
        "message": "采集状态已强制重置：进程已终止、端口已释放、代理已恢复。"
    })

# ===========================
# 启动
# ===========================
if __name__ == "__main__":
    print("=" * 60)
    print("   耳机评论分析 Dashboard 启动中...")
    print()
    print_env_info()
    print()
    print(f"   Dashboard:    http://{FLASK_HOST}:{FLASK_PORT}")
    print(f"   采集代理:     {FLASK_HOST}:8080 (通过面板一键启停)")
    print()
    if not SUPPORTS_SYSTEM_PROXY:
        print("   ⚠️  非 Windows 系统：采集启动后需手动配置代理")
        print(f"       代理地址: {FLASK_HOST}:8080")
    print("   提示：首次使用需安装 mitmproxy 证书：")
    print("         打开浏览器访问 http://mitm.it 下载并安装")
    print("=" * 60)
    # host 必须用 127.0.0.1，0.0.0.0 会在 Windows 上触发防火墙弹框导致挂起
    app.run(debug=False, host=FLASK_HOST, port=FLASK_PORT, threaded=True)

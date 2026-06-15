# analysis_functions.py —— 耳机评论数据分析与可视化核心
import os
import io
import base64
import json
import jieba
import pandas as pd
import numpy as np

import matplotlib
matplotlib.use("Agg")  # 无GUI后端，适合Web服务

import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import seaborn as sns
from wordcloud import WordCloud
from jieba import analyse
from jieba import posseg
from snownlp import SnowNLP
from sklearn.feature_extraction.text import TfidfVectorizer

# -----------------------
# 配置区 —— 跨平台自动适配（使用 config.py）
# -----------------------
from config import CHINESE_FONT_PATH, MATPLOTLIB_FONT_NAMES, CLEANED_CSV, OUTPUT_DIR

INPUT_CSV = CLEANED_CSV          # "cleaned_comments.csv"（绝对路径）
DEFAULT_ALGO = "tfidf"
TOPK_KEYWORDS = 100

# 中文字体路径（跨平台自动检测）
FONT_PATH = CHINESE_FONT_PATH
if FONT_PATH is None:
    FONT_PATH = "./simhei.ttf"  # 最后兜底：项目自带字体

POS_ALLOW = ('ns', 'n', 'vn', 'v', 'nr', 'nt', 'eng')
POS_THRESHOLD = 0.6
NEG_THRESHOLD = 0.4

TOPIC_DICT = {
    "音质与调音": [
        "音质", "音色", "听感", "三频", "低频", "中频", "高频", "低音", "高音",
        "人声", "齿音", "解析", "分离度", "声场", "动态", "细节", "素质", "染色",
        "均衡", "均衡器", "EQ", "调音", "HIFI", "HiFi", "监听", "V型", "U型", "推力"
    ],
    "降噪与通透": [
        "降噪", "主动降噪", "ANC", "通透", "环境声", "隔音", "风噪", "底噪", "泄漏", "被动降噪"
    ],
    "佩戴与舒适": [
        "佩戴", "舒适", "耳压", "稳定", "夹头", "压耳", "入耳", "半入耳", "头梁",
        "耳罩", "耳套", "硅胶", "记忆棉", "轻", "重量", "滑落", "疼", "痛", "适配", "贴合"
    ],
    "连接与延迟": [
        "连接", "断连", "延迟", "蓝牙", "多点", "切换", "配对", "稳定", "卡顿",
        "编码", "编解码", "AAC", "SBC", "aptX", "aptX Adaptive", "aptX HD", "LDAC", "LC3", "LHDC"
    ],
    "续航与充电": [
        "续航", "电池", "电量", "充电", "快充", "Type-C", "充电盒", "待机", "发热", "耗电"
    ],
    "通话与麦克风": [
        "通话", "麦克风", "拾音", "清晰", "回声", "会议", "收音", "通话降噪", "风噪"
    ],
    "操控与功能": [
        "触控", "按键", "滑动", "操作", "误触", "APP", "应用", "固件", "升级",
        "自定义", "游戏模式", "低延迟", "空间音频", "头部追踪", "入耳检测", "自动暂停", "查找", "多设备", "佩戴检测"
    ],
    "做工与外观": [
        "做工", "质感", "材质", "外观", "颜值", "设计", "铰链", "接口", "耐用", "掉漆", "松动", "缝隙", "手感"
    ],
    "价格与性价比": [
        "价格", "多少钱", "贵", "便宜", "性价比", "优惠", "打折", "活动", "香不香", "值不值", "溢价"
    ],
    "品牌与售后": [
        "品牌", "售后", "保修", "客服", "官方", "旗舰店", "假货", "验真", "以旧换新", "退换", "翻车"
    ]
}
OTHER_TOPIC = "其他"

# -----------------------
# 初始化
# -----------------------
def _init_matplotlib_fonts():
    """使用跨平台检测到的中文字体列表初始化 matplotlib。"""
    try:
        matplotlib.rcParams['font.sans-serif'] = MATPLOTLIB_FONT_NAMES + ['sans-serif']
        matplotlib.rcParams['axes.unicode_minus'] = False
    except Exception:
        pass

_init_matplotlib_fonts()

# ===========================
# 工具函数
# ===========================
def ensure_dir(path: str):
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)

def _fig_to_base64(fig=None, dpi=150) -> str:
    """将 matplotlib 图表转为 base64 编码字符串。彻底清理防止内存泄漏。"""
    if fig is None:
        fig = plt.gcf()
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=dpi, bbox_inches='tight')
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode('utf-8')
    # 彻底清理：先关 figure，再关全局 plt
    plt.close(fig)
    plt.close('all')
    # 清理内存中的缓存
    buf.close()
    return f"data:image/png;base64,{b64}"

def load_data(csv_path: str) -> pd.DataFrame:
    """读取数据；确保关键列存在；去除空白评论。"""
    df = pd.read_csv(csv_path, encoding="utf-8")
    if "content" not in df.columns:
        raise ValueError("输入文件缺少 content 列，请检查清洗脚本输出。")
    if "content_processed" not in df.columns:
        df["content_processed"] = df["content"].fillna("").apply(
            lambda x: " ".join(jieba.cut(str(x)))
        )
    if "platform" not in df.columns:
        df["platform"] = "unknown"

    df["content"] = df["content"].fillna("").astype(str)
    df["content_processed"] = df["content_processed"].fillna("").astype(str)
    df = df[df["content"].str.strip().astype(bool)].reset_index(drop=True)

    # 确保 likes 为数值
    if "likes" in df.columns:
        df["likes"] = pd.to_numeric(df["likes"], errors="coerce").fillna(0).astype(int)

    # 确保 time 为 datetime
    if "time" in df.columns:
        df["time_dt"] = pd.to_datetime(df["time"], errors="coerce")
    
    return df

# ===========================
# 情感分析
# ===========================
def sentiment_score(text: str) -> float:
    text = str(text).strip()
    if not text:
        return np.nan
    try:
        s = SnowNLP(text)
        return float(s.sentiments)
    except Exception:
        return np.nan

def sentiment_label(score: float, pos_thr: float = POS_THRESHOLD, neg_thr: float = NEG_THRESHOLD) -> str:
    if pd.isna(score):
        return "未知"
    if score >= pos_thr:
        return "正面"
    if score <= neg_thr:
        return "负面"
    return "中性"

def ensure_sentiment_columns(df: pd.DataFrame) -> pd.DataFrame:
    if "sentiment_label" in df.columns and "sentiment_score" in df.columns:
        return df
    df = df.copy()
    df["sentiment_score"] = df["content"].apply(sentiment_score)
    df["sentiment_label"] = df["sentiment_score"].apply(sentiment_label)
    return df

# ===========================
# 关键词提取
# ===========================
def textrank_keywords(text: str, topK: int = TOPK_KEYWORDS, allowPOS=POS_ALLOW):
    tags = analyse.textrank(text, topK=topK, withWeight=True)
    if not tags:
        return []
    res = []
    for word, wt in tags:
        try:
            word_pos = posseg.cut(word).__next__().flag
        except Exception:
            word_pos = None
        if (word_pos in allowPOS) or (word_pos is None):
            res.append((word, float(wt)))
    return res

def tfidf_keywords(docs, topK: int = TOPK_KEYWORDS):
    if not isinstance(docs, list):
        docs = list(docs)
    if len(docs) == 0:
        return []
    vectorizer = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b")
    X = vectorizer.fit_transform(docs)
    if X.shape[1] == 0:
        return []
    vocab = np.array(vectorizer.get_feature_names_out())
    scores = np.asarray(X.sum(axis=0)).ravel()
    idx = scores.argsort()[::-1][:topK]
    return list(zip(vocab[idx], scores[idx]))

def extract_keywords_from_df(df: pd.DataFrame, algo: str = DEFAULT_ALGO, topK: int = TOPK_KEYWORDS):
    algo = (algo or "").lower()
    if algo == "tfidf":
        return tfidf_keywords(df["content_processed"].tolist(), topK=topK)
    elif algo == "textrank":
        full_text = " ".join(df["content_processed"].tolist())
        return textrank_keywords(full_text, topK=topK, allowPOS=POS_ALLOW)
    else:
        raise ValueError("algo 仅支持 'tfidf' 或 'textrank'")

# ===========================
# 🆕 点赞加权关键词提取
# ===========================
def extract_weighted_keywords(df: pd.DataFrame, algo: str = DEFAULT_ALGO, topK: int = TOPK_KEYWORDS):
    """
    用点赞数作为权重提取关键词。
    点赞高的评论中出现的词权重更高。
    """
    algo = (algo or "").lower()
    if "likes" not in df.columns:
        return extract_keywords_from_df(df, algo=algo, topK=topK)

    # 将每条评论的 content_processed 按 likes 次数重复
    # 相当于 likes=5 的评论被复制5次
    weighted_docs = []
    for _, row in df.iterrows():
        repeat = max(1, int(row.get("likes", 1)))
        weighted_docs.extend([row["content_processed"]] * repeat)

    if algo == "tfidf":
        return tfidf_keywords(weighted_docs, topK=topK)
    elif algo == "textrank":
        full_text = " ".join(weighted_docs)
        return textrank_keywords(full_text, topK=topK, allowPOS=POS_ALLOW)
    else:
        raise ValueError("algo 仅支持 'tfidf' 或 'textrank'")

# ===========================
# 话题分配
# ===========================
def assign_topic(tokens, topic_dict=TOPIC_DICT) -> str:
    if isinstance(tokens, str):
        tokens = tokens.split()
    score_map = {}
    token_set = set(tokens)
    for topic, kws in topic_dict.items():
        score = sum(1 for kw in kws if kw in token_set)
        if score > 0:
            score_map[topic] = score
    if not score_map:
        return OTHER_TOPIC
    return sorted(score_map.items(), key=lambda x: x[1], reverse=True)[0][0]

def ensure_topic_column(df: pd.DataFrame) -> pd.DataFrame:
    if "topic" in df.columns:
        return df
    df = df.copy()
    df["content_processed"] = df["content_processed"].astype(str)
    df["topic"] = df["content_processed"].apply(assign_topic)
    return df

# ===========================
# 可视化 —— 原有分析
# ===========================
def generate_wordcloud_image(keywords_with_weight, font_path: str = FONT_PATH) -> str:
    """生成词云，返回 base64 字符串。"""
    freq = {k: float(w) for k, w in keywords_with_weight}
    if len(freq) == 0:
        return None
    wc = WordCloud(
        font_path=font_path,
        background_color="white",
        width=1200, height=800,
        colormap="viridis",
        max_words=200,
        contour_width=1,
        contour_color='steelblue'
    )
    wc.generate_from_frequencies(freq)
    fig = plt.figure(figsize=(12, 8), dpi=100)
    plt.imshow(wc, interpolation='bilinear')
    plt.axis('off')
    plt.tight_layout(pad=0)
    b64 = _fig_to_base64(fig, dpi=120)
    return b64

def plot_sentiment_bar(df: pd.DataFrame, by_platform: bool = False) -> str:
    """情感柱状图，返回 base64。"""
    if df.empty:
        return None
    fig, ax = plt.subplots(figsize=(9, 5.5), dpi=120)
    order = ["负面", "中性", "正面"]
    colors_bar = ['#e74c3c', '#f39c12', '#27ae60']
    if by_platform:
        sns.countplot(data=df, x="sentiment_label", hue="platform", order=order, palette='Set2', ax=ax)
        ax.legend(title="平台")
    else:
        sns.countplot(data=df, x="sentiment_label", hue="sentiment_label", order=order,
                      palette=colors_bar, ax=ax, legend=False)
        # 在柱子上标注数值
        for i, p in enumerate(ax.patches):
            if p.get_height() > 0:
                ax.annotate(f'{int(p.get_height())}',
                            (p.get_x() + p.get_width() / 2., p.get_height()),
                            ha='center', va='bottom', fontsize=12, fontweight='bold')
    ax.set_xlabel("情感倾向", fontsize=13)
    ax.set_ylabel("评论数", fontsize=13)
    ax.set_title("不同情感倾向的评论数量对比", fontsize=15, fontweight='bold')
    sns.despine()
    b64 = _fig_to_base64(fig)
    return b64

def plot_topic_pie(df: pd.DataFrame) -> str:
    """话题扇形图，返回 base64。"""
    if df.empty:
        return None
    counts = df["topic"].value_counts()
    if counts.empty:
        return None
    colors = ['#ff8800', '#33aa33', '#dd3333', '#aa88cc', '#996655',
              '#e888b8', '#cccc66', '#cccc33', '#1a80c1', '#6699ff']
    fig, ax = plt.subplots(figsize=(10, 7), dpi=120)
    wedges, texts, autotexts = ax.pie(
        counts,
        colors=colors[:len(counts)],
        autopct='%.1f%%',
        pctdistance=0.82,
        startangle=160,
        textprops={'fontsize': 11}
    )
    for at in autotexts:
        at.set_fontweight('bold')
    ax.legend(wedges, [f"{lbl} ({v}条)" for lbl, v in zip(counts.index, counts.values)],
              loc="center left", bbox_to_anchor=(1, 0, 0.5, 1), fontsize=10)
    ax.set_title('评论话题占比分析', fontsize=15, fontweight='bold')
    b64 = _fig_to_base64(fig)
    return b64

# ===========================
# 🆕 时间维度分析
# ===========================
def plot_comment_volume_timeline(df: pd.DataFrame) -> str:
    """评论量随时间变化趋势图，返回 base64。"""
    if df.empty or "time_dt" not in df.columns:
        return None
    valid = df.dropna(subset=["time_dt"]).copy()
    if valid.empty:
        return None
    valid["date"] = valid["time_dt"].dt.date
    daily = valid.groupby("date").size().reset_index(name="count")
    daily["date"] = pd.to_datetime(daily["date"])

    fig, ax = plt.subplots(figsize=(12, 5), dpi=120)
    ax.fill_between(daily["date"], daily["count"], alpha=0.3, color='#3498db')
    ax.plot(daily["date"], daily["count"], marker='o', color='#2980b9', linewidth=2, markersize=5)
    ax.set_xlabel("日期", fontsize=12)
    ax.set_ylabel("评论数量", fontsize=12)
    ax.set_title("评论量时间趋势", fontsize=15, fontweight='bold')
    ax.xaxis.set_major_formatter(ticker.FuncFormatter(lambda d, _: pd.Timestamp(d).strftime('%m-%d')))
    ax.grid(True, alpha=0.3)
    sns.despine()
    b64 = _fig_to_base64(fig)
    return b64

def plot_sentiment_timeline(df: pd.DataFrame) -> str:
    """情感得分随时间变化趋势，返回 base64。"""
    if df.empty or "time_dt" not in df.columns:
        return None
    df2 = ensure_sentiment_columns(df)
    valid = df2.dropna(subset=["time_dt", "sentiment_score"]).copy()
    if valid.empty:
        return None
    valid["date"] = valid["time_dt"].dt.date
    daily_sent = valid.groupby("date")["sentiment_score"].agg(["mean", "count"]).reset_index()
    daily_sent.columns = ["date", "sentiment_mean", "comment_count"]
    daily_sent["date"] = pd.to_datetime(daily_sent["date"])
    # 只保留评论数 >= 3 的日期，避免单条评论波动
    daily_sent = daily_sent[daily_sent["comment_count"] >= 2]

    fig, ax1 = plt.subplots(figsize=(12, 5), dpi=120)
    color1 = '#e74c3c'
    ax1.set_xlabel("日期", fontsize=12)
    ax1.set_ylabel("平均情感得分", color=color1, fontsize=12)
    ax1.plot(daily_sent["date"], daily_sent["sentiment_mean"], marker='s', color=color1, linewidth=2, markersize=5)
    ax1.tick_params(axis='y', labelcolor=color1)
    ax1.set_ylim(0, 1)
    ax1.axhline(y=0.6, color='#27ae60', linestyle='--', alpha=0.5, label='正面阈值(0.6)')
    ax1.axhline(y=0.4, color='#e74c3c', linestyle='--', alpha=0.5, label='负面阈值(0.4)')

    ax2 = ax1.twinx()
    color2 = '#3498db'
    ax2.set_ylabel("评论数量", color=color2, fontsize=12)
    ax2.bar(daily_sent["date"], daily_sent["comment_count"], alpha=0.3, color=color2, width=0.8)
    ax2.tick_params(axis='y', labelcolor=color2)

    ax1.xaxis.set_major_formatter(ticker.FuncFormatter(lambda d, _: pd.Timestamp(d).strftime('%m-%d')))
    ax1.set_title("情感趋势与评论量时间线（折线=情感均值，柱=评论量）", fontsize=14, fontweight='bold')
    ax1.legend(loc='upper left', fontsize=9)
    ax1.grid(True, alpha=0.2)
    b64 = _fig_to_base64(fig)
    return b64

# ===========================
# 🆕 点赞维度分析
# ===========================
def plot_likes_distribution(df: pd.DataFrame) -> str:
    """点赞数分布直方图+箱线图，返回 base64。"""
    if df.empty or "likes" not in df.columns:
        return None
    likes = df["likes"].dropna()
    likes_pos = likes[likes > 0]
    if likes_pos.empty:
        return None

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5), dpi=120)

    # 直方图
    ax1.hist(likes_pos, bins=min(30, len(likes_pos.unique())), color='#ff9800', edgecolor='white', alpha=0.85)
    ax1.set_xlabel("点赞数", fontsize=12)
    ax1.set_ylabel("评论数", fontsize=12)
    ax1.set_title("点赞数分布直方图", fontsize=13, fontweight='bold')
    ax1.grid(True, alpha=0.3)

    # 箱线图
    bp = ax2.boxplot(likes_pos, vert=True, patch_artist=True, widths=0.4)
    bp['boxes'][0].set_facecolor('#ff9800')
    bp['boxes'][0].set_alpha(0.6)
    ax2.set_ylabel("点赞数", fontsize=12)
    ax2.set_title("点赞数箱线图", fontsize=13, fontweight='bold')
    ax2.set_xticklabels([])
    # 标注统计值
    stats_text = (
        f"均值: {likes_pos.mean():.1f}\n"
        f"中位数: {likes_pos.median():.1f}\n"
        f"最大值: {likes_pos.max():.0f}\n"
        f"Q3: {likes_pos.quantile(0.75):.0f}"
    )
    ax2.text(1.35, likes_pos.median(), stats_text, fontsize=9,
             bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))

    sns.despine()
    b64 = _fig_to_base64(fig)
    return b64

def plot_likes_vs_sentiment(df: pd.DataFrame) -> str:
    """点赞数 vs 情感得分散点图，返回 base64。"""
    if df.empty or "likes" not in df.columns:
        return None
    df2 = ensure_sentiment_columns(df)
    valid = df2.dropna(subset=["likes", "sentiment_score"])
    if valid.empty:
        return None

    fig, ax = plt.subplots(figsize=(9, 5.5), dpi=120)
    colors = valid["sentiment_label"].map({"正面": "#27ae60", "中性": "#f39c12", "负面": "#e74c3c", "未知": "#95a5a6"})
    sc = ax.scatter(valid["sentiment_score"], valid["likes"],
                    c=colors, alpha=0.6, s=valid["likes"] * 5 + 20,
                    edgecolors='white', linewidth=0.5)
    ax.set_xlabel("情感得分 (0=负面, 1=正面)", fontsize=12)
    ax.set_ylabel("点赞数", fontsize=12)
    ax.set_title("点赞数与情感得分关联分析（气泡大小=点赞数）", fontsize=14, fontweight='bold')

    # 图例
    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor='#27ae60', label='正面'),
        Patch(facecolor='#f39c12', label='中性'),
        Patch(facecolor='#e74c3c', label='负面'),
    ]
    ax.legend(handles=legend_elements, loc='upper left', fontsize=10)

    ax.axvline(x=0.6, color='#27ae60', linestyle='--', alpha=0.4)
    ax.axvline(x=0.4, color='#e74c3c', linestyle='--', alpha=0.4)

    # 添加趋势线
    if len(valid) >= 3:
        z = np.polyfit(valid["sentiment_score"].values, valid["likes"].values, 1)
        p = np.poly1d(z)
        x_line = np.linspace(valid["sentiment_score"].min(), valid["sentiment_score"].max(), 50)
        ax.plot(x_line, p(x_line), '--', color='#9b59b6', linewidth=1.5, alpha=0.7, label='趋势线')
        ax.legend(handles=legend_elements + [plt.Line2D([0], [0], color='#9b59b6', linestyle='--', label='趋势线')],
                  loc='upper left', fontsize=10)

    ax.grid(True, alpha=0.3)
    sns.despine()
    b64 = _fig_to_base64(fig)
    return b64

def plot_sentiment_by_likes_group(df: pd.DataFrame) -> str:
    """按点赞数分组的情感分布堆叠柱状图，返回 base64。"""
    if df.empty or "likes" not in df.columns:
        return None
    df2 = ensure_sentiment_columns(df)
    valid = df2.dropna(subset=["sentiment_label"])
    # 按点赞数分组
    bins = [0, 1, 5, 10, 50, float('inf')]
    labels = ['0赞', '1-4赞', '5-9赞', '10-49赞', '50+赞']
    valid["likes_group"] = pd.cut(valid["likes"], bins=bins, labels=labels, right=True)

    cross = pd.crosstab(valid["likes_group"], valid["sentiment_label"])
    for col in ["负面", "中性", "正面"]:
        if col not in cross.columns:
            cross[col] = 0
    cross = cross[["正面", "中性", "负面"]]

    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=120)
    colors_bar = ['#27ae60', '#f39c12', '#e74c3c']
    cross.plot(kind='bar', stacked=True, ax=ax, color=colors_bar)
    ax.set_xlabel("点赞数分组", fontsize=12)
    ax.set_ylabel("评论数", fontsize=12)
    ax.set_title("不同点赞数区间的情感分布", fontsize=14, fontweight='bold')
    ax.legend(title="情感倾向")
    ax.set_xticklabels(ax.get_xticklabels(), rotation=0)
    sns.despine()
    b64 = _fig_to_base64(fig)
    return b64

def get_top_comments(df: pd.DataFrame, n: int = 15) -> list:
    """获取点赞最多的 N 条评论，返回列表。"""
    if "likes" not in df.columns:
        return []
    top = df.nlargest(n, "likes")[["content", "likes", "platform", "time"]]
    return top.to_dict(orient="records")

# ===========================
# 兼容旧版文件保存接口
# ===========================
def generate_wordcloud_from_keywords(keywords_with_weight, output_path: str, font_path: str = FONT_PATH):
    ensure_dir(os.path.dirname(output_path) or ".")
    b64 = generate_wordcloud_image(keywords_with_weight, font_path)
    if b64 is None:
        print("[警告] 关键词为空，无法生成词云。")
        return None
    # 从 base64 解码保存
    img_data = base64.b64decode(b64.split(",")[1])
    with open(output_path, "wb") as f:
        f.write(img_data)
    print(f"[OK] 词云已保存：{output_path}")
    return output_path

def plot_sentiment_bar_to_file(df: pd.DataFrame, output_path: str, by_platform: bool = False):
    ensure_dir(os.path.dirname(output_path) or ".")
    if df.empty:
        return None
    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)
    order = ["负面", "中性", "正面"]
    if by_platform:
        sns.countplot(data=df, x="sentiment_label", hue="platform", order=order)
        plt.legend(title="平台")
    else:
        sns.countplot(data=df, x="sentiment_label", order=order)
    plt.xlabel("情感倾向")
    plt.ylabel("评论数")
    plt.title("不同情感倾向的评论数量对比")
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()
    print(f"[OK] 柱状图已保存：{output_path}")
    return output_path

def plot_topic_pie_to_file(df: pd.DataFrame, output_path: str):
    ensure_dir(os.path.dirname(output_path) or ".")
    if df.empty:
        return None
    counts = df["topic"].value_counts()
    if counts.empty:
        return None
    colors = ['#ff8800', '#33aa33', '#dd3333', '#aa88cc', '#996655',
              '#e888b8', '#cccc66', '#cccc33', '#1a80c1', '#6699ff']
    fig, ax = plt.subplots(figsize=(8, 6), dpi=150)
    wedges, _, autotexts = ax.pie(
        counts, colors=colors[:len(counts)], autopct='%.1f%%',
        pctdistance=0.8, startangle=160, textprops={'fontsize': 12}
    )
    ax.legend(wedges, counts.index, loc="center left", bbox_to_anchor=(1, 0, 0.5, 1), fontsize=12)
    ax.set_title('评论话题占比', fontsize=16)
    plt.savefig(output_path, bbox_inches='tight')
    plt.close()
    print(f"[OK] 话题饼图已保存：{output_path}")
    return output_path

# ===========================
# 数据摘要（供 Dashboard 使用）
# ===========================
# ===========================
# 🆕 话题 × 情感交叉分析 —— 一眼看出"哪些方面好、哪些差"
# ===========================
def plot_topic_sentiment_heatmap(df: pd.DataFrame) -> str:
    """话题×情感热力图：每个话题的正面/中性/负面占比。"""
    if df.empty:
        return None
    df2 = ensure_sentiment_columns(df)
    df3 = ensure_topic_column(df2)
    valid = df3.dropna(subset=["topic", "sentiment_label"])
    valid = valid[valid["topic"] != OTHER_TOPIC]
    if valid.empty:
        return None

    # 交叉统计: 话题 vs 情感
    cross = pd.crosstab(valid["topic"], valid["sentiment_label"])
    for col in ["正面", "中性", "负面"]:
        if col not in cross.columns:
            cross[col] = 0
    cross = cross[["正面", "中性", "负面"]]

    # 按正面占比降序排列（正面多的排前面 = 口碑好）
    cross["total"] = cross.sum(axis=1)
    cross["pos_ratio"] = cross["正面"] / cross["total"]
    cross = cross.sort_values("pos_ratio", ascending=False)

    # 转百分比
    cross_pct = cross.copy()
    for col in ["正面", "中性", "负面"]:
        cross_pct[col] = (cross[col] / cross["total"] * 100).round(1)

    topics = cross_pct.index.tolist()
    n_topics = len(topics)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, max(4.5, n_topics * 0.55)), dpi=120,
                                   gridspec_kw={'width_ratios': [2.2, 1]})

    # 左: 堆叠百分比柱状图
    colors_sent = ['#27ae60', '#f39c12', '#e74c3c']
    y_pos = range(n_topics)
    left_pos = [0] * n_topics
    for ci, (col, c) in enumerate(zip(["正面", "中性", "负面"], colors_sent)):
        vals = cross_pct[col].values
        bars = ax1.barh(y_pos, vals, left=left_pos, color=c, alpha=0.85, edgecolor='white', linewidth=0.5)
        # 标注百分比（仅标注 > 8% 的）
        for i, (v, l) in enumerate(zip(vals, left_pos)):
            if v > 8:
                ax1.text(l + v / 2, i, f'{v:.0f}%', ha='center', va='center',
                         fontsize=8, fontweight='bold', color='white')
        left_pos = [l + v for l, v in zip(left_pos, vals)]

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(topics, fontsize=11)
    ax1.set_xlabel("占比 (%)", fontsize=11)
    ax1.set_title("话题 × 情感交叉分析（按口碑排序）", fontsize=13, fontweight='bold')
    ax1.set_xlim(0, 100)
    ax1.invert_yaxis()

    # 图例
    from matplotlib.patches import Patch
    legend_elements = [Patch(facecolor=c, label=l) for c, l in zip(colors_sent, ["正面", "中性", "负面"])]
    ax1.legend(handles=legend_elements, loc='lower right', fontsize=9)

    # 右: 评论数量柱状图（辅助参考）
    counts = cross["total"].values
    bar_colors = [colors_sent[0] if cross["pos_ratio"].iloc[i] >= 0.5 else
                  colors_sent[1] if cross["pos_ratio"].iloc[i] >= 0.3 else
                  colors_sent[2] for i in range(n_topics)]
    ax2.barh(y_pos, counts, color=bar_colors, alpha=0.75, edgecolor='white', linewidth=0.5)
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels([])
    ax2.set_xlabel("评论数", fontsize=11)
    ax2.set_title("各话题评论数", fontsize=13, fontweight='bold')
    ax2.invert_yaxis()
    for i, v in enumerate(counts):
        ax2.text(v + max(counts) * 0.01, i, str(v), va='center', fontsize=10, fontweight='bold', color='#c0d4e0')

    plt.tight_layout()
    b64 = _fig_to_base64(fig)
    return b64


def get_dataset_summary(df: pd.DataFrame) -> dict:
    """返回数据集概览统计信息。"""
    summary = {
        "total_comments": len(df),
        "platforms": df["platform"].value_counts().to_dict() if "platform" in df.columns else {},
    }
    if "likes" in df.columns:
        likes = df["likes"]
        summary["total_likes"] = int(likes.sum())
        summary["avg_likes"] = round(float(likes.mean()), 1)
        summary["max_likes"] = int(likes.max())
    if "time_dt" in df.columns:
        valid = df["time_dt"].dropna()
        if not valid.empty:
            summary["date_range"] = f"{valid.min().strftime('%Y-%m-%d')} ~ {valid.max().strftime('%Y-%m-%d')}"
    return summary

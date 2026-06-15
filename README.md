# 🎧 耳机评论分析 Dashboard

一个开箱即用的耳机评论数据采集与分析系统。自动抓取小红书、知乎等平台的用户评论，提供词云、情感分析、话题归类、点赞关联等深度分析功能。

## ✨ 功能一览

### 📡 数据采集
- **一键启动采集**：自动配置 mitmproxy 代理，拦截小红书/知乎评论 API
- **实时统计**：采集过程中实时显示已抓取评论数、运行时长
- **智能去重**：自动跳过已抓取评论，支持暂停/恢复
- **跨平台代理**：Windows 自动设置系统代理，Mac/Linux 提示手动配置

### 🧹 数据清洗
- 去除 HTML 标签、URL、无效字符
- 分词 + 去停用词（内置 87 个中文停用词）
- 去重、去空、过滤异常评论
- 耳机领域词典（品牌名、技术术语等）

### 📊 基础分析
- **词云**：TF-IDF / TextRank 两种算法，支持点赞加权
- **情感柱状图**：SnowNLP 情感打分，三类分布
- **话题占比**：10 大维度自动归类（音质、降噪、佩戴、连接……）
- **话题×情感交叉**：一眼看出哪些方面口碑好、哪些差
- **热门评论**：按点赞数排序

### 🔬 深度分析
- **点赞加权词云**：高赞评论的关键词权重更高
- **点赞-情感关联**：散点图 + 趋势线
- **情感趋势时间线**：口碑随时间的变化

## 🚀 快速开始

### 方式一：一键启动（推荐）

**Windows：**
```
双击 run.bat
```

**Mac / Linux：**
```bash
chmod +x run.sh
./run.sh
```

首次运行会自动创建虚拟环境并安装依赖（约 2-3 分钟）。

### 方式二：手动安装

```bash
# 1. 创建虚拟环境
python -m venv .venv

# 2. 激活虚拟环境
# Windows:
.venv\Scripts\activate
# Mac/Linux:
source .venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 启动
python app.py
```

### 方式三：安装向导

```bash
python setup.py
```

向导会逐步检查 Python、创建虚拟环境、安装依赖、检查字体。

## 📋 使用流程

1. **打开浏览器**访问 `http://127.0.0.1:5000`
2. **安装证书**（首次）：点击「开始采集」→ 访问 `http://mitm.it` → 下载安装证书
3. **开始采集**：点击「开始采集」→ 在小红书/知乎浏览耳机相关内容 → 评论自动捕获
4. **停止采集**：点击「停止采集」→ 自动恢复系统代理
5. **清洗数据**：点击「清洗全部数据」→ 去重、分词、去停用词
6. **分析数据**：点击各分析按钮查看图表

## 🔧 系统要求

| 项目 | 最低要求 |
|------|---------|
| Python | 3.9+ |
| 操作系统 | Windows 10+ / macOS 10.15+ / Ubuntu 20.04+ |
| 内存 | 2GB+ |
| 浏览器 | Chrome / Edge / Firefox |

### 中文字体要求

词云生成需要系统中文字体：

| 系统 | 默认字体 | 手动安装命令 |
|------|---------|------------|
| Windows | SimHei (黑体) | 无需手动安装 |
| macOS | PingFang (苹方) | 系统自带 |
| Linux | — | `sudo apt install fonts-wqy-zenhei fonts-wqy-microhei` |

## 📁 项目结构

```
bugs_3/
├── app.py                  # Flask Web 服务主程序
├── config.py               # 跨平台配置中心
├── capture_manager.py      # mitmproxy 采集管理器
├── comment_crawler.py      # mitmproxy 插件（评论解析）
├── clean_comments.py       # 数据清洗模块
├── analysis_functions.py   # 分析与可视化核心
├── chinese_stopwords.txt   # 中文停用词表
├── requirements.txt        # Python 依赖清单
├── run.bat                 # Windows 一键启动
├── run.sh                  # Mac/Linux 一键启动
├── setup.py                # 首次安装向导
├── templates/
│   └── dashboard.html      # Dashboard 前端界面
├── raw_comments.csv        # 原始采集数据（自动生成）
├── cleaned_comments.csv    # 清洗后数据（自动生成）
├── outputs/                # 分析图表输出
├── backups/                # 数据自动备份
└── .venv/                  # Python 虚拟环境
```

## ❓ 常见问题

### 采集不到数据？

1. 确认已安装 mitmproxy 证书（访问 `http://mitm.it`）
2. 确认系统代理已设置（Windows 自动，Mac/Linux 手动配置 `127.0.0.1:8080`）
3. 在小红书/知乎浏览耳机相关内容时，确保翻到了评论区

### 词云中文显示为方框？

未安装中文字体。参考上方「中文字体要求」表格安装。

### 启动报错「端口被占用」？

```bash
# Windows
netstat -ano | findstr :5000
taskkill /F /PID <PID>

# Mac/Linux
lsof -i :5000
kill -9 <PID>
```

### Mac/Linux 代理问题？

采集启动后需**手动**配置系统代理为 `127.0.0.1:8080`：
- **macOS**：系统偏好设置 → 网络 → 高级 → 代理 → Web代理(HTTP)
- **Linux**：`export http_proxy=http://127.0.0.1:8080`

### 数据被误删了？

清空数据前会自动备份到 `backups/` 目录，可以从中恢复。

## 🛠️ 技术栈

- **后端**：Flask (Python)
- **前端**：原生 HTML/CSS/JS（无需 Node.js）
- **分词**：jieba
- **情感分析**：SnowNLP
- **可视化**：matplotlib + seaborn + wordcloud
- **关键词**：scikit-learn TF-IDF
- **数据采集**：mitmproxy
- **代理管理**：Windows 注册表 API / 手动配置

## 📄 License

MIT

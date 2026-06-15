import json
import csv
from mitmproxy import ctx, http
from datetime import datetime
import os
import threading

def _load_brand_filters_from_env():
    """
    从环境变量 HEADPHONE_BRANDS 读取品牌过滤关键字（逗号分隔）。
    若为空或不存在，则不过滤（抓取全部评论）。
    """
    val = os.environ.get("HEADPHONE_BRANDS", "").strip()
    if not val:
        return []
    items = [x.strip() for x in val.split(",") if x.strip()]
    return items


class CommentCapture:
    """增强版评论采集器——匹配更多 API 端点，支持子评论，去重写入。"""

    # 文件名
    OUTPUT_FILENAME = "raw_comments.csv"
    # 已写入的评论ID集合（用于去重）
    _written_ids = set()
    _write_lock = threading.Lock()

    def __init__(self):
        self.script_dir = os.path.dirname(os.path.abspath(__file__))
        self.output_csv = os.path.join(self.script_dir, self.OUTPUT_FILENAME)

        # 品牌过滤（默认不过滤）
        self.brand_keywords = _load_brand_filters_from_env()
        if self.brand_keywords:
            ctx.log.info(f"品牌过滤: {self.brand_keywords}")
        else:
            ctx.log.info("品牌过滤: 关闭（全量采集）")

        # 初始化 CSV——仅在文件不存在时写入表头
        if not os.path.exists(self.output_csv):
            with open(self.output_csv, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['platform', 'author', 'content', 'time', 'likes', 'raw_json'])
            ctx.log.info(f"新建 CSV: {self.output_csv}")
        else:
            # 加载已有 ID 用于去重
            self._load_existing_ids()
            ctx.log.info(f"续写 CSV (已有 {len(self._written_ids)} 条): {self.output_csv}")

    def _load_existing_ids(self):
        """从已有 CSV 中加载已写入的评论 ID。增强容错，不会因个别行损坏而中断。"""
        try:
            with open(self.output_csv, 'r', encoding='utf-8', errors='replace') as f:
                reader = csv.DictReader(f)
                if reader.fieldnames is None:
                    ctx.log.warn("CSV 表头缺失，跳过 ID 加载")
                    return
                for row_idx, row in enumerate(reader, start=2):  # 第2行开始（第1行是表头）
                    raw = row.get('raw_json', '')
                    if not raw or not raw.strip():
                        continue
                    try:
                        obj = json.loads(raw)
                        cid = obj.get('id', '')
                        if cid:
                            self._written_ids.add(str(cid))
                    except (json.JSONDecodeError, KeyError, TypeError) as e:
                        # 单行损坏不影响整体加载
                        ctx.log.debug(f"跳过损坏行 #{row_idx}: {e}")
                        continue
        except FileNotFoundError:
            # 文件不存在——可能是首次运行后被删除，正常情况
            ctx.log.info("CSV 文件不存在，从空数据集开始")
        except Exception as e:
            ctx.log.warn(f"加载已有 ID 时出错（将从头开始）: {e}")

    def _passes_brand_filter(self, text: str) -> bool:
        if not self.brand_keywords:
            return True
        t = (text or "").lower()
        for kw in self.brand_keywords:
            if kw.lower() in t:
                return True
        return False

    # ===================== 小红书 =====================
    _XHS_COMMENT_PATTERNS = [
        "/api/sns/web/v2/comment/page",       # 主评论列表
        "/api/sns/web/v2/comment/sub/page",    # 子评论列表
        "/api/sns/web/v1/comment/",            # 旧版 API
        "/api/sns/web/v1/note/comments",       # 笔记评论
    ]

    def _is_xhs_comment_api(self, url: str) -> bool:
        return any(p in url for p in self._XHS_COMMENT_PATTERNS)

    def _parse_xhs_comments(self, data: dict, raw_text: str):
        """解析小红书评论（支持多种 JSON 结构）。"""
        count = 0

        # 主评论
        if isinstance(data, dict):
            comments = data.get('data', {}).get('comments', [])
        elif isinstance(data, list):
            comments = data
        else:
            return 0

        if not isinstance(comments, list):
            return 0

        for comment in comments:
            if not isinstance(comment, dict):
                continue
            cid = comment.get('id', '')
            if not cid:
                continue

            # 去重
            if cid in self._written_ids:
                # 仍然处理子评论
                self._parse_sub_comments(comment)
                continue

            user_info = comment.get('user_info') or {}
            author = user_info.get('nickname', '未知用户')
            content = (comment.get('content') or '').strip()
            if not content:
                # 空内容跳过，但仍处理子评论
                self._parse_sub_comments(comment)
                continue

            # 时间
            create_ts = comment.get('create_time')
            if create_ts:
                try:
                    # 毫秒时间戳
                    time_str = datetime.fromtimestamp(int(create_ts) / 1000).strftime('%Y-%m-%d %H:%M:%S')
                except (OSError, ValueError):
                    time_str = 'N/A'
            else:
                time_str = 'N/A'

            likes = int(comment.get('like_count', 0))
            if isinstance(likes, str):
                try:
                    likes = int(likes)
                except ValueError:
                    likes = 0

            if not self._passes_brand_filter(content):
                # ⚠️ 不匹配品牌过滤时，不入 _written_ids（否则取消过滤后这些ID会永久丢失）
                self._parse_sub_comments(comment)
                continue

            with self._write_lock:
                with open(self.output_csv, 'a', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(['小红书', author, content, time_str, likes,
                                     json.dumps(comment, ensure_ascii=False)])
                self._written_ids.add(cid)
            count += 1

            # 处理子评论
            self._parse_sub_comments(comment)

        return count

    def _parse_sub_comments(self, parent_comment: dict):
        """解析子评论（楼中楼回复）。"""
        subs = parent_comment.get('sub_comments')
        if not subs or not isinstance(subs, list):
            return 0
        count = 0
        for sub in subs:
            if not isinstance(sub, dict):
                continue
            sid = sub.get('id', '')
            if not sid or sid in self._written_ids:
                continue

            # 跳过状态异常的（-2=已删除）
            if sub.get('status') == -2:
                continue

            user_info = sub.get('user_info') or {}
            author = user_info.get('nickname', '未知用户')
            content = (sub.get('content') or '').strip()
            if not content:
                continue

            create_ts = sub.get('create_time')
            if create_ts:
                try:
                    time_str = datetime.fromtimestamp(int(create_ts) / 1000).strftime('%Y-%m-%d %H:%M:%S')
                except (OSError, ValueError):
                    time_str = 'N/A'
            else:
                time_str = 'N/A'

            likes = int(sub.get('like_count', 0))
            if isinstance(likes, str):
                try:
                    likes = int(likes)
                except ValueError:
                    likes = 0

            with self._write_lock:
                with open(self.output_csv, 'a', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(['小红书', author, content, time_str, likes,
                                     json.dumps(sub, ensure_ascii=False)])
                self._written_ids.add(sid)
            count += 1
        return count

    # ===================== 知乎 =====================
    _ZH_COMMENT_PATTERNS = [
        "/api/v4/comment_v5/",
        "/api/v4/comment_v6/",
        "/api/v4/comment_v4/",
        "/api/v4/answers/",           # 回答中可能含评论
    ]

    def _is_zh_comment_api(self, url: str) -> bool:
        return any(p in url for p in self._ZH_COMMENT_PATTERNS)

    def _parse_zh_comments(self, data: dict):
        """解析知乎评论（支持多种 JSON 结构）。"""
        count = 0

        if isinstance(data, dict):
            raw = data.get('data', [])
        elif isinstance(data, list):
            raw = data
        else:
            return 0

        if not isinstance(raw, list):
            return 0

        for comment in raw:
            if not isinstance(comment, dict):
                continue
            cid = comment.get('id', '')
            if not cid or cid in self._written_ids:
                continue

            author_info = comment.get('author') or {}
            author = author_info.get('name', '匿名用户')
            content = (comment.get('content') or '').strip()
            if not content:
                continue

            # 知乎时间戳（秒级）
            create_time = comment.get('created_time') or comment.get('create_time')
            if create_time:
                try:
                    time_str = datetime.fromtimestamp(int(create_time)).strftime('%Y-%m-%d %H:%M:%S')
                except (OSError, ValueError):
                    # 尝试毫秒
                    try:
                        time_str = datetime.fromtimestamp(int(create_time) / 1000).strftime('%Y-%m-%d %H:%M:%S')
                    except (OSError, ValueError):
                        time_str = 'N/A'
            else:
                time_str = 'N/A'

            likes = int(comment.get('like_count', 0))
            if isinstance(likes, str):
                try:
                    likes = int(likes)
                except ValueError:
                    likes = 0

            with self._write_lock:
                with open(self.output_csv, 'a', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(['知乎', author, content, time_str, likes,
                                     json.dumps(comment, ensure_ascii=False)])
                self._written_ids.add(cid)
            count += 1
        return count

    # ===================== 主入口 =====================
    def response(self, flow: http.HTTPFlow):
        url = flow.request.url

        # --- 小红书 ---
        if self._is_xhs_comment_api(url):
            try:
                data = json.loads(flow.response.text)
                n = self._parse_xhs_comments(data, flow.response.text)
                if n > 0:
                    ctx.log.info(f"✅ 小红书 +{n} 条 (总计 {len(self._written_ids)})")
            except Exception as e:
                ctx.log.error(f"❌ 小红书解析错误 ({url[:80]}): {e}")

        # --- 知乎 ---
        elif self._is_zh_comment_api(url):
            try:
                data = json.loads(flow.response.text)
                n = self._parse_zh_comments(data)
                if n > 0:
                    ctx.log.info(f"✅ 知乎 +{n} 条 (总计 {len(self._written_ids)})")
            except Exception as e:
                ctx.log.error(f"❌ 知乎解析错误 ({url[:80]}): {e}")


addons = [CommentCapture()]

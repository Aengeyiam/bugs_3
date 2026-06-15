import pandas as pd
import jieba
import re


class CommentCleaner:
    def __init__(self, input_csv, output_csv):
        self.input_csv = input_csv
        self.output_csv = output_csv

        # 自备中文停用字表，nltk中stopwords无法下载
        with open('chinese_stopwords.txt', encoding='utf-8') as f:
            self.stopwords = set(line.strip() for line in f)

        # 注入耳机领域词典，提升分词在品牌/技术名词上的表现（不改变原有功能）
        domain_terms = [
            # 品牌与系列
            "AirPods", "AirPods Pro", "AirPods Pro 2", "FreeBuds", "Buds", "Beats",
            "索尼", "Sony", "SONY", "森海", "森海塞尔", "Sennheiser", "漫步者", "Edifier",
            "Bose", "JBL", "一加", "OPPO", "vivo", "华为", "小米", "荣耀", "铁三角",
            "Audio-Technica", "舒尔", "Shure", "Nothing",
            # 编解码与连接
            "AAC", "SBC", "aptX", "aptX Adaptive", "aptX HD", "LDAC", "LC3", "LHDC",
            "蓝牙", "多点", "配对",
            # 功能
            "ANC", "主动降噪", "通透", "空间音频", "头部追踪", "入耳检测", "通话降噪", "游戏模式",
            "Type-C", "EQ", "均衡器"
        ]
        for w in domain_terms:
            try:
                jieba.add_word(w)
            except Exception:
                pass

    def clean_text(self, text):
        if not isinstance(text, str):
            return ''
        # 去掉HTML标签
        text = re.sub(r'<[^>]+>', '', text)
        # 去除网址
        text = re.sub(r'http[s]?://\S+', '', text)
        # 去除特殊符号，只保留中英文和常用标点，防止乱码
        text = re.sub(r'[^\u4e00-\u9fa5a-zA-Z0-9。，！？,.!\?\s\-]', '', text)
        # 多余空白合并
        text = re.sub(r'\s+', ' ', text).strip()
        return text

    def tokenize_and_remove_stopwords(self, text):
        tokens = list(jieba.cut(text))
        tokens = [t for t in tokens if t.strip() and t not in self.stopwords]
        return ' '.join(tokens)

    def remove_invalid_comments(self, df):
        # 去除空、重复评论
        df = df.drop_duplicates(subset=['content'])
        df = df[df['content'].str.strip().astype(bool)]

        # 简单去除无效字符过多的评论（比如连续字符超过阈值）
        def is_valid(text):
            # 连续特殊字符个数超过10视为无效
            return not bool(re.search(r'(.)\1{10,}', text))

        df = df[df['content'].apply(is_valid)]
        return df

    def process(self):
        df = pd.read_csv(self.input_csv, encoding='utf-8')
        print(f"读取 {len(df)} 条评论")

        # 清洗原始评论内容
        df['content'] = df['content'].apply(self.clean_text)

        # 过滤无效评论
        df = self.remove_invalid_comments(df)
        print(f"过滤后剩余 {len(df)} 条评论")

        # 分词并去停用词
        df['content_processed'] = df['content'].apply(self.tokenize_and_remove_stopwords)

        # 存储结果
        df.to_csv(self.output_csv, index=False, encoding='utf-8-sig')
        print(f"清洗后文件已保存: {self.output_csv}")


if __name__ == '__main__':
    cleaner = CommentCleaner('raw_comments.csv', 'cleaned_comments.csv')
    cleaner.process()
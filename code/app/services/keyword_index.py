import logging
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer

from ..models.schemas import SearchResult
from .document_store import DocumentStore
from .parser import HtmlParser
from .tokenizer import Tokenizer

logger = logging.getLogger(__name__)


class KeywordIndex:
    """TF-IDF 关键词检索引擎，基于 jieba 分词 + scikit-learn TfidfVectorizer。"""

    def __init__(self, store: DocumentStore, tokenizer: Tokenizer):
        self._store = store
        self._tokenizer = tokenizer
        self._vectorizer = TfidfVectorizer(
            tokenizer=lambda x: x.split(),
            lowercase=False,
            norm="l2",
            token_pattern=None,
        )
        self._corpus: list[tuple[str, str]] = []  # (doc_id, tokenized_text)
        self._matrix: csr_matrix | None = None

    def index_document(self, doc_id: str, text: str) -> None:
        tokenized = " ".join(self._tokenizer.tokenize(text))
        # 更新或追加语料
        for i, (cid, _) in enumerate(self._corpus):
            if cid == doc_id:
                self._corpus[i] = (doc_id, tokenized)
                break
        else:
            self._corpus.append((doc_id, tokenized))
        self._rebuild_matrix()

    def search(self, query: str, top_k: int = 10) -> list[SearchResult]:
        if self._matrix is None or self._matrix.shape[0] == 0:
            return []

        query_tokens = self._tokenizer.tokenize(query)
        if not query_tokens:
            return []

        query_str = " ".join(query_tokens)
        try:
            query_vec = self._vectorizer.transform([query_str])
        except ValueError:
            return []

        # 余弦相似度（L2 归一化后内积即余弦相似度）
        scores = (self._matrix @ query_vec.T).toarray().flatten()

        # 按分数降序排列
        ranked_indices = np.argsort(scores)[::-1]
        results: list[SearchResult] = []
        for idx in ranked_indices:
            score = float(scores[idx])
            if score <= 0:
                continue
            doc_id, _ = self._corpus[idx]
            doc = self._store.get(doc_id)
            if doc is None:
                continue
            snippet = self._generate_snippet(doc.text, query_tokens)
            results.append(
                SearchResult(
                    id=doc.id,
                    title=doc.title,
                    snippet=snippet,
                    score=round(score, 4),
                )
            )
            if len(results) >= top_k:
                break

        return results

    def _rebuild_matrix(self) -> None:
        if not self._corpus:
            self._matrix = None
            return
        texts = [text for _, text in self._corpus]
        self._matrix = self._vectorizer.fit_transform(texts)

    def _generate_snippet(
        self, doc_text: str, query_tokens: list[str], window: int = 30
    ) -> str:
        """在文档原文中查找第一个匹配 token 的位置，截取上下文窗口。"""
        best_pos = -1
        for token in query_tokens:
            pos = doc_text.find(token)
            if pos != -1:
                best_pos = pos
                break

        if best_pos == -1:
            # 无精确匹配时，返回文本开头
            return doc_text[: window * 2] + ("..." if len(doc_text) > window * 2 else "")

        start = max(0, best_pos - window)
        end = min(len(doc_text), best_pos + window)
        prefix = "..." if start > 0 else ""
        suffix = "..." if end < len(doc_text) else ""
        return prefix + doc_text[start:end] + suffix

    def load_from_disk(self, data_dir: Path, parser: HtmlParser) -> int:
        """从磁盘批量加载 HTML 文件到索引。"""
        html_files = sorted(data_dir.glob("*.html"))
        if not html_files:
            logger.warning("No .html files found in %s", data_dir)
            return 0

        for filepath in html_files:
            doc_id = filepath.stem
            html = filepath.read_text(encoding="utf-8")
            parsed = parser.parse(html)
            self._store.add(doc_id, html, parsed.title, parsed.text)
            tokenized = " ".join(self._tokenizer.tokenize(parsed.text))
            self._corpus.append((doc_id, tokenized))

        self._rebuild_matrix()
        logger.info("Loaded %d documents from %s", len(html_files), data_dir)
        return len(html_files)

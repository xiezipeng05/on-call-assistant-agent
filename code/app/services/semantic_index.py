import logging

import faiss
import numpy as np

from ..models.schemas import SearchResult
from .document_store import DocumentStore
from .embedding import EmbeddingService

logger = logging.getLogger(__name__)


class SemanticIndex:
    """FAISS 语义检索引擎，基于 BGE 中文嵌入 + IndexFlatIP 内积搜索。"""

    def __init__(self, store: DocumentStore, embedder: EmbeddingService):
        self._store = store
        self._embedder = embedder
        dim = embedder.dim
        self._index = faiss.IndexFlatIP(dim)  # 内积 = 余弦相似度（L2 归一化后）
        self._id_list: list[str] = []  # FAISS 行号 → doc_id 映射

    def index_document(self, doc_id: str, text: str) -> None:
        """新增/更新单篇文档的嵌入向量。"""
        vec = self._embedder.encode(text)
        vec = vec.reshape(1, -1).astype(np.float32)
        faiss.normalize_L2(vec)  # L2 归一化，使内积等价于余弦相似度

        # 如果 doc_id 已存在，移除旧向量再添加新向量（FAISS 不支持原地更新）
        if doc_id in self._id_list:
            idx = self._id_list.index(doc_id)
            # 用新向量覆盖：标记旧 id 为待删除，追加新向量后重建
            self._id_list.pop(idx)
            # 全量重建（100 条文档重建 < 1ms）
            self._rebuild_from_store()
        else:
            self._index.add(vec)
            self._id_list.append(doc_id)

    def search(self, query: str, top_k: int = 10) -> list[SearchResult]:
        """执行语义搜索，返回按相关性排序的结果列表。"""
        if self._index.ntotal == 0:
            return []

        # 编码 + 归一化查询向量
        query_vec = self._embedder.encode(query)
        query_vec = query_vec.reshape(1, -1).astype(np.float32)
        faiss.normalize_L2(query_vec)

        distances, indices = self._index.search(query_vec, min(top_k, self._index.ntotal))

        results: list[SearchResult] = []
        for dist, idx in zip(distances[0], indices[0]):
            if idx < 0 or idx >= len(self._id_list):
                continue
            doc_id = self._id_list[idx]
            doc = self._store.get(doc_id)
            if doc is None:
                continue
            # 内积值映射到 [0, 1]
            score = max(0.0, min(1.0, (float(dist) + 1.0) / 2.0))
            snippet = self._generate_snippet(doc.text)
            results.append(
                SearchResult(
                    id=doc.id,
                    title=doc.title,
                    snippet=snippet,
                    score=round(score, 4),
                )
            )

        return results

    def build_from_store(self) -> int:
        """从 DocumentStore 全量构建 FAISS 索引，利用批量编码加速。"""
        docs = self._store.get_all()
        if not docs:
            logger.warning("No documents in store to build semantic index.")
            return 0

        texts = [doc.text for doc in docs]
        vectors = self._embedder.encode_batch(texts)
        vectors = vectors.astype(np.float32)
        faiss.normalize_L2(vectors)

        # 重建索引
        dim = self._embedder.dim
        self._index = faiss.IndexFlatIP(dim)
        self._index.add(vectors)
        self._id_list = [doc.id for doc in docs]

        logger.info("Built semantic index with %d documents.", len(docs))
        return len(docs)

    def _rebuild_from_store(self) -> None:
        """内部全量重建（用于更新后重新对齐 FAISS 行号与 _id_list）。"""
        vectors = []
        new_id_list = []
        for doc_id in self._id_list:
            doc = self._store.get(doc_id)
            if doc is None:
                continue
            vec = self._embedder.encode(doc.text)
            vectors.append(vec)
            new_id_list.append(doc_id)

        if not vectors:
            self._index = faiss.IndexFlatIP(self._embedder.dim)
            self._id_list = []
            return

        vecs = np.array(vectors, dtype=np.float32)
        faiss.normalize_L2(vecs)
        self._index = faiss.IndexFlatIP(self._embedder.dim)
        self._index.add(vecs)
        self._id_list = new_id_list

    def _generate_snippet(self, doc_text: str, max_len: int = 200) -> str:
        """截取文档开头作为摘要（语义搜索无关键词匹配点）。"""
        if len(doc_text) <= max_len:
            return doc_text
        return doc_text[:max_len] + "..."

    @property
    def count(self) -> int:
        return self._index.ntotal

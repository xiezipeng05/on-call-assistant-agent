import logging
import os

import numpy as np
from fastembed import TextEmbedding

logger = logging.getLogger(__name__)

# 中文语义嵌入模型：BAAI/bge-small-zh-v1.5，ONNX 版输出 512 维
DEFAULT_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")

# 国内 HuggingFace 镜像（hf-mirror.com），必须在 import fastembed 前设置
_HF_MIRROR = os.getenv("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_ENDPOINT", _HF_MIRROR)


class EmbeddingService:
    """嵌入服务，封装 FastEmbed ONNX 推理引擎，提供文本向量化接口。"""

    def __init__(self, model_name: str = DEFAULT_MODEL):
        logger.info(
            "Loading embedding model: %s (HF_ENDPOINT=%s) ...",
            model_name,
            _HF_MIRROR,
        )
        self._model = TextEmbedding(model_name=model_name)
        # 预热：触发模型下载和 ONNX Session 初始化
        logger.info("Warming up embedding model...")
        _ = list(self._model.embed(["test"]))
        logger.info("Embedding model ready. dim=%d", self.dim)

    @property
    def dim(self) -> int:
        return self._model.embedding_size

    def encode(self, text: str) -> np.ndarray:
        """对单段文本生成 (dim,) 的 float32 嵌入向量。"""
        results = list(self._model.embed([text]))
        return results[0].astype(np.float32)

    def encode_batch(self, texts: list[str]) -> np.ndarray:
        """批量编码，返回 (len(texts), dim) 的 float32 数组。"""
        results = list(self._model.embed(texts))
        return np.array([r.astype(np.float32) for r in results])

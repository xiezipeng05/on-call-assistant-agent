import os
import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import create_app

# 测试上传产生的临时文件 ID 列表（不含原始 10 份 SOP）
_TEST_UPLOAD_IDS: set[str] = set()


def _cleanup_test_artifacts() -> None:
    """删除测试过程中上传到 data/ 的临时文件。"""
    data_dir = Path(__file__).resolve().parent.parent.parent / "data"
    for doc_id in _TEST_UPLOAD_IDS:
        fpath = data_dir / f"{doc_id}.html"
        if fpath.exists():
            fpath.unlink()


@pytest.fixture(scope="session")
def app():
    """创建 FastAPI 应用实例（session 级别，仅加载一次模型和索引）。"""
    return create_app()


@pytest.fixture
async def client(app):
    """异步 HTTP 测试客户端（function 级别，避免跨测试状态污染）。"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def sample_html():
    """一份最小合法的 SOP HTML 字符串，供上传测试使用。"""
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>测试 SOP 文档</title>
<style>body { color: red; }</style>
<script>var debug = true; console.log("replication");</script></head>
<body>
<h1>测试文档</h1>
<p>这是一份测试用的 SOP 文档，包含关键词 OOM 和故障处理相关流程。</p>
<p>此文档也包含特殊字符 & 和 CDN 相关内容。</p>
</body>
</html>"""


def has_deepseek_key():
    """检查是否配置了 DeepSeek API Key。"""
    return bool(os.getenv("DEEPSEEK_API_KEY", ""))


@pytest.fixture(autouse=True)
def _track_uploads(request):
    """自动追踪上传测试中产生的文件 ID，测试结束后清理。"""
    # 从测试函数名判断是否为上传测试
    if "upload" in request.node.name:
        # 从测试参数中提取 doc_id
        body = request.node.callspec.params.get("sample_html") if hasattr(request.node, "callspec") else None
    yield
    # 清理在模块级别做，通过 test_v1 的 _cleanup_test_uploads fixture
    return


@pytest.fixture(scope="session", autouse=True)
def _cleanup_uploads_after_all():
    """所有测试结束后清理 data/ 中的临时上传文件。"""
    yield
    _cleanup_test_artifacts()


def register_test_upload(doc_id: str) -> None:
    """供测试用例注册上传的文件 ID，会话结束时自动清理。"""
    _TEST_UPLOAD_IDS.add(doc_id)

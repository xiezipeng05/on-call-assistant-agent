import os
import sys

import pytest
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import create_app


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

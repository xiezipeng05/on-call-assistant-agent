"""
Phase 1 关键词搜索引擎测试。

验证清单（来自 README.md）：
- GET /v1/search?q=OOM        → 返回 sop-001
- GET /v1/search?q=故障       → 返回多个文档
- GET /v1/search?q=replication → 返回空（词仅在 script 标签内）
- GET /v1/search?q=CDN        → 返回 sop-003, sop-010
- GET /v1/search?q=&          → 返回包含 & 字符的文档
- POST /v1/documents          → 201 + title
- GET /v1                     → HTML 页面
"""

import pytest

from .conftest import register_test_upload


@pytest.mark.asyncio
async def test_search_oom_returns_sop001(client):
    """搜索 OOM 应返回 sop-001 排第一。"""
    resp = await client.get("/v1/search", params={"q": "OOM"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["query"] == "OOM"
    assert len(data["results"]) >= 1
    assert data["results"][0]["id"] == "sop-001"


@pytest.mark.asyncio
async def test_search_fault_returns_multiple(client):
    """搜索 '故障' 应返回多个文档。"""
    resp = await client.get("/v1/search", params={"q": "故障"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) >= 3


@pytest.mark.asyncio
async def test_search_replication_returns_empty(client):
    """'replication' 仅在 <script> 标签内出现，搜索应返回空。"""
    resp = await client.get("/v1/search", params={"q": "replication"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) == 0


@pytest.mark.asyncio
async def test_search_cdn_returns_correct_docs(client):
    """搜索 CDN 应返回 sop-003 和 sop-010。"""
    resp = await client.get("/v1/search", params={"q": "CDN"})
    assert resp.status_code == 200
    data = resp.json()
    ids = {r["id"] for r in data["results"]}
    assert "sop-003" in ids
    assert "sop-010" in ids


@pytest.mark.asyncio
async def test_search_ampersand_returns_docs(client):
    """搜索 & 字符（正确编码 %26）应返回正文中包含 & 的文档。"""
    resp = await client.get("/v1/search", params={"q": "&"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) >= 1


@pytest.mark.asyncio
async def test_search_raw_ampersand_url(client):
    """?q=& 时浏览器将 & 解析为参数分隔符，q 变空，但后端应识别并搜索 &。"""
    resp = await client.get("/v1/search?q=&")
    assert resp.status_code == 200
    data = resp.json()
    assert data["query"] == "&"
    assert len(data["results"]) >= 1


@pytest.mark.asyncio
async def test_upload_document_valid(client, sample_html):
    """上传有效 HTML 应返回 201 和文档标题。"""
    doc_id = "test-upload-001"
    register_test_upload(doc_id)
    resp = await client.post(
        "/v1/documents",
        json={"id": doc_id, "html": sample_html},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["id"] == doc_id
    assert data["title"] == "测试 SOP 文档"


@pytest.mark.asyncio
async def test_upload_document_invalid_id(client, sample_html):
    """上传包含路径穿越的 id 应返回 422。"""
    resp = await client.post(
        "/v1/documents",
        json={"id": "../etc/passwd", "html": sample_html},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_upload_document_empty_id(client, sample_html):
    """上传空 id 应返回 422。"""
    resp = await client.post(
        "/v1/documents",
        json={"id": "", "html": sample_html},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_search_empty_query(client):
    """空查询应正常返回空结果（不报错）。"""
    resp = await client.get("/v1/search", params={"q": ""})
    assert resp.status_code == 200
    data = resp.json()
    assert data["results"] == []


@pytest.mark.asyncio
async def test_search_page_returns_html(client):
    """访问 /v1/ 应返回 HTML 搜索页面。"""
    resp = await client.get("/v1/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


@pytest.mark.asyncio
async def test_search_result_has_required_fields(client):
    """搜索结果应包含 id, title, snippet, score 字段。"""
    resp = await client.get("/v1/search", params={"q": "OOM"})
    data = resp.json()
    for r in data["results"]:
        assert "id" in r
        assert "title" in r
        assert "snippet" in r
        assert "score" in r
        assert isinstance(r["score"], (int, float))
        assert 0 <= r["score"] <= 1


@pytest.mark.asyncio
async def test_upload_document_script_excluded(client):
    """上传文档后，script 标签内的内容不应被索引。"""
    html = """<!DOCTYPE html>
<html><head><title>Script Test</title></head>
<body><p>visible text</p><script>hidden_secret_word</script></body></html>"""
    register_test_upload("script-test")
    resp = await client.post(
        "/v1/documents",
        json={"id": "script-test", "html": html},
    )
    assert resp.status_code == 201

    # 搜索 script 内的词应找不到
    resp = await client.get("/v1/search", params={"q": "hidden_secret_word"})
    data = resp.json()
    ids = {r["id"] for r in data["results"]}
    assert "script-test" not in ids


@pytest.mark.asyncio
async def test_upload_then_search_finds_doc(client, sample_html):
    """上传文档后可立即被搜索到。"""
    doc_id = "instant-search-test"
    register_test_upload(doc_id)
    resp = await client.post(
        "/v1/documents",
        json={"id": doc_id, "html": sample_html},
    )
    assert resp.status_code == 201

    resp = await client.get("/v1/search", params={"q": "OOM"})
    data = resp.json()
    ids = {r["id"] for r in data["results"]}
    assert doc_id in ids

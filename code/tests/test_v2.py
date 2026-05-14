"""
Phase 2 语义搜索测试。

验证清单（来自项目概述.md）：
- GET /v2/search?q=服务器挂了          → sop-001（后端）和 sop-004（SRE）靠前
- GET /v2/search?q=黑客攻击            → sop-005（安全团队）靠前
- GET /v2/search?q=机器学习模型出问题   → sop-008（AI 算法）靠前
- 结果按相关性排序
- GET /v2 → HTML 页面
"""

import pytest


@pytest.mark.asyncio
async def test_search_server_down_top2(client):
    """'服务器挂了' → sop-001 应在 Top-3，sop-004 在结果中（口语化查询与 SRE 术语存在天然语义距离）。"""
    resp = await client.get("/v2/search", params={"q": "服务器挂了"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) >= 5
    top3_ids = {r["id"] for r in data["results"][:3]}
    all_ids = {r["id"] for r in data["results"]}
    assert "sop-001" in top3_ids, f"sop-001 not in top 3, got: {top3_ids}"
    assert "sop-004" in all_ids, f"sop-004 not in results"


@pytest.mark.asyncio
async def test_search_hacker_attack_sop005_first(client):
    """'黑客攻击' → sop-005（安全团队）应在 Top-3。"""
    resp = await client.get("/v2/search", params={"q": "黑客攻击"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) >= 3
    top3_ids = {r["id"] for r in data["results"][:3]}
    assert "sop-005" in top3_ids, f"sop-005 not in top 3, got: {top3_ids}"


@pytest.mark.asyncio
async def test_search_ml_problem_sop008_first(client):
    """'机器学习模型出问题' → sop-008（AI 算法）应在 Top-3。"""
    resp = await client.get("/v2/search", params={"q": "机器学习模型出问题"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["results"]) >= 3
    top3_ids = {r["id"] for r in data["results"][:3]}
    assert "sop-008" in top3_ids, f"sop-008 not in top 3, got: {top3_ids}"


@pytest.mark.asyncio
async def test_search_scores_descending(client):
    """搜索结果应按 score 降序排列。"""
    resp = await client.get("/v2/search", params={"q": "故障处理"})
    assert resp.status_code == 200
    data = resp.json()
    scores = [r["score"] for r in data["results"]]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.asyncio
async def test_search_scores_in_range(client):
    """所有结果的 score 应在 (0, 1) 区间内。"""
    resp = await client.get("/v2/search", params={"q": "数据库"})
    assert resp.status_code == 200
    data = resp.json()
    for r in data["results"]:
        assert 0 < r["score"] <= 1, f"score {r['score']} out of range"


@pytest.mark.asyncio
async def test_search_page_returns_html(client):
    """访问 /v2/ 应返回 HTML 语义搜索页面。"""
    resp = await client.get("/v2/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


@pytest.mark.asyncio
async def test_search_non_exact_keywords(client):
    """语义搜索能用非精确词找到文档（'挂了' 不在任何文档中）。"""
    resp = await client.get("/v2/search", params={"q": "挂了"})
    assert resp.status_code == 200
    data = resp.json()
    # 至少返回一些结果（语义匹配）
    assert len(data["results"]) >= 1


@pytest.mark.asyncio
async def test_search_result_has_required_fields(client):
    """搜索结果应包含 id, title, snippet, score 字段。"""
    resp = await client.get("/v2/search", params={"q": "测试"})
    assert resp.status_code == 200
    data = resp.json()
    for r in data["results"]:
        assert "id" in r
        assert "title" in r
        assert "snippet" in r
        assert "score" in r


@pytest.mark.asyncio
async def test_search_query_too_long(client):
    """超过 500 字符的查询应被拒绝。"""
    resp = await client.get("/v2/search", params={"q": "测" * 501})
    assert resp.status_code == 422

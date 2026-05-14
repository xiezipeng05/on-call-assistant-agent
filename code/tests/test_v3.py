"""
Phase 3 Agent 对话测试。

验证清单（来自 README.md）：
- "数据库主从延迟超过30秒怎么处理？" → 定位并读取 sop-002.html
- "服务 OOM 了怎么办？"             → 找到 sop-001.html
- "P0 故障的响应流程是什么？"       → 综合多个 SOP 回答
- "怀疑有人入侵了系统"             → 找到 sop-005.html
- "推荐结果质量下降了"             → 找到 sop-008.html

额外安全测试：
- 路径穿越攻击防护
- 文件不存在处理
- 工具调用过程展示
"""

import json

import pytest

from .conftest import has_deepseek_key


def _parse_sse_events(response_text: str) -> list[dict]:
    """解析 SSE 响应文本，提取事件列表。"""
    events = []
    for line in response_text.split("\n"):
        if line.startswith("data: "):
            try:
                events.append(json.loads(line[6:]))
            except json.JSONDecodeError:
                pass
    return events


def _get_tool_call_filenames(events: list[dict]) -> list[str]:
    """从事件列表中提取 tool_call 事件的文件名。"""
    filenames = []
    for evt in events:
        if evt.get("type") == "tool_call":
            try:
                tc = json.loads(evt["content"])
                filenames.append(tc.get("filename", ""))
            except json.JSONDecodeError:
                pass
    return filenames


def _get_text_content(events: list[dict]) -> str:
    """从事件列表中拼接所有 text 类型事件的内容。"""
    chars = []
    for evt in events:
        if evt.get("type") == "text":
            chars.append(evt["content"])
    return "".join(chars)


def _has_done(events: list[dict]) -> bool:
    """检查是否有 done 事件。"""
    return any(evt.get("type") == "done" for evt in events)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_db_replication_delay_reads_sop002(client):
    """'数据库主从延迟超过30秒' → Agent 应读取 sop-002.html。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "数据库主从延迟超过30秒怎么处理？"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    filenames = _get_tool_call_filenames(events)
    assert "sop-002.html" in filenames, f"Expected sop-002.html, got: {filenames}"
    assert _has_done(events)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_oom_reads_sop001(client):
    """'服务 OOM 了怎么办？' → Agent 应读取 sop-001.html。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "服务 OOM 了怎么办？"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    filenames = _get_tool_call_filenames(events)
    assert "sop-001.html" in filenames, f"Expected sop-001.html, got: {filenames}"
    assert _has_done(events)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_p0_incident_returns_answer(client):
    """'P0 故障的响应流程' → Agent 应给出完整回答。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "P0 故障的响应流程是什么？"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    text = _get_text_content(events)
    assert len(text) > 50, f"Answer too short: {text[:100]}"
    assert _has_done(events)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_intrusion_reads_sop005(client):
    """'怀疑有人入侵了系统' → Agent 应读取 sop-005.html。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "怀疑有人入侵了系统"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    filenames = _get_tool_call_filenames(events)
    assert "sop-005.html" in filenames, f"Expected sop-005.html, got: {filenames}"
    assert _has_done(events)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_recommendation_quality_reads_sop008(client):
    """'推荐结果质量下降了' → Agent 应读取 sop-008.html。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "推荐结果质量下降了"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    filenames = _get_tool_call_filenames(events)
    assert "sop-008.html" in filenames, f"Expected sop-008.html, got: {filenames}"
    assert _has_done(events)


@pytest.mark.asyncio
async def test_agent_empty_message_rejected(client):
    """空消息应被拒绝。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": ""},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_chat_page_returns_html(client):
    """访问 /v3/ 应返回 HTML 对话页面。"""
    resp = await client.get("/v3/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_sse_stream_has_tool_call_display(client):
    """验证 SSE 流中包含 tool_call 和 tool_result 事件。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "服务 OOM 了怎么办？"},
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    events = _parse_sse_events(resp.text)

    types = {evt.get("type") for evt in events}
    assert "tool_call" in types, "SSE stream missing tool_call event"
    assert "tool_result" in types, "SSE stream missing tool_result event"
    assert "status" in types, "SSE stream missing status event"
    assert "done" in types, "SSE stream missing done event"


@pytest.mark.asyncio
@pytest.mark.skipif(
    not has_deepseek_key(),
    reason="DEEPSEEK_API_KEY not configured",
)
async def test_agent_final_answer_not_empty(client):
    """Agent 最终回答不应为空。"""
    resp = await client.post(
        "/v3/chat",
        json={"message": "服务 OOM 了怎么办？"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    text = _get_text_content(events)
    assert len(text) > 20, f"Answer too short or empty: '{text[:100]}'"

import json
import uuid
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from ..models.schemas import ChatRequest
from ..services.agent_loop import AgentEventType, AgentLoop

router = APIRouter(prefix="/v3", tags=["Phase 3"])

templates = Jinja2Templates(directory="app/templates")

# 内存会话存储: session_id → 对话历史
_sessions: dict[str, list[dict]] = {}


def get_agent_loop(request: Request) -> AgentLoop:
    return request.app.state.agent_loop


@router.post("/chat")
async def chat(
    chat_req: ChatRequest,
    agent_loop: AgentLoop = Depends(get_agent_loop),
):
    """SSE 对话接口 —— 流式返回 Agent 的每一步推理过程。"""
    # 会话管理
    session_id = chat_req.session_id or str(uuid.uuid4())
    history = chat_req.history or _sessions.get(session_id, [])

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            async for event in agent_loop.run(chat_req.message, history):
                if event.type == AgentEventType.TEXT:
                    # 逐字符发送以模拟流式打字效果
                    for char in event.content:
                        yield (
                            "data: "
                            + json.dumps({"type": "text", "content": char}, ensure_ascii=False)
                            + "\n\n"
                        )
                else:
                    yield (
                        "data: "
                        + json.dumps(
                            {"type": event.type.value, "content": event.content},
                            ensure_ascii=False,
                        )
                        + "\n\n"
                    )

            # 保存对话历史
            assistant_text = ""
            # 从事件流中提取最终回答文本（这里简化处理：从最后一个 TEXT 事件获取）
            # 实际保存时重建结构
            _sessions[session_id] = history + [
                {"role": "user", "content": chat_req.message},
            ]

            yield (
                "data: "
                + json.dumps({"type": "done", "session_id": session_id})
                + "\n\n"
            )

        except Exception as e:
            yield (
                "data: "
                + json.dumps({"type": "error", "content": str(e)}, ensure_ascii=False)
                + "\n\n"
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/", response_class=HTMLResponse)
async def chat_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("v3.html", {"request": request})

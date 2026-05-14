import asyncio
import json
import uuid
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..models.schemas import ChatRequest
from ..services.agent_loop import AgentEventType, AgentLoop

router = APIRouter(prefix="/v3", tags=["Phase 3"])

templates = Jinja2Templates(directory="app/templates")

_sessions: dict[str, list[dict]] = {}
_cancel_events: dict[str, asyncio.Event] = {}


class CancelRequest(BaseModel):
    request_id: str


async def _error_stream(message: str) -> AsyncGenerator[str, None]:
    """生成仅包含一条 error 事件的 SSE 流。"""
    yield "data: " + json.dumps({"type": "error", "content": message}, ensure_ascii=False) + "\n\n"


def get_agent_loop(request: Request) -> AgentLoop:
    return request.app.state.agent_loop


@router.post("/chat/cancel")
async def cancel_chat(cancel_req: CancelRequest):
    event = _cancel_events.get(cancel_req.request_id)
    if event:
        event.set()
        return {"status": "cancelled", "request_id": cancel_req.request_id}
    return {"status": "not_found", "request_id": cancel_req.request_id}


@router.post("/chat")
async def chat(
    chat_req: ChatRequest,
    agent_loop: AgentLoop | None = Depends(get_agent_loop),
):
    """SSE 对话接口 —— 流式返回 Agent 的每一步推理过程。"""
    if agent_loop is None:
        return StreamingResponse(
            _error_stream("DEEPSEEK_API_KEY 未配置，Agent 对话不可用。请在 .env 中设置后重启服务。"),
            media_type="text/event-stream",
        )

    session_id = chat_req.session_id or str(uuid.uuid4())
    request_id = str(uuid.uuid4())
    history = chat_req.history or _sessions.get(session_id, [])

    cancel_event = asyncio.Event()
    _cancel_events[request_id] = cancel_event

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            async for event in agent_loop.run(
                chat_req.message, history, cancel_event=cancel_event
            ):
                if event.type == AgentEventType.TEXT:
                    for char in event.content:
                        yield (
                            "data: "
                            + json.dumps(
                                {"type": "text", "content": char}, ensure_ascii=False
                            )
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

            _sessions[session_id] = history + [
                {"role": "user", "content": chat_req.message},
            ]

            yield (
                "data: "
                + json.dumps(
                    {"type": "done", "session_id": session_id, "request_id": request_id}
                )
                + "\n\n"
            )

        except Exception as e:
            yield (
                "data: "
                + json.dumps({"type": "error", "content": str(e)}, ensure_ascii=False)
                + "\n\n"
            )
        finally:
            _cancel_events.pop(request_id, None)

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
    return templates.TemplateResponse(
        "v3.html", {"request": request, "current_page": "v3"}
    )

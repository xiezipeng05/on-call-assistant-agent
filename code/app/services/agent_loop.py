import asyncio
import json
import logging
from dataclasses import dataclass
from enum import Enum

from .llm_client import LLMClient, LLMResponse
from .tool_executor import ALL_TOOLS, ToolExecutor, ToolResult

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 5

# API 允许的消息字段（role 级别）
_ALLOWED_MESSAGE_FIELDS: dict[str, set[str]] = {
    "system": {"role", "content"},
    "user": {"role", "content"},
    "assistant": {"role", "content", "tool_calls", "reasoning_content"},
    "tool": {"role", "tool_call_id", "content"},
}


def _sanitize_history(history: list[dict]) -> list[dict]:
    """移除历史消息中不属于 API 的字段，避免 DeepSeek 反序列化报错。"""
    clean = []
    for msg in history:
        role = msg.get("role", "")
        allowed = _ALLOWED_MESSAGE_FIELDS.get(role, {"role", "content"})
        # 仅保留 role 和该角色允许的字段
        clean.append({k: v for k, v in msg.items() if k in allowed})
    return clean


class AgentEventType(str, Enum):
    STATUS = "status"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    TEXT = "text"
    ERROR = "error"
    DONE = "done"


@dataclass
class AgentEvent:
    type: AgentEventType
    content: str
    metadata: dict | None = None


class AgentLoop:
    """Agent 主循环，编排 LLM 推理与工具执行，通过异步生成器暴露每一步状态。"""

    def __init__(
        self,
        llm: LLMClient,
        executor: ToolExecutor,
        max_iterations: int = MAX_ITERATIONS,
    ):
        self._llm = llm
        self._executor = executor
        self._max_iterations = max_iterations

    async def run(
        self,
        user_message: str,
        history: list[dict] | None = None,
        cancel_event: asyncio.Event | None = None,
    ):
        """主循环 —— 异步生成器，yield AgentEvent 表示每一步进展。"""
        yield AgentEvent(
            type=AgentEventType.STATUS,
            content="正在分析您的问题...",
        )

        # 构建 messages：system prompt + 历史 + 当前用户消息
        messages = [{"role": "system", "content": self._llm.system_prompt}]
        if history:
            messages.extend(_sanitize_history(history))
        messages.append({"role": "user", "content": user_message})

        for iteration in range(self._max_iterations):
            if cancel_event and cancel_event.is_set():
                yield AgentEvent(
                    type=AgentEventType.ERROR,
                    content="请求已被用户取消。",
                )
                break

            yield AgentEvent(
                type=AgentEventType.STATUS,
                content=f"正在思考... (第 {iteration + 1} 轮)",
            )

            response = await self._llm.chat(messages, tools=ALL_TOOLS)

            # 将 assistant 消息追加到对话历史（使用 raw_message 保留 reasoning_content 等字段）
            messages.append(response.raw_message)

            if response.has_tool_calls:
                # 向调用方通告工具调用
                for tc in response.tool_calls:
                    yield AgentEvent(
                        type=AgentEventType.TOOL_CALL,
                        content=json.dumps(
                            {
                                "tool": tc.name,
                                "filename": tc.arguments.get("fname", "unknown"),
                            },
                            ensure_ascii=False,
                        ),
                    )

                # 执行工具（并行）
                results = await self._execute_tool_calls(response.tool_calls)

                # 向调用方通告工具结果
                for result in results:
                    preview = result.content
                    if len(preview) > 300:
                        preview = preview[:300] + "..."
                    yield AgentEvent(
                        type=AgentEventType.TOOL_RESULT,
                        content=json.dumps(
                            {
                                "tool": result.tool_name,
                                "filename": result.filename,
                                "success": result.success,
                                "preview": preview,
                            },
                            ensure_ascii=False,
                        ),
                    )

                # 将工具结果追加到 messages
                for result, tc in zip(results, response.tool_calls):
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result.content,
                    })

            else:
                # 纯文本回复 → 最终答案
                if response.text:
                    yield AgentEvent(
                        type=AgentEventType.TEXT,
                        content=response.text,
                    )
                break

        else:
            # 达到最大迭代次数
            yield AgentEvent(
                type=AgentEventType.ERROR,
                content="Agent 达到最大推理轮次，请尝试重新提问。",
            )

        yield AgentEvent(type=AgentEventType.DONE, content="")

    async def _execute_tool_calls(
        self, tool_calls: list
    ) -> list[ToolResult]:
        """执行多个工具调用。readFile 是同步的，但预留并行扩展。"""
        results = []
        for tc in tool_calls:
            result = await self._executor.execute(tc.name, tc.arguments)
            results.append(result)
        return results

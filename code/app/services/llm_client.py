import json
import logging
from dataclasses import dataclass, field

from openai import AsyncOpenAI

from .document_store import DocumentStore

logger = logging.getLogger(__name__)

# DeepSeek 默认配置
DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-v4-flash"

SYSTEM_PROMPT_TEMPLATE = """你是一名经验丰富的 On-Call 值班工程师助手。你的职责是根据用户的故障描述，定位相关 SOP 文档并给出准确的处理建议。

## 可用文档

data/ 目录下有以下 SOP 文档：

{doc_index}

## 工具

你有一个 readFile 工具，用于读取 data/ 目录下的文档。使用规则：
- 根据用户问题判断最相关的 1-3 份文档，调用 readFile 读取
- 如果需要综合多个文档的信息，可以并行调用 readFile 读取多个文件
- 文件名格式为 {doc_id}.html，必须严格匹配

## 行为准则

- 收到问题后，必须先调用 readFile 读取相关文档，再根据文档内容回答
- **绝对禁止**在未读取文档的情况下凭空编造处理步骤
- 如果文档中没有找到相关信息，如实告知用户并建议查看哪个文档
- 回答要具体、可操作，直接引用文档中的步骤和命令
- 如果文件不存在，根据文档索引选择最接近的其他文件重试"""


@dataclass
class LLMConfig:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    max_tokens: int = 4096
    temperature: float = 0.1


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    # DeepSeek V4 Flash thinking mode 要求 reasoning_content 在对话历史中往返传递
    raw_message: dict = field(default_factory=dict)

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


class LLMClient:
    """DeepSeek LLM 客户端，兼容 OpenAI API 协议，支持工具调用。"""

    def __init__(self, config: LLMConfig, store: DocumentStore):
        self._config = config
        self._store = store
        self._client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
        )

    @property
    def system_prompt(self) -> str:
        """构造包含文档索引的 system prompt。"""
        docs = self._store.get_document_index()
        if not docs:
            return SYSTEM_PROMPT_TEMPLATE.format(
                doc_index="（暂无文档）",
                doc_id="sop-XXX",
            )
        lines = []
        for doc in docs:
            lines.append(f"- {doc['id']}.html: {doc['title']}")
        doc_index = "\n".join(lines)
        return SYSTEM_PROMPT_TEMPLATE.format(
            doc_index=doc_index,
            doc_id=docs[0]["id"] if docs else "sop-XXX",
        )

    async def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> LLMResponse:
        """发送非流式聊天请求，返回 LLMResponse。"""
        # 确保第一条消息为 system prompt
        if not messages or messages[0].get("role") != "system":
            messages = [{"role": "system", "content": self.system_prompt}] + messages

        logger.debug(
            "LLM chat: %d messages, tools=%s",
            len(messages),
            "yes" if tools else "no",
        )

        response = await self._client.chat.completions.create(
            model=self._config.model,
            messages=messages,
            tools=tools,
            temperature=self._config.temperature,
            max_tokens=self._config.max_tokens,
        )

        choice = response.choices[0]
        message = choice.message

        # 构建原始消息 dict（包含 reasoning_content 等 DeepSeek 特有字段）
        raw_msg = {"role": message.role}
        if message.content:
            raw_msg["content"] = message.content
        if message.tool_calls:
            raw_msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in message.tool_calls
            ]
        # 保留 DeepSeek thinking mode 的 reasoning_content
        if hasattr(message, "reasoning_content") and message.reasoning_content:
            raw_msg["reasoning_content"] = message.reasoning_content

        result = LLMResponse(raw_message=raw_msg)

        if message.tool_calls:
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {}
                result.tool_calls.append(
                    ToolCall(id=tc.id, name=tc.function.name, arguments=args)
                )
            logger.debug("LLM returned %d tool calls", len(result.tool_calls))
        elif message.content:
            result.text = message.content
            logger.debug("LLM returned text: %d chars", len(message.content))

        return result

    async def validate_connection(self) -> bool:
        """验证 API 连接和认证是否正常。"""
        try:
            response = await self._client.chat.completions.create(
                model=self._config.model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=5,
                temperature=0,
            )
            return response.choices[0].message.content is not None
        except Exception as e:
            logger.warning("LLM connection validation failed: %s", e)
            return False

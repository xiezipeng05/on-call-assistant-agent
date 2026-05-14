import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".html", ".txt", ".md", ".json", ".yaml", ".yml"}
MAX_FILE_SIZE = 1 * 1024 * 1024  # 1MB

READFILE_TOOL_DEFINITION = {
    "type": "function",
    "function": {
        "name": "readFile",
        "description": (
            "读取已有文件或添加新文件到 data/ 目录。"
            "仅提供 fname 时读取文件内容；同时提供 fname 和 content 时添加新文件。"
            "注意：只能添加尚不存在的文件，不能覆盖或修改已有文件。"
            "读取示例：readFile('sop-001.html')；添加示例：readFile('sop-999.html', '<html>...</html>')"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "fname": {
                    "type": "string",
                    "description": "文件名，如 sop-001.html",
                },
                "content": {
                    "type": "string",
                    "description": "可选。如果提供，将把此内容写入文件（覆盖已有文件）。不提供则为读取操作。",
                },
            },
            "required": ["fname"],
        },
    },
}

ALL_TOOLS = [READFILE_TOOL_DEFINITION]


@dataclass
class ToolResult:
    success: bool
    content: str
    tool_name: str
    filename: str


class ToolExecutor:
    """工具执行器，实现 Agent 可用的所有工具。核心：readFile 的 7 层安全校验。"""

    def __init__(self, data_dir: Path):
        self._data_dir = data_dir.resolve()

    async def execute(self, tool_name: str, arguments: dict) -> ToolResult:
        """工具调用分发器。根据 tool_name 路由到对应处理方法。"""
        if tool_name == "readFile":
            fname = arguments.get("fname", "")
            content = arguments.get("content")
            if content is not None:
                return self._write_file(fname, content)
            return self._read_file(fname)
        return ToolResult(
            success=False,
            content=f"未知工具: {tool_name}",
            tool_name=tool_name,
            filename="",
        )

    def _write_file(self, filename: str, content: str) -> ToolResult:
        """安全写入文件 —— 与读取共享相同的前 4 层路径防护。"""
        # 1. 空值检查
        if not filename:
            return ToolResult(
                success=False,
                content="错误: 文件名不能为空",
                tool_name="readFile",
                filename="",
            )

        # 2. 路径分隔符拒绝
        if "/" in filename or "\\" in filename:
            return ToolResult(
                success=False,
                content=f"错误: 文件名不能包含路径分隔符: {filename}",
                tool_name="readFile",
                filename=filename,
            )

        # 3. 构造并解析绝对路径
        file_path = (self._data_dir / filename).resolve()

        # 4. 确认路径在 data_dir 下
        if not str(file_path).startswith(str(self._data_dir)):
            return ToolResult(
                success=False,
                content=f"错误: 路径穿越被拒绝: {filename}",
                tool_name="readFile",
                filename=filename,
            )

        # 5. 禁止覆盖已有文件（只能添加新文件，不能修改已有文件）
        if file_path.exists():
            return ToolResult(
                success=False,
                content=f"错误: 文件已存在，不允许覆盖已有文件: {filename}",
                tool_name="readFile",
                filename=filename,
            )

        # 6. 扩展名白名单
        if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
            return ToolResult(
                success=False,
                content=f"错误: 不允许的文件类型: {file_path.suffix}，仅支持 {', '.join(sorted(ALLOWED_EXTENSIONS))}",
                tool_name="readFile",
                filename=filename,
            )

        # 8. 大小限制
        if len(content.encode("utf-8")) > MAX_FILE_SIZE:
            return ToolResult(
                success=False,
                content=f"错误: 内容过大 ({len(content):,} bytes，最大 {MAX_FILE_SIZE:,} bytes)",
                tool_name="readFile",
                filename=filename,
            )

        # 9. 写入文件
        try:
            file_path.write_text(content, encoding="utf-8")
            logger.info("readFile(write): %s (%d chars)", filename, len(content))
            return ToolResult(
                success=True,
                content=f"文件 {filename} 已成功写入 ({len(content)} 字符)",
                tool_name="readFile",
                filename=filename,
            )
        except Exception as e:
            return ToolResult(
                success=False,
                content=f"错误: 写入文件失败: {e}",
                tool_name="readFile",
                filename=filename,
            )

    def _read_file(self, filename: str) -> ToolResult:
        """安全读取文件 —— 7 层防护。"""
        # 1. 空值检查
        if not filename:
            return ToolResult(
                success=False,
                content="错误: 文件名不能为空",
                tool_name="readFile",
                filename="",
            )

        # 2. 路径分隔符拒绝
        if "/" in filename or "\\" in filename:
            return ToolResult(
                success=False,
                content=f"错误: 文件名不能包含路径分隔符: {filename}",
                tool_name="readFile",
                filename=filename,
            )

        # 3. 构造并解析绝对路径（消除 .. 等穿越符号）
        file_path = (self._data_dir / filename).resolve()

        # 4. 确认解析后路径仍在 data_dir 下
        if not str(file_path).startswith(str(self._data_dir)):
            return ToolResult(
                success=False,
                content=f"错误: 路径穿越被拒绝: {filename}",
                tool_name="readFile",
                filename=filename,
            )

        # 5. 文件存在性检查
        if not file_path.is_file():
            return ToolResult(
                success=False,
                content=f"错误: 文件不存在: {filename}。请检查文件名拼写，可用的文件格式为 sop-XXX.html",
                tool_name="readFile",
                filename=filename,
            )

        # 6. 扩展名白名单
        if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
            return ToolResult(
                success=False,
                content=f"错误: 不允许的文件类型: {file_path.suffix}",
                tool_name="readFile",
                filename=filename,
            )

        # 7. 文件大小限制
        file_size = file_path.stat().st_size
        if file_size > MAX_FILE_SIZE:
            return ToolResult(
                success=False,
                content=f"错误: 文件过大 ({file_size:,} bytes，最大 {MAX_FILE_SIZE:,} bytes)",
                tool_name="readFile",
                filename=filename,
            )

        # 8. 读取并返回文件内容
        try:
            content = file_path.read_text(encoding="utf-8")
            logger.info("readFile: %s (%d chars)", filename, len(content))
            return ToolResult(
                success=True,
                content=content,
                tool_name="readFile",
                filename=filename,
            )
        except Exception as e:
            return ToolResult(
                success=False,
                content=f"错误: 读取文件失败: {e}",
                tool_name="readFile",
                filename=filename,
            )

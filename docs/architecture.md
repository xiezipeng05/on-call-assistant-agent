# On-Call 助手 Agent — 架构设计文档

## 一、设计目标

| 维度 | 目标 | 策略 |
|------|------|------|
| **成本低** | 零外部依赖运行费用 | 本地嵌入模型，免向量数据库，免中间件，可选本地 LLM |
| **速度快** | Phase 1/2 < 10ms，Phase 3 仅受 LLM API 延迟约束 | 全内存计算，预建索引，异步 I/O，SSE 流式输出 |
| **数据安全** | 防路径穿越、防注入、防滥用 | 沙箱化文件读取，输入校验，速率限制，HTML 净化 |

---

## 二、整体架构

```
┌──────────────────────────────────────────────────────────┐
│                      用户浏览器                           │
│     /v1 (关键词搜索)   /v2 (语义搜索)   /v3 (Agent 对话)  │
└──────────────────────────┬───────────────────────────────┘
                           │  HTTP + SSE
┌──────────────────────────▼───────────────────────────────┐
│                    FastAPI (uvicorn)                       │
│                                                           │
│  ┌─────────────────┐  ┌─────────────────┐                │
│  │   v1 Router     │  │   v2 Router     │                │
│  │   /v1/search     │  │   /v2/search    │                │
│  │   /v1/documents  │  │                 │                │
│  │   /v1 (页面)     │  │   /v2 (页面)    │                │
│  └────────┬────────┘  └────────┬────────┘                │
│           │                    │                          │
│  ┌────────▼────────────────────▼────────┐                │
│  │         SearchEngine (单例)          │                │
│  │  ┌──────────────┐ ┌───────────────┐  │                │
│  │  │  KeywordIndex │ │ SemanticIndex │  │                │
│  │  │  (TF-IDF)     │ │  (FAISS)      │  │                │
│  │  └──────────────┘ └───────────────┘  │                │
│  └──────────────────────────────────────┘                │
│                                                           │
│  ┌──────────────────────────────────────┐                │
│  │         v3 Router                    │                │
│  │   /v3/chat (SSE 流式)               │                │
│  │   /v3 (页面)                         │                │
│  └────────────────┬─────────────────────┘                │
│                   │                                       │
│  ┌────────────────▼─────────────────────┐                │
│  │           AgentLoop                   │                │
│  │  ┌──────────────────────────────┐    │                │
│  │  │  LLM Client                  │    │                │
│  │  │  (Anthropic/OpenAI/Ollama)   │    │                │
│  │  └──────────────────────────────┘    │                │
│  │  ┌──────────────────────────────┐    │                │
│  │  │  ToolExecutor (readFile)     │    │                │
│  │  └──────────────────────────────┘    │                │
│  └──────────────────────────────────────┘                │
│                                                           │
│  ┌──────────────────────────────────────┐                │
│  │         共享服务层                     │                │
│  │  HtmlParser │ Tokenizer │ Embedder   │                │
│  └──────────────────────────────────────┘                │
│                                                           │
│  ┌──────────────────────────────────────┐                │
│  │        DocumentStore (内存)           │                │
│  │  doc_id → {html, text, title,        │                │
│  │   tfidf_vector, embedding_vector}    │                │
│  └──────────────────────────────────────┘                │
└──────────────────────────────────────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
         ┌─────────┐ ┌─────────┐ ┌──────────┐
         │  data/  │ │  LLM    │ │ Embedding│
         │  *.html │ │  API    │ │  Model   │
         │ (磁盘)  │ │ (外部)  │ │ (本地)   │
         └─────────┘ └─────────┘ └──────────┘
```

### 核心设计原则

**全内存存储。** 100 份文档（每份约 2-8 KB 纯文本）的全量索引、嵌入向量、原始文本全部驻留内存，总计 < 20 MB。无数据库、无缓存中间件、无消息队列。

**预计算策略。** 所有计算密集型操作在文档摄入阶段完成（HTML 解析、分词、TF-IDF 向量化、Embedding 生成）。查询路径上仅做轻量计算（向量点积、相似度排序）。

**单进程架构。** 无需微服务拆分。uvicorn 多 worker 即可利用多核，worker 间通过 startup 事件各自加载完整的索引副本。

---

## 三、文档摄入流程

```
POST /v1/documents { "id": "sop-001", "html": "<html>...</html>" }
                          │
                          ▼
              ┌─────────────────────┐
              │  1. HTML 净化        │
              │  lxml 解析，移除      │
              │  <script> <style>    │
              │  提取 <title> + body │
              └────────┬────────────┘
                       ▼
              ┌─────────────────────┐
              │  2. 中文分词         │
              │  jieba 精准模式      │
              │  去停用词            │
              └────────┬────────────┘
                       ▼
              ┌─────────────────────┐
              │  3. TF-IDF 向量化    │
              │  scikit-learn        │
              │  TfidfVectorizer     │
              └────────┬────────────┘
                       ▼
              ┌─────────────────────┐
              │  4. 语义嵌入         │
              │  FastEmbed +         │
              │  BAAI/bge-small-zh   │
              │  384 维向量          │
              └────────┬────────────┘
                       ▼
              ┌─────────────────────┐
              │  5. 存入索引         │
              │  KeywordIndex 更新   │
              │  FAISS Index 更新    │
              │  DocumentStore 存入  │
              └─────────────────────┘
                          │
                          ▼
              201 { "id": "sop-001", "title": "..." }
```

### 启动时的批量加载

应用启动时自动扫描 `data/` 目录下的所有 `.html` 文件，逐一执行上述流程。无需手动逐条 POST。`POST /v1/documents` 接口用于运行时增量添加。

### HTML 解析规范

- **解析器**：`lxml`（比 `html.parser` 快约 8 倍）
- **移除元素**：`<script>`、`<style>`、`<noscript>` 的全部内容
- **提取来源**：`<title>` → 文档标题；`<body>` 内的可见文本 → 正文
- **空白处理**：合并多余空白，保留段落结构
- **编码**：统一 UTF-8

---

## 四、各阶段查询流程

### Phase 1 — 关键词搜索 (`/v1/search`)

```
GET /v1/search?q=OOM
        │
        ▼
┌──────────────────┐
│  jieba 分词       │  ["OOM"]
│  (精准模式)       │
└────────┬─────────┘
         ▼
┌──────────────────┐
│  构建查询向量     │  TF-IDF transform
│  (复用已有词典)  │
└────────┬─────────┘
         ▼
┌──────────────────┐
│  余弦相似度       │  query_vec · doc_matrix
│  (scipy 稀疏点积)│  → 100 个分数
└────────┬─────────┘
         ▼
┌──────────────────┐
│  Top-K 排序       │  取 score > 0 的前 N 条
│  生成 snippet     │  摘录匹配关键词附近的文本
└────────┬─────────┘
         ▼
  200 { results: [...] }
```

**速度分析**：100 个稀疏向量的点积约 0.2ms，排序约 0.01ms，总计 < 1ms。

**边界 case 处理**：

| 场景 | 处理方式 |
|------|---------|
| `?q=replication` | 该词仅出现在 `<script>` 中，已被移除，TF-IDF 无匹配 → 返回空 |
| `?q=&` | `&` 作为字面字符保留在文本中，jieba 将其作为单字 token，正常匹配 |
| `?q=` (空查询) | 返回空结果或全部文档（取决于产品策略） |

### Phase 2 — 语义搜索 (`/v2/search`)

```
GET /v2/search?q=服务器挂了
        │
        ▼
┌──────────────────┐
│  Embedding 推理   │  FastEmbed → 384-dim
│  (ONNX, CPU)     │  耗时 ~5ms
└────────┬─────────┘
         ▼
┌──────────────────┐
│  FAISS 搜索       │  IndexFlatIP.search()
│  (内积相似度)    │  100 个 384-dim 向量
│                  │  耗时 < 0.1ms
└────────┬─────────┘
         ▼
┌──────────────────┐
│  分数归一化       │  sigmoid / min-max
│  生成 snippet     │
└────────┬─────────┘
         ▼
  200 { results: [...] }
```

**速度分析**：嵌入推理约 5ms（主要耗时），FAISS 搜索 < 0.1ms，总计 ~5ms。

**语义匹配能力**：`BAAI/bge-small-zh-v1.5` 在 MTEB 中文榜单上排名前 3，能将「服务器挂了」映射到「服务大面积超时」「OOM 崩溃」等相关内容，无需精确关键词匹配。

### Phase 3 — Agent 对话 (`/v3/chat`)

```
POST /v3/chat { "message": "数据库主从延迟超过30秒怎么处理？" }
        │
        ▼
┌──────────────────────────────────────────────┐
│  构建 messages:                               │
│  [system_prompt, ...history, user_message]    │
│                                               │
│  system_prompt 包含:                          │
│  - 角色定义                                   │
│  - 文档索引表 (10-100 条)                     │
│  - readFile 工具定义                          │
│  - 行为准则                                   │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  LLM 调用 #1 (带 tool_use)                    │
│  → 判断需要读取 sop-002.html                  │
│  → 返回 tool_call: readFile("sop-002.html")  │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  ToolExecutor 执行                            │
│  → 路径校验：必须在 data/ 下                  │
│  → 防穿越：os.path.realpath 校验              │
│  → 读取文件                                   │
│  → 返回 HTML 原文（或纯文本）                 │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  LLM 调用 #2                                  │
│  → 根据文件内容综合回答                       │
│  → 给出处理步骤和建议                         │
└──────────────────────┬───────────────────────┘
                       ▼
              SSE 流式输出到前端
              (含 tool_call 中间步骤)
```

**Agent 循环伪代码**：

```python
async def agent_loop(user_message: str, history: list) -> AsyncGenerator:
    messages = build_messages(system_prompt, history, user_message)
    yield {"type": "status", "content": "分析中..."}

    for iteration in range(MAX_ITERATIONS):  # 最多 5 轮
        response = await llm.chat(messages, tools=[readfile_tool])
        messages.append(response.assistant_message)

        if response.has_tool_calls():
            for tool_call in response.tool_calls:
                yield {"type": "tool_call", "name": "readFile",
                       "args": tool_call.args}
                result = execute_readfile(tool_call.args["fname"])
                yield {"type": "tool_result", "content": result[:500]}
                messages.append(tool_result_message(result))
        else:
            yield {"type": "text", "content": response.text}
            break  # 对话结束
```

### SSE 事件类型

| event | 含义 | 前端展示 |
|-------|------|---------|
| `status` | 状态提示 | "正在分析问题..." |
| `tool_call` | Agent 调用工具 | ⚙️ 正在读取 `sop-002.html` |
| `tool_result` | 工具返回 | 文件内容摘要（截断前 500 字） |
| `text` | 最终回答 | 流式渲染 Markdown |
| `error` | 错误 | 红色错误提示 |
| `done` | 完成信号 | 结束 |

---

## 五、LLM 配置策略

### 多后端支持

通过环境变量 `LLM_PROVIDER` 切换后端，适配不同成本需求：

| Provider | 模型 | 单次查询成本 | 适用场景 |
|----------|------|:----------:|---------|
| **Anthropic** | Claude Haiku 4.5 | ~$0.002 | 生产推荐，工具调用能力强 |
| **OpenAI** | GPT-4o-mini | ~$0.001 | 备选，生态成熟 |
| **Ollama** | Qwen3-8B / DeepSeek | **免费** | 本地开发 / 离线 / 零成本 |

```bash
# .env 配置示例
LLM_PROVIDER=anthropic          # anthropic | openai | ollama
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen3:8b
```

### 成本优化措施

1. **文档索引在 system prompt 中，不在每次 user message 中重复**：利用 prompt caching（Anthropic）或等效机制，system prompt 仅首次计费
2. **限制对话历史长度**：仅保留最近 10 轮对话
3. **模型分级**：简单问题用 Haiku / GPT-4o-mini，复杂多文档综合分析可自动升级到更强模型
4. **readFile 返回纯文本而非完整 HTML**：减少 token 消耗

---

## 六、数据安全设计

### 6.1 路径穿越防护（关键）

`readFile` 是 Agent 唯一的工具，也是最大的攻击面：

```python
import os
from pathlib import Path

DATA_DIR = Path("data").resolve()  # 绝对路径

def safe_read_file(filename: str) -> str:
    # 1. 拒绝空文件名和包含路径分隔符的文件名
    if not filename or "/" in filename or "\\" in filename:
        raise ValueError("Invalid filename")

    # 2. 构造路径并解析真实路径（消除 ../ 等穿越）
    file_path = (DATA_DIR / filename).resolve()

    # 3. 校验必须在 DATA_DIR 下
    if not str(file_path).startswith(str(DATA_DIR)):
        raise PermissionError("Path traversal denied")

    # 4. 校验文件存在且为普通文件
    if not file_path.is_file():
        raise FileNotFoundError(f"File not found: {filename}")

    # 5. 校验扩展名白名单
    if file_path.suffix not in (".html", ".txt", ".md", ".json"):
        raise PermissionError("File type not allowed")

    return file_path.read_text(encoding="utf-8")
```

### 6.2 输入校验

| 接口 | 校验项 |
|------|--------|
| `POST /v1/documents` | HTML 大小 ≤ 1MB；id 格式 `[a-zA-Z0-9_-]+`；HTML 格式合法性 |
| `GET /v1/search?q=` | q 长度 ≤ 500 字符；拒绝非 UTF-8 序列 |
| `GET /v2/search?q=` | 同上 |
| `POST /v3/chat` | message 长度 ≤ 4000 字符；拒绝空消息 |

### 6.3 速率限制

| 端点 | 限制策略 | 目的 |
|------|---------|------|
| `/v1/search`, `/v2/search` | 100 req/min | 防止恶意遍历 |
| `/v1/documents` | 20 req/min | 防止索引投毒 |
| `/v3/chat` | 20 req/min + 并发限制 5 | 保护 LLM API 成本 |

### 6.4 内容安全

- **HTML 净化**：上传的文档自动剥离 `<script>`、`<style>`、`<iframe>`、`<object>` 等可执行标签
- **输出编码**：前端渲染搜索结果时对 HTML 实体编码，防 XSS
- **CSP 头**：`Content-Security-Policy: default-src 'self'; script-src 'none'`
- **无持久化日志**：不将用户查询写入磁盘，仅内存中处理

---

## 七、项目目录结构

```
on-call-assistant-agent/
├── app/
│   ├── __init__.py
│   ├── main.py                # FastAPI 应用入口，路由注册，startup 事件
│   ├── config.py              # 配置管理（环境变量读取）
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   └── schemas.py         # Pydantic 请求/响应模型
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   ├── parser.py          # HTML 解析器 (lxml)
│   │   ├── tokenizer.py       # 中文分词器 (jieba)
│   │   ├── keyword_index.py   # Phase 1: TF-IDF 关键词索引
│   │   ├── embedding.py       # FastEmbed 嵌入服务封装
│   │   ├── semantic_index.py  # Phase 2: FAISS 语义索引
│   │   ├── agent_loop.py      # Phase 3: Agent 循环逻辑
│   │   ├── llm_client.py      # LLM 多后端客户端
│   │   ├── tool_executor.py   # readFile 工具执行器（含安全校验）
│   │   └── document_store.py  # 内存文档存储
│   │
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── v1.py              # /v1/* 路由
│   │   ├── v2.py              # /v2/* 路由
│   │   └── v3.py              # /v3/* 路由
│   │
│   └── templates/
│       ├── v1.html            # 关键词搜索页面
│       ├── v2.html            # 语义搜索页面
│       └── v3.html            # Agent 对话页面
│
├── data/                      # SOP 文档目录（运行时读写）
├── tests/                     # 测试
├── docs/
│   └── architecture.md        # 本文档
├── requirements.txt
├── .env.example               # 环境变量模板
└── README.md
```

### 模块依赖关系

```
main.py
  ├── routers/v1.py ──────► services/keyword_index.py
  │                            ├── services/parser.py
  │                            ├── services/tokenizer.py
  │                            └── services/document_store.py
  │
  ├── routers/v2.py ──────► services/semantic_index.py
  │                            ├── services/embedding.py
  │                            └── services/document_store.py
  │
  └── routers/v3.py ──────► services/agent_loop.py
                               ├── services/llm_client.py
                               ├── services/tool_executor.py
                               └── services/document_store.py
```

---

## 八、性能基准预估

测试条件：100 份文档，单核 CPU，文档平均 5KB 纯文本。

| 操作 | 耗时 | 备注 |
|------|:----:|------|
| 启动时加载 100 份文档 | ~2s | 含 HTML 解析 + 分词 + TF-IDF + 嵌入生成 |
| 单文档摄入 (POST) | ~25ms | 同上四项，增量 |
| `/v1/search` | < 2ms | TF-IDF 点积 + 排序 |
| `/v2/search` | ~6ms | 嵌入推理 5ms + FAISS < 0.1ms |
| `/v3/chat` (2轮 LLM) | 2-6s | 取决于 LLM API 延迟 |
| `/v3/chat` (本地 Ollama) | 3-15s | 取决于本地 GPU/CPU |

---

## 九、技术栈总结

| 层 | 选型 | 理由 |
|----|------|------|
| **Web 框架** | FastAPI + uvicorn | 异步原生，SSE 友好，自动 OpenAPI 文档 |
| **HTML 解析** | lxml + BeautifulSoup4 | 最快 Python HTML 解析器，成熟稳定 |
| **中文分词** | jieba | 中文分词标准库，精准模式 + 自定义词典 |
| **TF-IDF** | scikit-learn | 稀疏矩阵高效，100 文档绰绰有余 |
| **嵌入模型** | BAAI/bge-small-zh-v1.5 | 中文语义搜索 SOTA，384 维，轻量 |
| **嵌入推理** | FastEmbed (ONNX) | 免 PyTorch 依赖，量化推理 ~5ms |
| **向量检索** | FAISS (IndexFlatIP) | Meta 出品，C++ 级性能，100 条无需近似 |
| **LLM 客户端** | 官方 SDK (anthropic / openai) | 工具调用原生支持，SSE 原生支持 |
| **模板引擎** | Jinja2 | FastAPI 内置，服务端渲染前端页面 |
| **前端** | 原生 HTML + 少量 htmx | 无框架，极简，满足 MVP 需求 |
| **可选本地 LLM** | Ollama + Qwen3-8B | 零成本离线运行 Phase 3 |

---

## 十、未选方案说明

| 放弃方案 | 原因 |
|----------|------|
| Elasticsearch / MeiliSearch | 100 份文档不需要外部检索引擎，引入反而增加部署复杂度和网络延迟 |
| Chroma / Qdrant / Milvus | FAISS 内存索引对百级文档已是最优解，向量数据库增加依赖但无收益 |
| LangChain / LlamaIndex | Agent 逻辑极简（仅 1 个工具），框架带来的抽象开销远超便利性 |
| PostgreSQL + pgvector | 全内存方案比数据库查询快 10-100 倍，且无需运维 |
| React / Vue 前端 | 3 个极简页面不需要 SPA 框架，服务端渲染减少请求数 |
| Redis 缓存 | 全内存方案已是缓存本身 |
| Docker（生产部署） | 100MB 的 Python 镜像即可，不需要容器编排 |

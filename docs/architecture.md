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
│  Embedding 推理   │  FastEmbed → 512-dim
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

**语义匹配能力**：`BAAI/bge-small-zh-v1.5`（512 维）在 MTEB 中文榜单上排名靠前，能将口语化查询映射到相关技术文档。已知局限：口语化表达（如「服务器挂了」）与 SRE 基础设施术语（K8s/Etcd）之间存在天然语义距离，sop-004 排名偏低属于正常现象，大模型（Jina/E5-large）也未能改善。

### Phase 3 — Agent 对话 (`/v3/chat`, `/v3/chat/cancel`)

```
POST /v3/chat { "message": "数据库主从延迟超过30秒怎么处理？",
                 "session_id": "...", "history": [...] }
        │
        ▼
┌──────────────────────────────────────────────┐
│  构建 messages:                               │
│  [system_prompt, ...sanitized_history,        │
│   user_message]                               │
│                                               │
│  system_prompt 包含:                          │
│  - 角色定义                                   │
│  - 文档索引表 (从 DocumentStore 动态生成)     │
│  - readFile 工具定义                          │
│  - 行为准则                                   │
│                                               │
│  history 经 _sanitize_history() 过滤          │
│  仅保留 API 允许字段，防止反序列化报错       │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  每轮迭代检查 cancel_event.is_set()          │
│  若已取消 → yield ERROR "请求已被用户取消"    │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  LLM 调用 #1 (非流式, 带 tools)              │
│  → 判断需要读取 sop-002.html                  │
│  → 返回 tool_call: readFile("sop-002.html")  │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  ToolExecutor 执行                            │
│  → 7 层路径安全校验                          │
│  → 读取文件，返回内容                         │
└──────────────────────┬───────────────────────┘
                       ▼
┌──────────────────────────────────────────────┐
│  LLM 调用 #2                                  │
│  → 根据文件内容综合回答                       │
│  → 给出处理步骤和建议                         │
└──────────────────────┬───────────────────────┘
                       ▼
              SSE 流式输出到前端
              (含 tool_call/tool_result 中间步骤)

POST /v3/chat/cancel { "request_id": "..." }
  → 设置对应 cancel_event，Agent 在下轮迭代开始检测到并终止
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

### DeepSeek V4 Flash

使用 DeepSeek V4 Flash 模型，支持 thinking mode 和 tool calling。通过 OpenAI 兼容 SDK 调用。

| 模型 | 特点 | 适用场景 |
|------|------|---------|
| **deepseek-v4-flash** | 快速推理，工具调用，thinking mode | 生产推荐 |

```bash
# .env 配置示例
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-v4-flash
```

### 成本优化措施

1. **文档索引在 system prompt 中**：仅首次构建时包含完整索引列表
2. **限制对话历史**：最多 5 轮 Agent 推理迭代
3. **Thinking mode 兼容**：`reasoning_content` 字段在对话历史中往返传递
4. **取消机制**：`/v3/chat/cancel` 端点可中断进行中的请求，避免浪费 token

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
│   ├── main.py                # FastAPI 应用入口，服务初始化，文档加载
│   ├── config.py              # 配置管理（环境变量读取，HF 镜像设置）
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   └── schemas.py         # Pydantic 请求/响应模型
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   ├── parser.py          # HTML 解析器 (lxml + BeautifulSoup4)
│   │   ├── tokenizer.py       # 中文分词器 (jieba, ~150 停用词)
│   │   ├── document_store.py  # 内存文档存储 (add/get/get_all/count)
│   │   ├── keyword_index.py   # Phase 1: TF-IDF 关键词索引 (scikit-learn)
│   │   ├── embedding.py       # FastEmbed 服务 (BAAI/bge-small-zh)
│   │   ├── semantic_index.py  # Phase 2: FAISS 语义索引 (IndexFlatIP)
│   │   ├── llm_client.py      # DeepSeek 客户端 (OpenAI SDK, thinking mode)
│   │   ├── tool_executor.py   # readFile 工具 (7 层安全校验)
│   │   └── agent_loop.py      # Agent 主循环 (含取消机制, 最大 5 轮)
│   │
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── home.py            # GET / 首页
│   │   ├── sop.py             # GET /sop/ 文档库, GET /sop/{id} 全文
│   │   ├── v1.py              # POST /v1/documents, GET /v1/search, GET /v1/
│   │   ├── v2.py              # GET /v2/search, GET /v2/
│   │   └── v3.py              # POST /v3/chat, POST /v3/chat/cancel, GET /v3/
│   │
│   └── templates/
│       ├── _nav.html          # 共享导航栏组件 ({% include %})
│       ├── home.html          # 首页 (模块卡片 + 文档统计)
│       ├── sop_list.html      # 文档库列表 (分页 5/页, 固定翻页栏)
│       ├── v1.html            # 关键词搜索 + 文档上传
│       ├── v2.html            # 语义搜索 + 相关性分数条
│       └── v3.html            # Agent 对话 (侧边栏, 历史, 取消按钮)
│
├── data/                      # SOP 文档目录（运行时读写）
├── tests/                     # 测试 (31 个用例)
├── docs/
│   ├── architecture.md        # 本文档
│   ├── plan.md                # 开发计划
│   └── 项目概述.md            # 原始需求文档
├── requirements.txt
├── pytest.ini
├── .env.example               # 环境变量模板
└── README.md
```

### 模块依赖关系

```
main.py
  ├── routers/home.py ─────► services/document_store.py
  ├── routers/sop.py ──────► services/document_store.py
  │
  ├── routers/v1.py ───────► services/keyword_index.py
  │                         ├── services/parser.py
  │                         ├── services/tokenizer.py
  │                         ├── services/semantic_index.py
  │                         └── services/document_store.py
  │
  ├── routers/v2.py ───────► services/semantic_index.py
  │                         ├── services/embedding.py
  │                         └── services/document_store.py
  │
  └── routers/v3.py ───────► services/agent_loop.py
                            ├── services/llm_client.py
                            ├── services/tool_executor.py
                            └── services/document_store.py
```

### v3 前端架构

```
v3.html
├── 侧边栏 (.sidebar, 260px)
│   ├── 新对话按钮 → newChat()
│   └── 历史会话列表 → localStorage (oncall_sessions)
│       └── 点击加载 → loadChat(id)
├── 主区域 (.main)
│   ├── 标题栏 (.main-header)
│   ├── 聊天区 (.chat-area, flex: 1, overflow-y)
│   │   ├── 用户消息 (.msg.user)
│   │   └── 回合组 (.turn-group)
│   │       ├── 状态指示 (.status-msg)
│   │       ├── 工具卡片 (.tool-card) × N
│   │       └── 助手回复 (.msg.assistant, Markdown 渲染)
│   ├── 示例问题快选 (.examples)
│   └── 输入区 (.input-area, flex-shrink: 0)
│       ├── textarea (自动增高, max 160px)
│       └── 发送/停止按钮 (流式时变红色停止)
└── SSE 流: fetch → ReadableStream → event 分发
    ├── text → 逐字追加, 实时 Markdown 渲染
    ├── tool_call → 添加工具卡片
    ├── tool_result → 更新卡片内容
    ├── status → 更新状态文案
    ├── error → 红色错误 / "已停止生成"
    └── done → 保存到 localStorage, 更新侧边栏
```

---

## 八、性能基准预估

测试条件：100 份文档，单核 CPU，文档平均 5KB 纯文本。

| 操作 | 耗时 | 备注 |
|------|:----:|------|
| 启动时加载 100 份文档 | ~2s | 含 HTML 解析 + 分词 + TF-IDF + 嵌入生成 |
| 单文档摄入 (POST) | ~25ms | 同上四项，增量 |
| `/v1/search` | < 2ms | TF-IDF 点积 + 排序 |
| `/v2/search` | ~6ms | 嵌入推理 5ms (512-dim) + FAISS < 0.1ms |
| `/v3/chat` (2轮 LLM) | 2-6s | 取决于 DeepSeek API 延迟 |
| `/v3/chat/cancel` | < 5ms | 设置 asyncio.Event |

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
| **LLM 客户端** | OpenAI SDK (DeepSeek 兼容) | 工具调用，thinking mode，SSE 流式 |
| **模板引擎** | Jinja2 | FastAPI 内置，{% include %} 共享组件 |
| **前端** | 原生 HTML + JS + marked.js | 零框架，SSE 流式渲染，localStorage 持久化 |
| **Markdown 渲染** | marked.js (CDN) | 轻量，GFM 支持，v3 对话渲染 |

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

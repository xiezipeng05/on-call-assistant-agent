# On-Call 助手 Agent — 开发计划

## 概览

| 阶段 | 目标 | 预计文件数 |
|------|------|:--------:|
| Phase 1 | 关键词搜索引擎 (`/v1`) | 10 |
| Phase 2 | 语义搜索 (`/v2`) | 5 (新增) + 3 (修改) |
| Phase 3 | On-Call Agent 对话 (`/v3`) | 6 (新增) + 3 (修改) |
| Phase 4 | 本地部署、测试、文档 | 5 (新增) + 1 (修改) |

---

## Phase 1：关键词搜索引擎

### 目标

实现 `POST /v1/documents`（文档上传）、`GET /v1/search?q=`（关键词检索）、`GET /v1`（搜索页面）。基于 jieba 分词 + TF-IDF 实现中文关键词搜索，排除 `<script>` / `<style>` 标签内容。

### 文件清单

---

#### 1. `requirements.txt`

**功能**：列出所有 Python 依赖包。

```
fastapi
uvicorn[standard]
lxml
beautifulsoup4
jieba
scikit-learn
scipy
jinja2
```

---

#### 2. `app/__init__.py`

**功能**：空文件，标记 `app` 为 Python 包。

---

#### 3. `app/config.py`

**功能**：应用全局配置。

| 成员 | 类型 | 说明 |
|------|------|------|
| `Settings` | class (pydantic BaseSettings) | 配置类，自动从环境变量 / `.env` 读取 |
| `Settings.data_dir` | Path | `data/` 目录的绝对路径，默认 `./data` |
| `Settings.debug` | bool | 调试模式开关，默认 `False` |
| `settings` | Settings (模块级单例) | 全局配置实例 |

---

#### 4. `app/models/__init__.py`

**功能**：空文件，标记 `app.models` 为 Python 包。

---

#### 5. `app/models/schemas.py`

**功能**：Pydantic 数据模型，定义所有请求/响应的结构。

| 类名 | 类型 | 字段 | 说明 |
|------|------|------|------|
| `DocumentUploadRequest` | BaseModel | `id: str`, `html: str` | 文档上传请求体，id 为文件名（如 `sop-001`），html 为完整 HTML 字符串 |
| `DocumentUploadResponse` | BaseModel | `id: str`, `title: str` | 上传成功响应，返回文档 ID 和从 `<title>` 提取的标题 |
| `SearchResult` | BaseModel | `id: str`, `title: str`, `snippet: str`, `score: float` | 单条搜索结果，snippet 为匹配关键词附近的文本摘要 |
| `SearchResponse` | BaseModel | `query: str`, `results: list[SearchResult]` | 搜索响应，包含原始查询词和结果列表 |

---

#### 6. `app/services/__init__.py`

**功能**：空文件。

---

#### 7. `app/services/parser.py`

**功能**：HTML 解析器，提取文档标题和纯文本正文。**核心要求：严格排除 `<script>` 和 `<style>` 标签内的全部内容。**

| 成员 | 类型 | 说明 |
|------|------|------|
| `ParsedDocument` | dataclass | `title: str` — 文档标题；`text: str` — 正文纯文本（合并多余空白，保留段落边界） |
| `HtmlParser` | class | HTML 解析器 |
| `HtmlParser.__init__(self)` | 方法 | 配置 lxml 作为 BeautifulSoup 的底层解析器 |
| `HtmlParser.parse(self, html: str) -> ParsedDocument` | 方法 | 主入口：接收完整 HTML 字符串，返回 ParsedDocument。内部调用 `_extract_title` 和 `_extract_text` |
| `HtmlParser._extract_title(self, soup: BeautifulSoup) -> str` | 方法 | 从 `<title>` 标签提取标题文本，不存在则回退到 `<h1>`，再回退到 `"Untitled"` |
| `HtmlParser._extract_text(self, soup: BeautifulSoup) -> str` | 方法 | 从 `<body>` 提取可见文本。**先调用 `.decompose()` 移除所有 `<script>`、`<style>`、`<noscript>` 节点**，再调用 `get_text()`，最后合并连续空白符 |

**实现要点**：
- 使用 `soup.find_all(["script", "style", "noscript"])` 定位待移除节点
- 对每个节点调用 `.decompose()` 彻底从 DOM 树删除
- 文本提取后对中文内容不做额外处理（中文无需空格分隔），仅压缩连续空白

---

#### 8. `app/services/tokenizer.py`

**功能**：中文分词器，封装 jieba 分词，提供统一的 tokenize 接口。

| 成员 | 类型 | 说明 |
|------|------|------|
| `Tokenizer` | class | 中文分词器（进程级单例） |
| `Tokenizer.__init__(self)` | 方法 | 初始化 jieba 分词器。加载内置词典，设置 `jieba.initialize()` 提前完成词典加载避免首次调用卡顿。配置 `jieba.setLogLevel(20)` 抑制日志 |
| `Tokenizer.tokenize(self, text: str) -> list[str]` | 方法 | 对文本执行精准模式分词，过滤停用词后返回词语列表。使用 `jieba.lcut(text, cut_all=False)` |
| `Tokenizer._load_stopwords(self) -> set[str]` | 方法 | 加载中文停用词集合（的、了、在、是、我、你、他、也、就、都、和、把、被、让、向、从、对、与等常见虚词和标点）。内置静态集合，无需外部文件 |

**实现要点**：
- jieba 精准模式（`cut_all=False`）能正确切分「服务器挂了」→ `["服务器", "挂了"]`
- 停用词集合控制在 100-200 个高频虚词，不要过度过滤避免丢失关键信息
- 数字和英文保留原样（如 `P99`、`500ms`），jieba 自动处理

---

#### 9. `app/services/document_store.py`

**功能**：内存文档仓库，存储所有已摄入的文档（原始 HTML + 解析后文本），为各阶段提供统一的文档数据访问。

| 成员 | 类型 | 说明 |
|------|------|------|
| `StoredDocument` | dataclass | `id: str` — 文档标识；`html: str` — 原始 HTML；`title: str` — 文档标题；`text: str` — 纯文本正文。后续阶段可扩展 `tfidf_vector` 和 `embedding_vector` 字段 |
| `DocumentStore` | class（单例） | 线程安全的内存文档仓库 |
| `DocumentStore.__init__(self)` | 方法 | 初始化内部 `_docs: dict[str, StoredDocument]` 空字典 |
| `DocumentStore.add(self, doc_id: str, html: str, title: str, text: str) -> None` | 方法 | 存入一份文档。如 doc_id 已存在则覆盖（幂等） |
| `DocumentStore.get(self, doc_id: str) -> StoredDocument \| None` | 方法 | 按 ID 获取文档，不存在返回 None |
| `DocumentStore.get_all(self) -> list[StoredDocument]` | 方法 | 返回所有文档的列表，用于批量重建索引 |
| `DocumentStore.get_ids(self) -> list[str]` | 方法 | 返回所有文档 ID 列表 |
| `DocumentStore.count(self) -> int` | 方法 | 返回已存储文档数量 |
| `DocumentStore.get_document_index(self) -> list[dict]` | 方法 | 返回文档索引摘要，格式 `[{"id": "sop-001", "title": "后端服务 On-Call SOP", "department": "后端服务"}, ...]`，供 Phase 3 Agent 使用 |

**实现要点**：
- 所有方法均为同步（内存操作不涉及 I/O）
- `add` 方法覆盖已有文档时打印 info 日志

---

#### 10. `app/services/keyword_index.py`

**功能**：TF-IDF 关键词检索引擎。维护 scikit-learn `TfidfVectorizer` 实例和文档-词项矩阵，提供关键词搜索能力。

| 成员 | 类型 | 说明 |
|------|------|------|
| `KeywordIndex` | class（单例） | TF-IDF 关键词检索引擎 |
| `KeywordIndex.__init__(self, store: DocumentStore, tokenizer: Tokenizer)` | 方法 | 持有 DocumentStore 和 Tokenizer 引用。初始化 `TfidfVectorizer` 参数：`tokenizer=tokenizer.tokenize`（使用自定义 jieba 分词器）、`lowercase=False`（保留大小写，对英文关键词如 OOM 有意义）、`norm="l2"`（L2 归一化使余弦相似度可用内积替代） |
| `KeywordIndex.index_document(self, doc_id: str, text: str) -> None` | 方法 | 记录待索引的文档文本。内部将 `(doc_id, text)` 追加到 `_corpus: list[tuple[str, str]]` 列表，然后调用 `_rebuild_matrix()` 全量重建 TF-IDF 矩阵 |
| `KeywordIndex.search(self, query: str, top_k: int = 10) -> list[SearchResult]` | 方法 | 执行关键词搜索。流程：(1) 对 query 执行 jieba 分词；(2) 将分词结果用空格拼接为 TfidfVectorizer 可接受的字符串；(3) 调用 `vectorizer.transform([query_str])` 得到查询向量；(4) 用 scipy 稀疏矩阵点积计算查询向量与所有文档向量的余弦相似度；(5) 按分数降序排列，取 top_k；(6) 对每条结果调用 `_generate_snippet` 生成文本摘要；(7) 返回 SearchResult 列表 |
| `KeywordIndex._rebuild_matrix(self) -> None` | 方法 | 全量重建 TF-IDF 矩阵：(1) 收集所有已分词文本 `[text for _, text in self._corpus]`；(2) 调用 `vectorizer.fit_transform(texts)` 得到 `(n_docs, n_features)` 稀疏矩阵；(3) 保存矩阵到 `self._matrix` |
| `KeywordIndex._generate_snippet(self, doc_text: str, query_tokens: list[str], window: int = 30) -> str` | 方法 | 在文档原文中查找匹配 query_tokens 中任意词的窗口位置。以第一个命中 token 的位置为中心，向前后各取 `window` 个字符，加上 `...` 省略号前缀/后缀。若无匹配则返回前 `window * 2` 个字符 |
| `KeywordIndex.load_from_disk(self, data_dir: Path, parser: HtmlParser) -> int` | 方法 | 遍历 `data_dir` 下所有 `*.html` 文件，对每个文件：(1) 读取 HTML；(2) 调用 `parser.parse(html)` 解析；(3) 调用 `store.add(...)` 存储；(4) 调用 `index_document(doc_id, text)` 记录文本。全部加载完成后调用 `_rebuild_matrix()` 一次性构建 TF-IDF 矩阵。返回加载文档数量 |

**实现要点**：
- 100 份文档的 `fit_transform` 耗时约 5ms，每次新增文档后全量重建完全可接受
- 查询向量与文档矩阵的余弦相似度通过稀疏矩阵点积（`doc_matrix @ query_vec.T`）批量计算，100 份文档 < 1ms
- TfidfVectorizer 使用自定义 `tokenizer=` 参数直接绑定 jieba，避免额外的字符串序列化开销

---

#### 11. `app/routers/__init__.py`

**功能**：空文件。

---

#### 12. `app/routers/v1.py`

**功能**：Phase 1 路由，挂载在 `/v1` 前缀下。

| 函数 | 方法/路径 | 说明 |
|------|-----------|------|
| `router = APIRouter(prefix="/v1", tags=["Phase 1"])` | 模块级变量 | 创建路由器实例 |
| `upload_document(req: DocumentUploadRequest, store: DocumentStore = Depends(...), keyword_index: KeywordIndex = Depends(...), parser: HtmlParser = Depends(...)) -> DocumentUploadResponse` | `POST /documents` | 接收文档上传请求。(1) 调用 `parser.parse(req.html)` 解析 HTML；(2) 调用 `store.add(req.id, req.html, parsed.title, parsed.text)` 存储；(3) 调用 `keyword_index.index_document(req.id, parsed.text)` 更新 TF-IDF 索引；(4) 返回 201 + `DocumentUploadResponse`。**req.id 需校验格式 `[a-zA-Z0-9_-]+`** |
| `search(q: str = Query(...), keyword_index: KeywordIndex = Depends(...)) -> SearchResponse` | `GET /search` | 执行关键词搜索。`q` 参数最大长度 500。调用 `keyword_index.search(q)` 并返回。空查询返回空列表 |
| `search_page() -> HTMLResponse` | `GET /` | 渲染并返回 `templates/v1.html` 搜索页面 |

---

#### 13. `app/templates/v1.html`

**功能**：关键词搜索引擎前端页面。

页面构成：
- **标题**：`Phase 1：关键词搜索引擎`
- **搜索栏**：输入框 + 搜索按钮，支持回车提交
- **搜索统计**：显示 "共找到 N 条结果，用时 Xms"
- **结果列表**：每条结果显示标题（加粗）、snippet（带关键词高亮）、score（百分比格式）
- **空状态**：未搜索时显示提示文字，搜索无结果时显示 "未找到匹配的文档"
- **文档上传区域**（可选折叠面板）：文档 ID 输入框 + HTML 文本域 + 上传按钮，显示上传结果

JavaScript 逻辑：
- 表单提交时通过 `fetch` 调用 `/v1/search?q=...`，渲染结果
- 上传功能通过 `fetch` POST `/v1/documents`，展示返回的 title
- 关键词高亮：在 snippet 中用 `<mark>` 标签包裹匹配的关键词

---

#### 14. `app/main.py`

**功能**：FastAPI 应用入口，负责创建应用实例、注册路由、管理服务生命周期。

| 成员 | 类型 | 说明 |
|------|------|------|
| `create_app() -> FastAPI` | 函数 | 应用工厂函数，执行顺序：(1) 创建 `FastAPI` 实例，设置 `title="On-Call Assistant"`；(2) 调用 `_register_routers(app)` 注册路由；(3) 调用 `_register_startup(app)` 注册启动事件；(4) 返回 app 实例 |
| `_register_routers(app: FastAPI) -> None` | 函数 | 将 `v1.router` 注册到 app（Phase 1 阶段仅注册 v1） |
| `_setup_services(app: FastAPI) -> None` | 函数 | 创建所有服务单例并挂载到 `app.state`：(1) `app.state.tokenizer = Tokenizer()`；(2) `app.state.parser = HtmlParser()`；(3) `app.state.store = DocumentStore()`；(4) `app.state.keyword_index = KeywordIndex(app.state.store, app.state.tokenizer)`。Phase 2/3 的服务将在后续阶段添加到此函数。**必须最先调用**，确保 Tokenizer 在其他服务前初始化 |
| `_load_documents(app: FastAPI) -> None` | 函数 | 从 `settings.data_dir` 加载所有 `*.html` 文件，调用 `app.state.keyword_index.load_from_disk(settings.data_dir, app.state.parser)`，将加载数量输出到日志（如 `Loaded 10 documents from data/`） |
| `_register_startup(app: FastAPI) -> None` | 函数 | 注册 `@app.on_event("startup")` 事件：调用 `_setup_services(app)` → 调用 `_load_documents(app)` |
| `get_store(app: FastAPI = Request) -> DocumentStore` | 函数 | FastAPI 依赖注入函数，从 `request.app.state.store` 获取 DocumentStore |
| `get_keyword_index(app: FastAPI = Request) -> KeywordIndex` | 函数 | FastAPI 依赖注入函数 |
| `get_parser(app: FastAPI = Request) -> HtmlParser` | 函数 | FastAPI 依赖注入函数 |
| `app = create_app()` | 模块级变量 | 应用实例，供 uvicorn 直接引用（`uvicorn app.main:app`） |

---

### Phase 1 验证清单

参考 README.md 中的验证用例：

| # | 测试场景 | 期望结果 |
|---|---------|---------|
| 1 | `POST /v1/documents` 上传有效 HTML | 201 + 返回 title |
| 2 | `GET /v1/search?q=OOM` | sop-001 排在第一位 |
| 3 | `GET /v1/search?q=故障` | 返回多个文档 |
| 4 | `GET /v1/search?q=replication` | 返回空结果（词仅在 script 中） |
| 5 | `GET /v1/search?q=CDN` | 返回 sop-003 和 sop-010 |
| 6 | `GET /v1/search?q=&` | 返回包含 `&` 字符的文档 |
| 7 | `GET /v1` | 显示搜索页面 |

---

## Phase 2：语义搜索

### 目标

在 Phase 1 基础上新增 `/v2/search?q=` 和 `/v2` 页面。使用 BAAI/bge-small-zh-v1.5 嵌入模型 + FAISS 实现语义搜索，查询词无需在文档中精确出现。

### 新增文件

---

#### 15. `app/services/embedding.py`

**功能**：嵌入服务，封装 FastEmbed 库加载 BAAI/bge-small-zh-v1.5 模型，提供文本向量化接口。

| 成员 | 类型 | 说明 |
|------|------|------|
| `EmbeddingService` | class（单例） | 嵌入服务，进程级单例（模型约 100MB，仅加载一次） |
| `EmbeddingService.__init__(self, model_name: str = "BAAI/bge-small-zh-v1.5")` | 方法 | 加载 FastEmbed 模型。调用 `TextEmbedding(model_name=model_name)` 初始化 ONNX 推理引擎。首次初始化会自动下载模型文件到本地缓存（~100MB），后续启动直接加载本地缓存 |
| `EmbeddingService.encode(self, text: str) -> np.ndarray` | 方法 | 对单段文本生成嵌入向量。内部调用 `self._model.embed([text])[0]`，返回 `(384,)` 的 float32 numpy 数组 |
| `EmbeddingService.encode_batch(self, texts: list[str]) -> np.ndarray` | 方法 | 批量编码，返回 `(len(texts), 384)` 的 float32 numpy 数组。批量推理比单条循环快 3-5 倍（ONNX 内部流水线优化） |
| `EmbeddingService.dim(self) -> int` | 属性 | 返回嵌入向量维度，固定为 384 |

**实现要点**：
- FastEmbed 的 `TextEmbedding` 内部使用 ONNX Runtime，推理时不依赖 PyTorch
- `encode_batch` 用于启动时批量加载 100 份文档，比逐条调用快 3-5 倍
- 模型文件首次下载到 `~/.cache/fastembed/` 目录

---

#### 16. `app/services/semantic_index.py`

**功能**：FAISS 语义检索引擎。维护 FAISS 索引（IndexFlatIP — 内积 = 余弦相似度），提供语义搜索能力。

| 成员 | 类型 | 说明 |
|------|------|------|
| `SemanticIndex` | class（单例） | FAISS 语义检索引擎 |
| `SemanticIndex.__init__(self, store: DocumentStore, embedder: EmbeddingService)` | 方法 | 持有 store 和 embedder 引用。初始化 `FAISS.IndexFlatIP(dim)`（内积索引，维度 384）和 `_id_list: list[str]`（记录 FAISS 索引位置 → doc_id 的映射） |
| `SemanticIndex.index_document(self, doc_id: str, text: str) -> None` | 方法 | 新增/更新单篇文档的嵌入向量：(1) 调用 `embedder.encode(text)` 得到向量；(2) 调用 `_index.add(np.array([vec]))` 追加到 FAISS；(3) 将 doc_id 追加到 `_id_list` |
| `SemanticIndex.search(self, query: str, top_k: int = 10) -> list[SearchResult]` | 方法 | 执行语义搜索：(1) 调用 `embedder.encode(query)` 得到查询向量；(2) 调用 `_index.search(np.array([query_vec]), top_k)` 返回 `(distances, indices)`；(3) 遍历 indices，根据 `_id_list` 映射到 doc_id，从 store 获取 title/text；(4) 生成 snippet（取文本前 200 字符）；(5) 分数归一化：`score = 1.0 / (1.0 + exp(-distance))` 将内积值映射到 (0, 1)；(6) 返回 SearchResult 列表 |
| `SemanticIndex.build_from_store(self) -> None` | 方法 | 从 DocumentStore 全量构建 FAISS 索引：(1) 获取所有文档；(2) 收集所有文本到列表；(3) 调用 `embedder.encode_batch(texts)` 批量编码；(4) 创建新 FAISS 索引并添加所有向量；(5) 重建 `_id_list`。相比逐条 index_document，此方法利用批量编码显著更快 |
| `SemanticIndex.count(self) -> int` | 属性 | 返回索引中向量数量 |

**实现要点**：
- `IndexFlatIP` 在 L2 归一化向量上使用内积等价于余弦相似度。bge-small-zh 的默认输出已做归一化，内积结果即为余弦相似度
- 100 个 384 维向量的 IndexFlatIP 搜索耗时 < 0.1ms
- `build_from_store` 在启动时调用，替代逐条 index_document

---

#### 17. `app/routers/v2.py`

**功能**：Phase 2 路由，挂载在 `/v2` 前缀下。

| 函数 | 方法/路径 | 说明 |
|------|-----------|------|
| `router = APIRouter(prefix="/v2", tags=["Phase 2"])` | 模块级变量 | 创建路由器实例 |
| `search(q: str = Query(...), semantic_index: SemanticIndex = Depends(...)) -> SearchResponse` | `GET /search` | 执行语义搜索。`q` 参数最大长度 500。调用 `semantic_index.search(q)` 并返回 |
| `search_page() -> HTMLResponse` | `GET /` | 渲染并返回 `templates/v2.html` 语义搜索页面 |

---

#### 18. `app/templates/v2.html`

**功能**：语义搜索引擎前端页面。

页面构成：
- **标题**：`Phase 2：语义搜索`
- **搜索栏**：输入框 + 搜索按钮，placeholder 提示示例查询（如「服务器挂了」「黑客攻击」）
- **搜索统计**：显示 "共找到 N 条结果，用时 Xms"
- **结果列表**：每条结果显示标题、snippet（文本前 200 字符）、相关性分数（百分比 + 进度条可视化）
- **Phase 差异提示**：简要说明语义搜索与关键词搜索的区别（"无论你用什么词描述，我们都能理解你的意思"）

---

### Phase 2 修改文件

---

#### 19. `app/main.py`（修改）

**修改内容**：
- `_register_routers(app)`：新增 `app.include_router(v2.router)`
- `_setup_services(app)`：新增以下服务初始化：
  - `app.state.embedder = EmbeddingService(model_name="BAAI/bge-small-zh-v1.5")`
  - `app.state.semantic_index = SemanticIndex(app.state.store, app.state.embedder)`
- `_load_documents(app)`：在关键词索引加载完成后，追加 `app.state.semantic_index.build_from_store()` 构建语义索引
- 新增依赖注入函数：
  - `get_semantic_index(app: FastAPI = Request) -> SemanticIndex`
  - `get_embedder(app: FastAPI = Request) -> EmbeddingService`

---

#### 20. `app/routers/v1.py`（修改）

**修改内容**：
- `upload_document` 函数：在关键词索引更新后，追加调用 `semantic_index.index_document(req.id, parsed.text)` 同步更新语义索引。函数签名新增参数 `semantic_index: SemanticIndex = Depends(...)`

---

#### 21. `requirements.txt`（修改）

新增依赖：
```
fastembed
faiss-cpu
numpy
```

---

### Phase 2 验证清单

| # | 测试场景 | 期望结果 |
|---|---------|---------|
| 1 | `GET /v2/search?q=服务器挂了` | sop-001（后端）和 sop-004（SRE）排在前两位 |
| 2 | `GET /v2/search?q=黑客攻击` | sop-005（安全团队）排在第一 |
| 3 | `GET /v2/search?q=机器学习模型出问题` | sop-008（AI 算法）排在第一 |
| 4 | 对比 Phase 1 和 Phase 2 结果差异 | 语义搜索能找到 "服务器挂了" 相关文档，关键词搜索可能找不到 |

---

## Phase 3：On-Call Agent 对话

### 目标

实现 Agent 对话接口和页面。Agent 使用 DeepSeek V4 Flash 作为推理后端，拥有 `readFile(fname)` 工具能力，能根据用户问题自动定位并读取相关 SOP 文件，综合给出回答。**整个工具调用过程通过 SSE 实时展示给用户。**

### LLM 配置

- **Provider**：DeepSeek（兼容 OpenAI API 协议）
- **模型**：`deepseek-v4-flash`
- **Base URL**：`https://api.deepseek.com/v1`
- **SDK**：使用 `openai` Python SDK（设置 `base_url` 指向 DeepSeek）

---

### 新增文件

---

#### 22. `app/services/llm_client.py`

**功能**：LLM 客户端，封装 DeepSeek API 调用，支持工具调用和流式输出。

| 成员 | 类型 | 说明 |
|------|------|------|
| `LLMConfig` | dataclass | `api_key: str` — DeepSeek API Key；`base_url: str` — `https://api.deepseek.com/v1`；`model: str` — `deepseek-v4-flash`；`max_tokens: int` — 最大生成 token 数，默认 4096；`temperature: float` — 默认 0.1（低温度保证回答确定性） |
| `ToolCall` | dataclass | `id: str` — 工具调用 ID；`name: str` — 工具名称；`arguments: dict` — 工具参数 |
| `LLMResponse` | dataclass | `text: str \| None` — 文本回复（无工具调用时）；`tool_calls: list[ToolCall]` — 工具调用列表 |
| `LLMClient` | class | DeepSeek LLM 客户端 |
| `LLMClient.__init__(self, config: LLMConfig, store: DocumentStore)` | 方法 | 初始化 OpenAI 客户端：`openai.AsyncOpenAI(api_key=config.api_key, base_url=config.base_url)`。持有 store 引用用于构建文档索引 |
| `LLMClient._build_system_prompt(self) -> str` | 方法 | 构造 system prompt，包含：(1) 角色定义："你是一名经验丰富的 On-Call 值班工程师助手..."；(2) 行为准则：先查文档再回答、不编造信息、文件路径必须严格匹配等；(3) **文档索引表**：调用 `store.get_document_index()` 获取所有文档的 id/title/department，格式化为编号列表，每行如 `- sop-001.html: 后端服务 On-Call SOP（后端服务团队，涵盖 OOM、超时、降级、故障分级）`；(4) 使用说明：根据用户问题关键词判断对应部门，然后调用 readFile 读取对应文件 |
| `LLMClient.chat(self, messages: list[dict], tools: list[dict] \| None = None) -> LLMResponse` | 异步方法 | 发送非流式聊天请求：(1) 确保 messages[0] 为 system prompt；(2) 调用 `self._client.chat.completions.create(model=..., messages=messages, tools=tools, temperature=...)`；(3) 解析响应，提取文本或 tool_calls；(4) 返回 LLMResponse。用于 Agent 内部推理轮次 |
| `LLMClient.chat_stream(self, messages: list[dict], tools: list[dict] \| None = None) -> AsyncGenerator[str, None]` | 异步生成器 | 发送流式聊天请求：(1) 调用 `self._client.chat.completions.create(..., stream=True)`；(2) 逐 chunk yield delta 文本内容；(3) 遇到 tool_calls 时收集完整后 yield 特殊的 tool_call JSON 片段。**用于最终回答的流式输出** |
| `LLMClient.validate_connection(self) -> bool` | 异步方法 | 发送简短测试请求验证 API 连接和认证是否正常。启动时调用，失败则记录警告日志 |

**实现要点**：
- System prompt 中的文档索引是关键——Agent 依赖它来判断应该读取哪个文件。100 份文档的索引约 3-5K tokens
- 使用 `openai` SDK 的 `AsyncOpenAI` 确保与 FastAPI 的异步架构兼容
- 流式输出时，DeepSeek 对 tool_calls 的流式处理与 OpenAI 略有差异——注意处理 `finish_reason="tool_calls"` 时收集完整的 tool call 参数

---

#### 23. `app/services/tool_executor.py`

**功能**：工具执行器，实现并执行 Agent 可用的所有工具。目前仅 `readFile` 一个工具，架构上预留扩展空间。

| 成员 | 类型 | 说明 |
|------|------|------|
| `ToolResult` | dataclass | `success: bool` — 是否成功；`content: str` — 文件内容（成功时）或错误信息（失败时）；`tool_name: str` — 工具名称；`filename: str` — 读取的文件名 |
| `READFILE_TOOL_DEFINITION` | dict (模块级常量) | readFile 工具的 OpenAI/DeepSeek 格式定义：`{"type": "function", "function": {"name": "readFile", "description": "读取 data/ 目录下的 SOP 文档，获取详细的操作流程和处理步骤", "parameters": {"type": "object", "properties": {"fname": {"type": "string", "description": "文件名, 如 sop-001.html"}}, "required": ["fname"]}}}` |
| `ALL_TOOLS` | list[dict] (模块级常量) | `[READFILE_TOOL_DEFINITION]`，Agent 可用工具的完整列表 |
| `ToolExecutor` | class | 工具执行器 |
| `ToolExecutor.__init__(self, data_dir: Path)` | 方法 | 设置 `data_dir` 为绝对路径。**注意：不需要 DocumentStore，直接读取磁盘文件**——这保证了 Agent 读取的始终是最新文件内容 |
| `ToolExecutor.execute(self, tool_name: str, arguments: dict) -> ToolResult` | 方法 | 工具调用分发器。根据 `tool_name` 路由到对应处理方法。当前仅支持 `"readFile"`。未来扩展新工具时在此添加路由 |
| `ToolExecutor._read_file(self, filename: str) -> str` | 方法 | **安全读取文件**（详见下方安全措施）。返回文件内容 |
| `ToolExecutor._validate_and_resolve(self, filename: str) -> Path` | 方法 | 路径安全校验（详见 `_read_file` 内部流程） |

**`_read_file` 内部实现流程（安全关键）**：

```
1. 空值检查：if not filename → raise ValueError("文件名不能为空")
2. 路径分隔符检查：if "/" in filename or "\\" in filename → raise ValueError("文件名不能包含路径分隔符")
3. 构造绝对路径：file_path = (self.data_dir / filename).resolve()
4. 路径穿越检查：if not str(file_path).startswith(str(self.data_dir)) → raise PermissionError("路径穿越被拒绝")
5. 文件存在检查：if not file_path.is_file() → raise FileNotFoundError(f"文件不存在: {filename}")
6. 扩展名校验：if file_path.suffix not in {".html", ".txt", ".md", ".json", ".yaml", ".yml"} → raise PermissionError("不允许的文件类型")
7. 文件大小限制：if file_path.stat().st_size > 1 * 1024 * 1024 → raise ValueError("文件过大（最大 1MB）")
8. 返回文件内容：return file_path.read_text(encoding="utf-8")
```

安全措施说明：
- 第 2 步拒绝包含路径分隔符的文件名（阻止 `../../etc/passwd`）
- 第 3 步 `.resolve()` 消除 `..` 符号链接等（阻止 `sop-001/../../../etc/passwd`）
- 第 4 步最终确认解析后的绝对路径在 data_dir 之下（双重保险）
- 第 6 步限制可读文件类型（阻止读取 `.py`、`.exe` 等可执行文件）

---

#### 24. `app/services/agent_loop.py`

**功能**：Agent 主循环，编排 LLM 推理与工具执行之间的交互，通过异步生成器向调用方暴露每一步的状态。

| 成员 | 类型 | 说明 |
|------|------|------|
| `AgentEventType` | enum | `STATUS` — 状态更新；`TOOL_CALL` — 工具调用开始；`TOOL_RESULT` — 工具执行结果；`TEXT` — LLM 文本回复片段；`ERROR` — 错误；`DONE` — 对话结束 |
| `AgentEvent` | dataclass | `type: AgentEventType`；`content: str` — 事件内容（JSON 字符串或纯文本）；`metadata: dict \| None` — 附加元数据（如工具名称、耗时） |
| `MAX_ITERATIONS` | 模块级常量 | `5`，防止 Agent 陷入无限工具调用循环 |
| `AgentLoop` | class | Agent 循环控制器 |
| `AgentLoop.__init__(self, llm: LLMClient, executor: ToolExecutor, max_iterations: int = MAX_ITERATIONS)` | 方法 | 注入 LLM 客户端和工具执行器 |
| `AgentLoop.run(self, user_message: str, history: list[dict] \| None = None) -> AsyncGenerator[AgentEvent, None]` | 异步生成器 | **主循环**（详见下方流程图） |
| `AgentLoop._execute_tool_calls(self, tool_calls: list[ToolCall]) -> list[ToolResult]` | 方法 | 批量执行工具调用。对每个 ToolCall 调用 `executor.execute(tc.name, tc.arguments)`，**并行执行**（使用 `asyncio.gather`）多个独立的 readFile 调用 |

**`run` 方法执行流程**：

```
输入: user_message, history (可选)
输出: AsyncGenerator[AgentEvent]

1. yield AgentEvent(STATUS, "正在分析您的问题...")
2. 构建 messages 列表:
   - messages[0] = {"role": "system", "content": llm._build_system_prompt()}
   - messages[1..N] = history (对话历史，如有)
   - messages[N+1] = {"role": "user", "content": user_message}

3. for iteration in range(MAX_ITERATIONS):
   a. yield AgentEvent(STATUS, f"正在思考... (第 {iteration + 1} 轮)")
   b. response = await llm.chat(messages, tools=ALL_TOOLS)
   c. 将 response 的 assistant message 追加到 messages

   d. if response 有 tool_calls:
        for tc in response.tool_calls:
            yield AgentEvent(TOOL_CALL, json.dumps({
                "tool": tc.name,
                "filename": tc.arguments.get("fname", "unknown")
            }))

        results = await self._execute_tool_calls(response.tool_calls)

        for result in results:
            preview = result.content[:300] + "..." if len(result.content) > 300 else result.content
            yield AgentEvent(TOOL_RESULT, json.dumps({
                "tool": result.tool_name,
                "filename": result.filename,
                "success": result.success,
                "preview": preview
            }))
            将 results 转换为 tool result messages 追加到 messages

   e. else (纯文本回复):
        # 最终回答，不在循环中流式输出
        # 而是返回后由 router 调用 chat_stream 重新流式输出
        yield AgentEvent(TEXT, response.text)
        break

4. if iteration >= MAX_ITERATIONS (未正常结束):
   yield AgentEvent(ERROR, "Agent 达到最大推理轮次，请尝试重新提问")

5. yield AgentEvent(DONE, "")
```

**实现要点**：
- Agent 内部轮次使用**非流式** `llm.chat`（速度快，且便于解析 tool_calls）
- 最终文本回答使用**流式** `llm.chat_stream`（在 router 层处理，见 v3.py）
- 实际上可以这样优化：Agent 内部全部用非流式 `chat`，最终回答也在循环内得到完整文本后 yield 一个 TEXT 事件即可。流式输出 token 在 router 层通过重新调用 `chat_stream` 实现（用完整 messages 历史）
- 更简单的做法：Agent 循环用非流式 chat，最终文本一次性 yield。前端用打字机效果模拟流式感。**权衡后选择简单做法**——Agent 返回完整答案，前端通过 CSS 动画模拟打字效果

---

#### 25. `app/routers/v3.py`

**功能**：Phase 3 路由，挂载在 `/v3` 前缀下。实现对话 SSE 接口和对话页面。

| 函数 | 方法/路径 | 说明 |
|------|-----------|------|
| `router = APIRouter(prefix="/v3", tags=["Phase 3"])` | 模块级变量 | 创建路由器实例 |
| `chat(request: Request, agent_loop: AgentLoop = Depends(...)) -> StreamingResponse` | `POST /chat` | 处理对话请求（详见下方流程） |
| `chat_page() -> HTMLResponse` | `GET /` | 渲染并返回 `templates/v3.html` 对话页面 |

**`POST /chat` 实现流程**：

```
输入: JSON body {"message": "数据库主从延迟超过30秒怎么处理？", "history": [...]}
输出: StreamingResponse (text/event-stream)

1. 解析请求体中的 message 和 history
2. 定义异步生成器 event_generator():
   a. async for event in agent_loop.run(message, history):
        if event.type == AgentEventType.TEXT:
            # 最终文本，逐字符流式发送（模拟 token 流）
            for char in event.content:
                yield f"data: {json.dumps({'type': 'text', 'content': char})}\n\n"
                await asyncio.sleep(0.015)  # 模拟流式延迟
        else:
            yield f"data: {json.dumps({'type': event.type.value, 'content': event.content})}\n\n"
   b. yield f"data: {json.dumps({'type': 'done'})}\n\n"
3. 返回 StreamingResponse(event_generator(), media_type="text/event-stream")
   设置响应头:
   - Cache-Control: no-cache
   - Connection: keep-alive
   - X-Accel-Buffering: no  (防止 nginx 缓冲 SSE)
```

**会话管理**：使用内存字典 `_sessions: dict[str, list[dict]]` 存储对话历史：
- 前端首次请求时生成 UUID 作为 session_id，后续请求携带此 ID
- 如果请求体包含 `session_id`，从 `_sessions` 加载历史；否则创建新 session
- 每轮对话后将 user message 和 assistant response 追加到对应 session 的历史

---

#### 26. `app/templates/v3.html`

**功能**：Agent 对话界面。

页面布局：
```
┌──────────────────────────────────────────────┐
│         Phase 3: On-Call Agent               │
│         (副标题) 你的智能值班助手              │
├──────────────────────────────────────────────┤
│                                              │
│  ┌─ 对话区域 ────────────────────────────┐   │
│  │                                       │   │
│  │  [用户消息气泡]                        │   │
│  │  数据库主从延迟超过30秒怎么处理？        │   │
│  │                                       │   │
│  │  [状态指示] 🔄 正在分析您的问题...     │   │
│  │                                       │   │
│  │  [工具调用卡片]                        │   │
│  │   📄 正在读取 sop-002.html            │   │
│  │   ┌──────────────────────────────┐    │   │
│  │   │ 文件内容预览 (前300字)...      │    │   │
│  │   └──────────────────────────────┘    │   │
│  │                                       │   │
│  │  [助手消息气泡 - Markdown 渲染]        │   │
│  │  根据数据库DBA SOP文档，主从延迟超过   │   │
│  │  30秒的处理步骤如下：                 │   │
│  │  1. 首先通过 SHOW SLAVE STATUS...    │   │
│  │                                       │   │
│  └───────────────────────────────────────┘   │
│                                              │
│  ┌─ 输入区域 ───────────────────────────┐   │
│  │  [输入框_____________________] [发送] │   │
│  │  [示例: 服务OOM了怎么办] [数据库延迟]  │   │
│  └───────────────────────────────────────┘   │
└──────────────────────────────────────────────┘
```

JavaScript SSE 处理逻辑：
- 使用 `EventSource` 或 `fetch` + `ReadableStream` 连接 `/v3/chat` SSE 端点
- SSE 事件处理：
  - `status` → 显示/更新状态指示器（加载动画）
  - `tool_call` → 创建工具调用卡片（图标 + 文件名），突出显示
  - `tool_result` → 填充工具调用卡片的文件预览区（折叠长内容，点击展开）
  - `text` → 追加字符到助手消息气泡（打字机效果）
  - `error` → 显示红色错误提示
  - `done` → 移除加载指示器，启用输入框
- 示例问题按钮：点击后自动填入输入框
- 支持 Enter 发送、Shift+Enter 换行
- 对话历史自动滚动到最新消息

---

### Phase 3 修改文件

---

#### 27. `app/main.py`（修改二）

**修改内容**：
- `_register_routers(app)`：新增 `app.include_router(v3.router)`
- `_setup_services(app)`：新增以下服务初始化：
  - `app.state.llm_config = LLMConfig.from_env()`（从环境变量读取）
  - `app.state.llm_client = LLMClient(app.state.llm_config, app.state.store)`
  - `app.state.tool_executor = ToolExecutor(settings.data_dir)`
  - `app.state.agent_loop = AgentLoop(app.state.llm_client, app.state.tool_executor)`
- 新增依赖注入函数：
  - `get_agent_loop(app: FastAPI = Request) -> AgentLoop`

---

#### 28. `app/config.py`（修改）

**新增内容**：

| 成员 | 类型 | 说明 |
|------|------|------|
| `Settings.llm_api_key` | str | DeepSeek API Key，默认从 `DEEPSEEK_API_KEY` 环境变量读取 |
| `Settings.llm_base_url` | str | DeepSeek API 地址，默认 `https://api.deepseek.com/v1` |
| `Settings.llm_model` | str | 模型名称，默认 `deepseek-v4-flash` |
| `Settings.llm_max_tokens` | int | 最大生成 token，默认 4096 |
| `Settings.llm_temperature` | float | 生成温度，默认 0.1 |

---

#### 29. `app/models/schemas.py`（修改）

**新增类**：

| 类名 | 类型 | 字段 | 说明 |
|------|------|------|------|
| `ChatRequest` | BaseModel | `message: str`（必填，max_length=4000）, `session_id: str \| None`, `history: list[dict] \| None` | Phase 3 对话请求 |
| `ChatEvent` | BaseModel | `type: str`, `content: str`, `metadata: dict \| None` | SSE 事件结构（用于类型标注） |

---

#### 30. `requirements.txt`（修改）

新增依赖：
```
openai
sse-starlette
```

---

### Phase 3 验证清单

| # | 测试场景 | 期望行为 |
|---|---------|---------|
| 1 | "数据库主从延迟超过30秒怎么处理？" | Agent 调用 readFile("sop-002.html")，返回 SHOW SLAVE STATUS 等具体步骤 |
| 2 | "服务 OOM 了怎么办？" | Agent 调用 readFile("sop-001.html")，返回堆转储、扩容、回滚等建议 |
| 3 | "P0 故障的响应流程是什么？" | Agent 可能读取多个 SOP，综合给出回答（应涉及战争室、升级路径等内容） |
| 4 | "怀疑有人入侵了系统" | Agent 调用 readFile("sop-005.html")，返回安全事件分级和响应流程 |
| 5 | "推荐结果质量下降了" | Agent 调用 readFile("sop-008.html")，返回 AI 算法方向的排查思路 |
| 6 | 路径穿越攻击 `readFile("../../etc/passwd")` | 返回 PermissionError，不泄露文件系统信息 |
| 7 | 读取不存在文件 `readFile("nonexistent.html")` | 返回 FileNotFoundError，Agent 能理解错误并尝试其他方式 |

---

## Phase 4：本地部署

### 目标

完成项目测试、配置模板、README 文档，确保项目可一键启动。

### 新增文件

---

#### 31. `tests/__init__.py`

**功能**：空文件，标记 tests 为 Python 包。

---

#### 32. `tests/conftest.py`

**功能**：pytest 共享 fixture，提供测试基础设施。

| 成员 | 类型 | 说明 |
|------|------|------|
| `test_data_dir` | fixture (session) | 临时目录，包含 3 份代表性 SOP：sop-001.html（后端）、sop-002.html（数据库）、sop-005.html（安全）。使用 pytest 的 `tmp_path_factory` 创建 |
| `app` | fixture (session) | 创建 FastAPI TestClient。通过 `create_app()` 创建 app，通过环境变量将 `data_dir` 指向 `test_data_dir`。使用 `httpx.ASGITransport` |
| `sample_html` | fixture | 返回一份最小合法的 SOP HTML 字符串，用作 POST /v1/documents 的测试数据 |

**实现要点**：
- `app` fixture 需 patch `settings.data_dir` 指向临时测试目录
- 测试数据需包含 `<script>` 标签内容（验证排除逻辑）
- session 级别避免每个测试重复初始化模型

---

#### 33. `tests/test_v1.py`

**功能**：Phase 1 关键词搜索引擎测试。

| 测试函数 | 说明 |
|---------|------|
| `test_upload_document_valid(app)` | 上传有效 HTML，断言 201 + 返回 title "后端服务 On-Call SOP" |
| `test_upload_document_invalid_id(app)` | 上传 id 包含 `../` 的文档，断言 422 校验错误 |
| `test_upload_document_oversized(app)` | 上传超过 1MB 的 HTML，断言 413 或 422 |
| `test_search_oom(app)` | 搜索 `?q=OOM`，断言结果中第一条为 sop-001 |
| `test_search_fault_returns_multiple(app)` | 搜索 `?q=故障`，断言结果数量 > 1 |
| `test_search_replication_returns_empty(app)` | 搜索 `?q=replication`，断言空结果（词仅在 script 中） |
| `test_search_cdn_returns_both(app)` | 搜索 `?q=CDN`，断言结果包含 sop-003 和 sop-010 |
| `test_search_special_char_ampersand(app)` | 搜索 `?q=&`，断言不报错并返回包含 & 字符的文档 |
| `test_search_empty_query(app)` | 搜索 `?q=`（空），断言返回空结果列表且不报错 |
| `test_search_query_too_long(app)` | 搜索 501 字符的 q，断言 422 |
| `test_search_page_returns_html(app)` | 访问 `/v1`，断言 200 + Content-Type 为 text/html |

---

#### 34. `tests/test_v2.py`

**功能**：Phase 2 语义搜索引擎测试。

| 测试函数 | 说明 |
|---------|------|
| `test_search_server_down(app)` | 搜索 `?q=服务器挂了`，断言 sop-001（后端）或 sop-004（SRE）在前两名 |
| `test_search_hacker_attack(app)` | 搜索 `?q=黑客攻击`，断言 sop-005（安全团队）排名第一 |
| `test_search_ml_problem(app)` | 搜索 `?q=机器学习模型出问题`，断言 sop-008（AI 算法）排名第一 |
| `test_search_scores_descending(app)` | 搜索任意词，断言结果按 score 降序排列 |
| `test_search_all_have_scores(app)` | 断言所有结果的 score 在 (0, 1) 区间 |
| `test_search_page_returns_html(app)` | 访问 `/v2`，断言 200 + Content-Type 为 text/html |

---

#### 35. `tests/test_v3.py`

**功能**：Phase 3 Agent 对话测试。

| 测试函数 | 说明 |
|---------|------|
| `test_agent_db_replication_delay(app)` | 提问 "数据库主从延迟超过30秒怎么处理？"，验证：(1) 响应中 tool_call 事件指向 sop-002.html；(2) 最终回答包含 SHOW SLAVE STATUS 相关建议 |
| `test_agent_oom(app)` | 提问 "服务 OOM 了怎么办？"，验证 tool_call 指向 sop-001.html |
| `test_agent_p0_incident(app)` | 提问 "P0 故障的响应流程是什么？"，验证回答包含战争室、升级路径等内容 |
| `test_agent_intrusion(app)` | 提问 "怀疑有人入侵了系统"，验证 tool_call 指向 sop-005.html |
| `test_agent_recommendation_quality(app)` | 提问 "推荐结果质量下降了"，验证 tool_call 指向 sop-008.html |
| `test_agent_path_traversal_prevented(app)` | 模拟 Agent 尝试调用 readFile("../../etc/passwd")，验证工具返回 PermissionError，Agent 不泄露系统信息 |
| `test_agent_nonexistent_file(app)` | 模拟 Agent 尝试调用 readFile("nonexistent.html")，验证工具返回 FileNotFoundError |
| `test_agent_tool_call_displayed(app)` | 验证 SSE 流中包含 type=tool_call 和 type=tool_result 的事件 |
| `test_agent_streaming_response(app)` | 验证 SSE 流的 Content-Type 为 text/event-stream |
| `test_agent_empty_message(app)` | 发送空 message，验证 422 |
| `test_chat_page_returns_html(app)` | 访问 `/v3`，断言 200 + HTML |

**注意**：Phase 3 测试依赖 DeepSeek API，需在 CI 环境中配置 `DEEPSEEK_API_KEY`。在无网络环境下这些测试应 skip。

---

#### 36. `.env.example`

**功能**：环境变量配置模板，开发者复制为 `.env` 后填入实际值。

```
# DeepSeek API 配置 (Phase 3 必需)
DEEPSEEK_API_KEY=your-deepseek-api-key-here

# 可选配置
# DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
# DEEPSEEK_MODEL=deepseek-v4-flash
# DATA_DIR=./data
# DEBUG=false
```

---

### Phase 4 修改文件

---

#### 37. `README.md`（修改）

**功能**：更新 README，补充完整的项目说明。

新增章节：
- **项目简介**：On-Call 助手的三阶段能力概述
- **快速开始**：
  ```bash
  pip install -r requirements.txt
  cp .env.example .env
  # 编辑 .env 填入 DEEPSEEK_API_KEY
  uvicorn app.main:app --reload --port 8000
  ```
- **API 文档**：链接到 `/docs` (Swagger UI) 和 `/redoc`
- **访问地址**：
  - Phase 1 搜索：`http://localhost:8000/v1`
  - Phase 2 语义搜索：`http://localhost:8000/v2`
  - Phase 3 Agent：`http://localhost:8000/v3`
- **运行测试**：`pytest tests/ -v`

---

## 附录 A：依赖版本约束

```
# requirements.txt 最终版本
fastapi>=0.115.0,<1.0.0
uvicorn[standard]>=0.30.0
lxml>=5.0.0
beautifulsoup4>=4.12.0
jieba>=0.42.0
scikit-learn>=1.5.0
scipy>=1.13.0
fastembed>=0.4.0
faiss-cpu>=1.8.0
numpy>=1.26.0,<2.0.0
openai>=1.50.0
sse-starlette>=2.0.0
jinja2>=3.1.0
pytest>=8.0.0
httpx>=0.27.0
```

## 附录 B：启动时序图

```
uvicorn app.main:app
  │
  ▼
create_app()
  ├── FastAPI()
  ├── _register_routers(app)     # 注册 /v1 /v2 /v3 路由
  └── _register_startup(app)
        │
        ▼ (app 启动后)
      _setup_services(app)
        ├── Tokenizer()            # jieba 初始化（~50ms）
        ├── HtmlParser()           # lxml 初始化（~1ms）
        ├── DocumentStore()        # 空仓库（~0ms）
        ├── KeywordIndex()         # TF-IDF 初始化（~1ms）
        ├── EmbeddingService()     # FastEmbed 加载模型（首次 ~5s，缓存后 ~1s）
        ├── SemanticIndex()        # FAISS 初始化（~1ms）
        ├── LLMClient()            # DeepSeek 客户端初始化（~1ms）
        ├── ToolExecutor()         # 工具执行器初始化（~0ms）
        └── AgentLoop()            # Agent 循环初始化（~0ms）
      │
      ▼
      _load_documents(app)
        ├── 遍历 data/*.html       # 100 份文件
        ├── 每份: parse → store → tokenize → TF-IDF → embedding
        └── 全量重建索引            # TF-IDF fit_transform + FAISS build
                                   # 总耗时 ~2-5s（含模型推理）
```

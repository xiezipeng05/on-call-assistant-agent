# On-Call 助手 Agent

基于 Python + FastAPI 的智能值班助手，支持关键词搜索、语义搜索和 AI Agent 对话。

## 快速开始

```bash
cd code
pip install -r requirements.txt
cp .env.example .env          # 编辑 .env 填入 DEEPSEEK_API_KEY
uvicorn app.main:app --reload --port 8000
```

## 访问地址

| 页面 | URL |
|------|-----|
| Phase 1: 关键词搜索 | http://localhost:8000/v1 |
| Phase 2: 语义搜索 | http://localhost:8000/v2 |
| Phase 3: Agent 对话 | http://localhost:8000/v3 |
| API 文档 (Swagger) | http://localhost:8000/docs |

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `DEEPSEEK_API_KEY` | DeepSeek API Key（Phase 3 必需） | - |
| `DEEPSEEK_BASE_URL` | DeepSeek API 地址 | `https://api.deepseek.com/v1` |
| `DEEPSEEK_MODEL` | 模型名称 | `deepseek-v4-flash` |
| `DATA_DIR` | SOP 文档目录 | `../data`（自动解析） |
| `HF_ENDPOINT` | HuggingFace 镜像 | `https://hf-mirror.com` |
| `DEBUG` | 调试模式 | `false` |

## 运行测试

```bash
cd code
pytest tests/ -v                         # 全部测试
pytest tests/test_v1.py -v               # 仅 Phase 1
pytest tests/test_v3.py -v -k "not agent"  # 跳过需 API Key 的测试
```

## 项目结构

```
code/
├── app/
│   ├── main.py              # FastAPI 入口
│   ├── config.py            # 配置
│   ├── models/schemas.py    # 数据模型
│   ├── routers/v1.py v2.py v3.py  # 路由
│   ├── services/            # 服务层
│   │   ├── parser.py        # HTML 解析
│   │   ├── tokenizer.py     # 中文分词
│   │   ├── keyword_index.py # TF-IDF 检索引擎
│   │   ├── embedding.py     # 嵌入模型
│   │   ├── semantic_index.py# FAISS 语义索引
│   │   ├── llm_client.py    # DeepSeek 客户端
│   │   ├── tool_executor.py # 工具执行器
│   │   └── agent_loop.py    # Agent 循环
│   └── templates/           # Jinja2 页面模板
├── tests/                   # 测试
└── requirements.txt
data/                        # SOP 文档（.html）
docs/                        # 文档
```

## 文档

- [架构设计](docs/architecture.md)
- [开发计划](docs/plan.md)
- [项目需求概述](docs/项目概述.md)

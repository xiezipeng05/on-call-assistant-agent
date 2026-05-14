import logging

from fastapi import FastAPI

from .config import settings
from .routers import home, sop, v1, v2, v3
from .services.agent_loop import AgentLoop
from .services.document_store import DocumentStore
from .services.embedding import EmbeddingService
from .services.keyword_index import KeywordIndex
from .services.llm_client import LLMClient, LLMConfig
from .services.parser import HtmlParser
from .services.semantic_index import SemanticIndex
from .services.tokenizer import Tokenizer
from .services.tool_executor import ToolExecutor

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _setup_services(app: FastAPI) -> None:
    logger.info("Initializing services...")
    app.state.tokenizer = Tokenizer()
    app.state.parser = HtmlParser()
    app.state.store = DocumentStore()
    app.state.keyword_index = KeywordIndex(app.state.store, app.state.tokenizer)
    app.state.embedder = EmbeddingService()
    app.state.semantic_index = SemanticIndex(app.state.store, app.state.embedder)

    # Phase 3: LLM + Agent
    if settings.llm_api_key:
        llm_config = LLMConfig(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
        )
        app.state.llm_client = LLMClient(llm_config, app.state.store)
        app.state.tool_executor = ToolExecutor(settings.data_dir)
        app.state.agent_loop = AgentLoop(
            app.state.llm_client, app.state.tool_executor
        )
        logger.info("LLM client initialized: model=%s", settings.llm_model)
    else:
        logger.warning(
            "DEEPSEEK_API_KEY not set. Phase 3 (Agent) will be unavailable."
        )
        app.state.llm_client = None
        app.state.tool_executor = None
        app.state.agent_loop = None


def _load_documents(app: FastAPI) -> None:
    data_dir = settings.data_dir
    logger.info("Loading documents from %s...", data_dir)
    app.state.keyword_index.load_from_disk(data_dir, app.state.parser)
    logger.info(
        "Keyword index: %d documents loaded.",
        app.state.store.count(),
    )
    app.state.semantic_index.build_from_store()
    logger.info("Semantic index: %d vectors built.", app.state.semantic_index.count)


def create_app() -> FastAPI:
    app = FastAPI(title="On-Call Assistant Agent")

    _setup_services(app)
    _load_documents(app)

    app.include_router(home.router)
    app.include_router(sop.router)
    app.include_router(v1.router)
    app.include_router(v2.router)
    app.include_router(v3.router)

    return app


app = create_app()

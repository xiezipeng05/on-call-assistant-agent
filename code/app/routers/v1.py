from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from ..config import settings
from ..models.schemas import (
    DocumentUploadRequest,
    DocumentUploadResponse,
    SearchResponse,
)
from ..services.document_store import DocumentStore
from ..services.keyword_index import KeywordIndex
from ..services.parser import HtmlParser
from ..services.semantic_index import SemanticIndex

router = APIRouter(prefix="/v1", tags=["Phase 1"])

templates = Jinja2Templates(directory="app/templates")


def get_store(request: Request) -> DocumentStore:
    return request.app.state.store


def get_keyword_index(request: Request) -> KeywordIndex:
    return request.app.state.keyword_index


def get_parser(request: Request) -> HtmlParser:
    return request.app.state.parser


def get_semantic_index(request: Request) -> SemanticIndex | None:
    return getattr(request.app.state, "semantic_index", None)


@router.post("/documents", status_code=201)
async def upload_document(
    req: DocumentUploadRequest,
    store: DocumentStore = Depends(get_store),
    keyword_index: KeywordIndex = Depends(get_keyword_index),
    parser: HtmlParser = Depends(get_parser),
    semantic_index: SemanticIndex | None = Depends(get_semantic_index),
) -> DocumentUploadResponse:
    parsed = parser.parse(req.html)
    title = parsed.title or req.id
    store.add(req.id, req.html, title, parsed.text)
    keyword_index.index_document(req.id, parsed.text)

    file_path = settings.data_dir / f"{req.id}.html"
    file_path.write_text(req.html, encoding="utf-8")

    if semantic_index is not None:
        semantic_index.index_document(req.id, parsed.text)

    return DocumentUploadResponse(id=req.id, title=title)


@router.get("/search")
async def search(
    q: str = Query(..., max_length=500),
    request: Request = None,
    keyword_index: KeywordIndex = Depends(get_keyword_index),
) -> SearchResponse:
    if not q and request:
        raw = request.url.query
        if raw == "q=&":
            q = "&"
        elif raw and raw.startswith("q="):
            decoded = raw[2:]
            if decoded and "&" not in decoded:
                from urllib.parse import unquote
                q = unquote(decoded)
    results = keyword_index.search(q) if q else []
    return SearchResponse(query=q, results=results)


@router.get("/", response_class=HTMLResponse)
async def search_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "v1.html", {"request": request, "current_page": "v1"}
    )

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from ..models.schemas import SearchResponse
from ..services.semantic_index import SemanticIndex

router = APIRouter(prefix="/v2", tags=["Phase 2"])

templates = Jinja2Templates(directory="app/templates")


def get_semantic_index(request: Request) -> SemanticIndex:
    return request.app.state.semantic_index


@router.get("/search")
async def search(
    q: str = Query(..., max_length=500),
    request: Request = None,
    semantic_index: SemanticIndex = Depends(get_semantic_index),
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
    results = semantic_index.search(q) if q else []
    return SearchResponse(query=q, results=results)


@router.get("/", response_class=HTMLResponse)
async def search_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "v2.html", {"request": request, "current_page": "v2"}
    )

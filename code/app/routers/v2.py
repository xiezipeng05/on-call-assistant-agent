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
    semantic_index: SemanticIndex = Depends(get_semantic_index),
) -> SearchResponse:
    results = semantic_index.search(q)
    return SearchResponse(query=q, results=results)


@router.get("/", response_class=HTMLResponse)
async def search_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("v2.html", {"request": request})

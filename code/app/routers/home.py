from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from ..services.document_store import DocumentStore

router = APIRouter(tags=["Home"])

templates = Jinja2Templates(directory="app/templates")


def get_store(request: Request) -> DocumentStore:
    return request.app.state.store


@router.get("/", response_class=HTMLResponse)
async def home(
    request: Request,
    store: DocumentStore = Depends(get_store),
):
    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "current_page": "home",
            "doc_count": store.count(),
        },
    )

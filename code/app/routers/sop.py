import math

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from ..services.document_store import DocumentStore

router = APIRouter(prefix="/sop", tags=["Document Viewer"])

templates = Jinja2Templates(directory="app/templates")

PAGE_SIZE = 5


def get_store(request: Request) -> DocumentStore:
    return request.app.state.store


@router.get("/", response_class=HTMLResponse)
async def list_documents(
    request: Request,
    page: int = Query(1, ge=1),
    store: DocumentStore = Depends(get_store),
):
    all_docs = store.get_all()
    all_docs.sort(key=lambda d: d.id)
    total = len(all_docs)
    total_pages = max(1, math.ceil(total / PAGE_SIZE))
    page = min(page, total_pages)

    start = (page - 1) * PAGE_SIZE
    end = start + PAGE_SIZE
    docs = all_docs[start:end]

    page_range = _build_page_range(page, total_pages)

    return templates.TemplateResponse(
        "sop_list.html",
        {
            "request": request,
            "current_page": "sop",
            "docs": [
                {"id": doc.id, "title": doc.title, "text": doc.text}
                for doc in docs
            ],
            "page": page,
            "total": total,
            "total_pages": total_pages,
            "page_range": page_range,
        },
    )


@router.get("/{doc_id}", response_class=HTMLResponse)
async def view_document(
    doc_id: str,
    request: Request,
    store: DocumentStore = Depends(get_store),
):
    doc = store.get(doc_id)
    if doc is None:
        return HTMLResponse(
            content=f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>文档未找到</title></head>
<body style="font-family:sans-serif;padding:40px;text-align:center;">
<h1>404</h1><p>文档 {doc_id} 不存在</p>
<p><a href="/sop/">返回文档库</a></p>
</body></html>""",
            status_code=404,
        )

    return HTMLResponse(
        content=f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{doc.title} — SOP 全文</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; background: #f0f2f5; color: #333; }}
        .navbar {{ background: #1a1a2e; padding: 0 24px; display: flex; align-items: center; height: 52px; gap: 4px; }}
        .navbar .brand {{ color: #e0e0e0; font-size: 16px; font-weight: 600; margin-right: 24px; text-decoration: none; }}
        .navbar a {{ color: #aaa; text-decoration: none; padding: 8px 16px; border-radius: 8px; font-size: 14px; transition: all .2s; }}
        .navbar a:hover {{ color: #fff; background: rgba(255,255,255,.08); }}
        .navbar a.active {{ color: #fff; background: rgba(255,255,255,.12); font-weight: 500; }}
        .container {{ max-width: 860px; margin: 0 auto; padding: 32px 24px; }}
        .doc-body {{ background: #fff; border-radius: 8px; padding: 32px; box-shadow: 0 1px 3px rgba(0,0,0,.06); line-height: 1.8; }}
        .doc-body h1 {{ font-size: 24px; border-bottom: 2px solid #4a90d9; padding-bottom: 12px; margin-bottom: 24px; }}
        .doc-body h2 {{ font-size: 18px; margin: 28px 0 12px; color: #2c3e50; }}
        .doc-body h3 {{ font-size: 16px; margin: 20px 0 8px; color: #34495e; }}
        .doc-body p {{ margin: 8px 0; }}
        .doc-body header, .doc-body footer {{ font-size: 13px; color: #888; }}
    </style>
</head>
<body>
    <nav class="navbar">
        <a href="/" class="brand">🛟 On-Call 助手</a>
        <a href="/v1/">关键词搜索</a>
        <a href="/v2/">语义搜索</a>
        <a href="/v3/">Agent 对话</a>
        <a href="/sop/" class="active">文档库</a>
    </nav>
    <div class="container">
        <div class="doc-body">
            {doc.html}
        </div>
    </div>
</body>
</html>""",
    )


def _build_page_range(page: int, total: int) -> list[int]:
    if total <= 7:
        return list(range(1, total + 1))
    if page <= 4:
        return list(range(1, 6)) + [0, total]
    if page >= total - 3:
        return [1, 0] + list(range(total - 4, total + 1))
    return [1, 0] + list(range(page - 2, page + 3)) + [0, total]

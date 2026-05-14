from pydantic import BaseModel, Field


class DocumentUploadRequest(BaseModel):
    id: str = Field(..., pattern=r"^[a-zA-Z0-9_-]+$")
    html: str = Field(..., min_length=1, max_length=1_000_000)


class DocumentUploadResponse(BaseModel):
    id: str
    title: str


class SearchResult(BaseModel):
    id: str
    title: str
    snippet: str
    score: float


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    session_id: str | None = None
    history: list[dict] | None = None

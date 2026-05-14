from dataclasses import dataclass, field


@dataclass
class StoredDocument:
    id: str
    html: str
    title: str
    text: str


class DocumentStore:
    """内存文档仓库，存储所有已摄入的文档原始数据。"""

    def __init__(self):
        self._docs: dict[str, StoredDocument] = {}

    def add(self, doc_id: str, html: str, title: str, text: str) -> None:
        self._docs[doc_id] = StoredDocument(
            id=doc_id, html=html, title=title, text=text
        )

    def get(self, doc_id: str) -> StoredDocument | None:
        return self._docs.get(doc_id)

    def get_all(self) -> list[StoredDocument]:
        return list(self._docs.values())

    def get_ids(self) -> list[str]:
        return list(self._docs.keys())

    def count(self) -> int:
        return len(self._docs)

    def get_document_index(self) -> list[dict]:
        """返回文档索引摘要，供 Phase 3 Agent system prompt 使用。"""
        return [
            {"id": doc.id, "title": doc.title}
            for doc in self._docs.values()
        ]

from dataclasses import dataclass

from bs4 import BeautifulSoup


@dataclass
class ParsedDocument:
    title: str
    text: str


class HtmlParser:
    """解析 HTML 文档，提取标题和纯文本，排除 <script>/<style>/<noscript> 内容。"""

    def __init__(self):
        self._parser = "lxml"

    def parse(self, html: str) -> ParsedDocument:
        soup = BeautifulSoup(html, self._parser)
        title = self._extract_title(soup)
        text = self._extract_text(soup)
        return ParsedDocument(title=title, text=text)

    def _extract_title(self, soup: BeautifulSoup) -> str:
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        if soup.h1 and soup.h1.string:
            return soup.h1.string.strip()
        return "Untitled"

    def _extract_text(self, soup: BeautifulSoup) -> str:
        for tag in soup.find_all(["script", "style", "noscript"]):
            tag.decompose()

        body = soup.body
        if body is None:
            return ""

        text = body.get_text(separator=" ", strip=True)

        # 合并多余空白
        import re
        text = re.sub(r"\s+", " ", text)
        return text.strip()

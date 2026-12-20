"""HTML -> clean text -> section-aware chunks."""
import re

from bs4 import BeautifulSoup

SECTION_RE = re.compile(r"^\s*item\s+(\d{1,2}[ab]?)\b[\.\s:\-—]", re.I)
SECTION_NAMES = {
    "1": "Business",
    "1a": "Risk Factors",
    "7": "MD&A",
    "7a": "Market Risk",
    "8": "Financial Statements",
}


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "head", "ix:header"]):
        t.decompose()
    text = soup.get_text("\n").replace("\xa0", " ")
    lines = (re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines())
    return "\n".join(ln for ln in lines if ln)


def _windows(text: str, size: int, overlap: int):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + size // 2, end)
            end = cut if cut != -1 else end
        yield text[start:end].strip()
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)


def chunk_text(text: str, size: int = 1500, overlap: int = 200) -> list:
    """Split into overlapping chunks, labelling each with its 10-K 'Item' section."""
    sections, current, buf = [], "Front matter", []
    for line in text.splitlines():
        m = SECTION_RE.match(line)
        if m and len(line) < 120:
            if buf:
                sections.append((current, "\n".join(buf)))
            code = m.group(1).lower()
            current = f"Item {code.upper()} - {SECTION_NAMES[code]}" if code in SECTION_NAMES else f"Item {code.upper()}"
            buf = []
        buf.append(line)
    if buf:
        sections.append((current, "\n".join(buf)))

    chunks = []
    for name, body in sections:
        for piece in _windows(body, size, overlap):
            if len(piece) > 80:
                chunks.append({"chunk_id": len(chunks), "section": name, "text": piece})
    return chunks

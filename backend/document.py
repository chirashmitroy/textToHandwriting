"""
Document model.

Every input (TXT now, PDF / OCR later) is converted into a list of Blocks.
The renderer only ever sees Blocks.

Default ("lines" mode): every line you type stays its own line, exactly like
writing answers in a notebook.
    first short line            -> centred, underlined title
    line starting with spaces   -> centred
    short line like "Introduction" or "Architecture" -> underlined sub-heading
    blank line                  -> empty line on the page
Markdown-style marks also work anywhere:
    # Title (centred)   ## Heading   ### Small heading
    - bullet  * bullet  • bullet     1. numbered item
"join" mode (for text pasted from PDFs): lines of a paragraph are joined.
"""
import re
from dataclasses import dataclass


@dataclass
class Block:
    kind: str            # "title" | "heading" | "line" | "paragraph" | "bullet" | "numbered" | "blank"
    text: str = ""
    level: int = 1       # heading level
    marker: str = ""     # "1." for numbered items
    align: str = "left"  # left | center | right


NOT_HEADINGS = re.compile(r"^(answer|ans|solution|sol|q\d*|question|ex|example|note|given|find|hence|"
                          r"therefore|\(?\d+\s*marks?\)?)\b", re.I)


def looks_like_subheading(line: str) -> bool:
    """short label lines people underline in notes: "Introduction", "Types of Testing" """
    words = line.split()
    if not 1 <= len(words) <= 5 or len(line) > 40:
        return False
    if line[-1] in ".,;!?" or NOT_HEADINGS.match(line) or re.search(r"\d", line):
        return False
    return line[0].isupper()


def _marked(line: str):
    """markdown-style marks; returns a Block or None"""
    m = re.match(r"^(#{1,3})\s+(.*)$", line)
    if m:
        level = len(m.group(1))
        if level == 1:
            return Block("title", m.group(2), align="center")
        return Block("heading", m.group(2), level=level)
    m = re.match(r"^[-*•]\s+(.*)$", line)
    if m:
        return Block("bullet", m.group(1))
    m = re.match(r"^(\d{1,3}[.)])\s+(.*)$", line)
    if m:
        return Block("numbered", m.group(2), marker=m.group(1))
    return None


def parse_text(text: str, mode: str = "lines", smart_headings: bool = True) -> list[Block]:
    text = text.replace("\r\n", "\n").replace("\t", "    ")
    return _parse_join(text) if mode == "join" else _parse_lines(text, smart_headings)


def _parse_lines(text: str, smart: bool) -> list[Block]:
    raw = text.split("\n")
    while raw and not raw[0].strip():
        raw.pop(0)
    while raw and not raw[-1].strip():
        raw.pop()
    blocks: list[Block] = []
    first = True
    for i, r in enumerate(raw):
        line = r.strip()
        if not line:
            blocks.append(Block("blank"))
            continue
        b = _marked(line)
        if b is None:
            centred = len(r) - len(r.lstrip(" ")) >= 6
            nxt = next((x.strip() for x in raw[i + 1:] if x.strip()), "")
            if smart and first and len(line) <= 45 and line[-1] not in ".,;:" and nxt:
                b = Block("title", line, align="center")
            elif centred:
                b = Block("line", line, align="center")
            elif smart and looks_like_subheading(line) and nxt:
                b = Block("heading", line, level=3)
            else:
                b = Block("line", line)
        blocks.append(b)
        first = False
    return blocks


def _parse_join(text: str) -> list[Block]:
    blocks: list[Block] = []
    para: list[str] = []

    def flush():
        if para:
            blocks.append(Block("paragraph", " ".join(para)))
            para.clear()

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            flush()
            if blocks and blocks[-1].kind != "blank":
                blocks.append(Block("blank"))
            continue
        b = _marked(line)
        if b:
            flush()
            blocks.append(b)
            continue
        para.append(line)
    flush()
    while blocks and blocks[-1].kind == "blank":
        blocks.pop()
    return blocks

"""
Handwriting sample sheet.

Generates printable A4 pages with boxes for every character. Each page has
four ArUco markers in the corners; the extractor (Phase 2) uses them to find
and straighten the page in a phone photo, then uses page_cells() below to
know exactly where every box is. Template and extractor share this file,
so they can never disagree about the layout.
"""
import math
from pathlib import Path
import string

import cv2
from PIL import Image, ImageDraw, ImageFont

from .glyphs import BASELINE_RATIO

DPI = 300
PAGE_W, PAGE_H = 2480, 3508                       # A4 @ 300 dpi
MARKER, MARKER_MARGIN = 170, 90
ARUCO_DICT = cv2.aruco.DICT_4X4_100   # ids 0-49 identical to DICT_4X4_50

SYMBOLS = list(".,!?;:'\"-_()[]{}/\\+*=<>@#%&$")
CHARSET = list(string.ascii_uppercase) + list(string.ascii_lowercase) + list(string.digits) + SYMBOLS

VARIANTS = 5            # boxes per character
GROUPS_PER_ROW = 2      # characters per row
ROWS_PER_PAGE = 12
GRID_LEFT, GRID_TOP = 150, 380
GROUP_GAP = 60
LABEL_H, BOX_H, ROW_GAP = 40, 150, 30
CELL_W = (PAGE_W - 2 * GRID_LEFT - GROUP_GAP * (GROUPS_PER_ROW - 1)) // (VARIANTS * GROUPS_PER_ROW)
CHARS_PER_PAGE = GROUPS_PER_ROW * ROWS_PER_PAGE


def num_pages() -> int:
    return math.ceil(len(CHARSET) / CHARS_PER_PAGE)


def marker_ids(page: int) -> list[int]:
    """TL, TR, BR, BL marker ids for a page"""
    return [page * 4 + i for i in range(4)]


def marker_corners(page: int) -> dict[int, tuple[int, int]]:
    """outer corner of each marker, keyed by marker id (page pixel coords)"""
    m, s = MARKER_MARGIN, MARKER
    pos = [(m, m), (PAGE_W - m - s, m), (PAGE_W - m - s, PAGE_H - m - s), (m, PAGE_H - m - s)]
    return {mid: p for mid, p in zip(marker_ids(page), pos)}


def page_cells(page: int) -> list[dict]:
    """every writing box on a page: char, variant number, box (x0, y0, x1, y1)"""
    chars = CHARSET[page * CHARS_PER_PAGE:(page + 1) * CHARS_PER_PAGE]
    cells = []
    for i, ch in enumerate(chars):
        row, group = divmod(i, GROUPS_PER_ROW)
        y0 = GRID_TOP + row * (LABEL_H + BOX_H + ROW_GAP) + LABEL_H
        gx = GRID_LEFT + group * (VARIANTS * CELL_W + GROUP_GAP)
        for v in range(VARIANTS):
            x0 = gx + v * CELL_W
            cells.append({"char": ch, "variant": v + 1, "box": (x0, y0, x0 + CELL_W, y0 + BOX_H)})
    return cells


def _font(size):
    return ImageFont.load_default(size=size)


def render_page(page: int) -> Image.Image:
    img = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    d = ImageDraw.Draw(img)
    aruco = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)

    for mid, (x, y) in marker_corners(page).items():
        marker = cv2.aruco.generateImageMarker(aruco, mid, MARKER)
        img.paste(Image.fromarray(marker).convert("RGB"), (x, y))

    total = num_pages()
    d.text((PAGE_W // 2, 150), f"Handwriting sample sheet  ·  page {page + 1} of {total}",
           fill=(40, 40, 40), font=_font(48), anchor="mm")
    d.text((PAGE_W // 2, 225),
           "Black or dark pen. Write each character once per box, sitting on the dashed line,",
           fill=(90, 90, 90), font=_font(34), anchor="mm")
    d.text((PAGE_W // 2, 270),
           "at your normal size. Fill at least 3 boxes per character; empty boxes are skipped.",
           fill=(90, 90, 90), font=_font(34), anchor="mm")

    guide = (150, 190, 230)
    label_font = _font(34)
    for c in page_cells(page):
        x0, y0, x1, y1 = c["box"]
        d.rectangle([x0, y0, x1, y1], outline=(205, 215, 230), width=2)
        base = y0 + BOX_H * BASELINE_RATIO
        for x in range(x0 + 6, x1 - 6, 18):                           # dashed baseline
            d.line([(x, base), (min(x + 9, x1 - 6), base)], fill=guide, width=3)
        xh = base - BOX_H * 0.22                                       # dotted x-height
        for x in range(x0 + 6, x1 - 6, 14):
            d.point([(x, xh), (x + 1, xh)], fill=(200, 215, 235))
        if c["variant"] == 1:
            label = c["char"] if c["char"] != " " else "space"
            name = "upper" if label.isupper() else "lower" if label.islower() else ""
            d.text((x0 + 4, y0 - 6), f"{label}   {name}".strip(), fill=(110, 110, 110),
                   font=label_font, anchor="ls")
    return img


def generate_template(path: str | Path) -> Path:
    pages = [render_page(i) for i in range(num_pages())]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(path, format="PDF", save_all=True, append_images=pages[1:], resolution=DPI)
    return path

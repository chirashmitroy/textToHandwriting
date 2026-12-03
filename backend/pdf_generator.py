"""Output engine: saves rendered pages as PDF (and optionally PNG)."""
from io import BytesIO
from pathlib import Path

from PIL import Image


def pages_to_pdf_bytes(pages: list[Image.Image], dpi: int = 200) -> bytes:
    buf = BytesIO()
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:],
                  resolution=dpi, quality=92)
    return buf.getvalue()


def save_pdf(pages: list[Image.Image], path: str | Path, dpi: int = 200) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pages_to_pdf_bytes(pages, dpi))
    return path


def save_pngs(pages: list[Image.Image], prefix: str | Path) -> list[Path]:
    out = []
    for i, p in enumerate(pages, 1):
        f = Path(f"{prefix}_{i}.png")
        p.save(f)
        out.append(f)
    return out

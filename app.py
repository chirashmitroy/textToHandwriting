"""
Personal Handwriting Generator - local server.

Run:   python app.py
Open:  http://127.0.0.1:8000
"""
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.document import parse_text
from backend.extractor import ExtractError, describe, extract_image
from backend.glyphs import get_handwriting
from backend.pdf_generator import pages_to_pdf_bytes
from backend.renderer import PageOptions, Renderer
from backend.sentence_sheet import SETS, generate_copy_sheet
from backend.template import generate_template

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
TEMPLATE = ROOT / "handwriting" / "sample_template.pdf"

app = FastAPI(title="Personal Handwriting Generator")
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "frontend" / "index.html")


@app.get("/api/status")
def status():
    return get_handwriting().coverage()


@app.get("/api/template")
def template():
    if not TEMPLATE.exists():
        generate_template(TEMPLATE)
    return FileResponse(TEMPLATE, filename="handwriting_sample_sheet.pdf")


@app.get("/api/copy-sheet")
def copy_sheet(set: str = "A"):
    set_ = set.upper()
    if set_ not in SETS:
        raise HTTPException(404, "Unknown copy sheet.")
    suffix = "" if set_ == "A" else f"_{set_}"
    path = ROOT / "handwriting" / f"copy_sheet{suffix}.pdf"
    if not path.exists():
        generate_copy_sheet(path, set_)
    return FileResponse(path, filename=f"handwriting_copy_sheet{suffix}.pdf")


@app.post("/api/samples")
async def upload_samples(files: list[UploadFile] = File(...)):
    """photos of filled sample sheets -> letters saved into handwriting/glyphs"""
    results = []
    tmp = ROOT / "handwriting" / "samples"
    tmp.mkdir(parents=True, exist_ok=True)
    for f in files:
        path = tmp / f"upload_{f.filename}"
        path.write_bytes(await f.read())
        try:
            r = extract_image(path)
            results.append({"file": f.filename, "ok": True, "message": describe(r), **r})
        except ExtractError as e:
            results.append({"file": f.filename, "ok": False, "error": str(e)})
        finally:
            path.unlink(missing_ok=True)
    return {"results": results, "bank": get_handwriting(reload=True).coverage()}


@app.post("/api/generate")
async def generate(
    text: str = Form(""),
    file: UploadFile | None = File(None),
    paper: str = Form("A4"),
    style: str = Form("ruled"),
    paper_color: str = Form("white"),
    margin_line: bool = Form(False),
    ink: str = Form("blue"),
    ink_custom: str = Form("#1d3a8a"),
    pen: str = Form("normal"),
    size: str = Form("medium"),
    line_spacing: str = Form("normal"),
    slant: float = Form(0.0),
    word_spacing: float = Form(1.0),
    letter_spacing: float = Form(1.0),
    variation: float = Form(0.8),
    margin_left: float = Form(25),
    margin_right: float = Form(12),
    margin_top: float = Form(25),
    margin_bottom: float = Form(15),
    date: str = Form(""),
    page_numbers: bool = Form(False),
    effect: str = Form("none"),
    output: str = Form("pdf"),
    layout: str = Form("lines"),
    smart_headings: bool = Form(False),
):
    if file is not None and file.filename:
        raw = await file.read()
        text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise HTTPException(400, "Type some text or choose a .txt file.")

    clamp = lambda v, lo, hi: max(lo, min(v, hi))
    opts = PageOptions(
        paper=paper, style=style, paper_color=paper_color, margin_line=margin_line,
        ink=ink_custom if ink == "custom" else ink, pen=pen, size=size, line_spacing=line_spacing,
        slant=clamp(slant, -20, 20), word_spacing=clamp(word_spacing, 0.5, 2.5),
        letter_spacing=clamp(letter_spacing, 0.3, 3.0), variation=clamp(variation, 0.0, 2.0),
        margin_left=margin_left, margin_right=margin_right, margin_top=margin_top,
        margin_bottom=margin_bottom, date=date.strip(), page_numbers=page_numbers, effect=effect)
    renderer = Renderer(get_handwriting(), opts)
    pages = renderer.render(parse_text(text, mode=layout, smart_headings=smart_headings))

    OUTPUT.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d_%H%M%S_%f}"[:-3]
    headers = {"X-Pages": str(len(pages)),
               "X-Real-Words": str(renderer.stats["words"]),
               "X-Pieces": str(renderer.stats["pieces"]),
               "X-Letters": str(renderer.stats["letters"])}
    if output == "png":
        import io, zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
            for i, pg in enumerate(pages, 1):
                b = io.BytesIO()
                pg.save(b, format="PNG")
                z.writestr(f"page_{i}.png", b.getvalue())
        name = f"handwritten_{stamp}.zip"
        (OUTPUT / name).write_bytes(buf.getvalue())
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={**headers, "X-Saved-As": name,
                                 "Content-Disposition": f'attachment; filename="{name}"'})
    pdf = pages_to_pdf_bytes(pages, opts.dpi)
    name = f"handwritten_{stamp}.pdf"
    (OUTPUT / name).write_bytes(pdf)
    return Response(pdf, media_type="application/pdf",
                    headers={**headers, "X-Saved-As": name,
                             "Content-Disposition": f'inline; filename="{name}"'})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

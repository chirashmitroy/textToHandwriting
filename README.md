# Personal Handwriting Generator

Turns typed text into handwritten-looking PDF pages, running entirely on your computer.

## Setup (Windows + VS Code)

Open the project folder in VS Code, then in the terminal (Ctrl + `):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8000 in your browser.

If `activate` is blocked, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

## Text formatting

By default every line you type stays its own line (exam / notes layout):
- a short first line becomes a centred, underlined title
- short label lines ("Introduction", "Architecture") are underlined as headings
- blank lines stay blank; long lines wrap
Switch "Layout" to "Join wrapped lines" for text pasted from PDFs.

Old markdown-style marks still work:

```
# Big heading
## Smaller heading
- bullet point
1. numbered item
```
A blank line starts a new paragraph. Hard-wrapped lines are joined back into one paragraph.

## Your handwriting

There are two sample sheets. Print both at actual size (not "fit to page").

**Letter sheet** (`/api/template`): every character in boxes, used for any word
the app hasn't seen you write.

**Copy sheets A and B** (`/api/copy-sheet`, `/api/copy-sheet?set=B`): printed sentences you copy in your normal,
flowing handwriting on the line below. Every word is cut out and labelled
automatically, and used whole when generating, so joins and slant are real.
Use the same pen you normally write with. Keep clear gaps between words.

If you write a line differently from the printed sentence, add what you actually
wrote to `handwriting/copy_corrections.json` (keys: "1".."4" for set A, "B1".."B4"
for set B), then upload that page again.

Photograph each page from above with all 4 corner squares visible, then click
"Add photos of filled pages". Upload a page again to replace it.

Command-line alternative: `python -m backend.extractor photo1.jpg photo2.jpg`

## How words are built

1. Whole words you wrote on a copy sheet are used as they are.
2. Other words are assembled from natural pieces of your words ("ment", "th", "ing"),
   cut out automatically (`backend/chunks.py`). Pieces are only trusted when several
   samples agree.
3. Anything still missing uses your letter-sheet letters, then the fallback font.

More copy sheets = more pieces = more natural, readable pages.

## Structure

```
app.py                  local web server (FastAPI)
backend/document.py     text -> blocks (heading, paragraph, bullet, ...)
backend/glyphs.py       handwriting engine: your glyph bank + font fallback
backend/renderer.py     page layout, paper styles, natural variation
backend/pdf_generator.py
backend/template.py     letter sheet (layout shared with the extractor)
backend/sentence_sheet.py  copy sheet
backend/extractor.py    photos -> letters and words
frontend/               the browser UI
handwriting/glyphs/     your letters: U+0061/1.png ... (one folder per character)
handwriting/words/      your words from copy sheets + page*.json labels
output/                 every generated PDF is also saved here
```

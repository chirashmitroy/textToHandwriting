"""
Handwriting engine: where letter and word shapes come from.

A Glyph is an ink mask (Pillow "L" image, 255 = ink) plus:
    baseline  y of the writing line inside the mask (px from top)
    xh        x-height of the writer in the mask's pixels (height of a, e, n, o ...)
The renderer scales every glyph so its x-height matches the chosen writing
size, so letters, whole words and fallback fonts all come out the same size.

Sources, best first:
    WordBank   whole words from your copy sheets  handwriting/words/page*.json
    GlyphBank  single letters from letter sheets  handwriting/glyphs/U+0061/*.png
    FontGlyphSource  fallback font for anything missing

Folders use code points because Windows file names are case-insensitive
("a" and "A" would collide) and cannot contain characters like ? : * "
"""
from dataclasses import dataclass
import json
from pathlib import Path
import random
import statistics
import string

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASELINE_RATIO = 0.62  # dashed line position in the letter-sheet boxes

ROOT = Path(__file__).resolve().parent.parent
GLYPH_DIR = ROOT / "handwriting" / "glyphs"
WORD_DIR = ROOT / "handwriting" / "words"
FONT_DIR = ROOT / "handwriting" / "fonts"

FALLBACK_FONTS = [
    "C:/Windows/Fonts/segoepr.ttf",   # Segoe Print (Windows)
    "C:/Windows/Fonts/segoesc.ttf",   # Segoe Script (Windows)
    "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

X_CHARS = set("acemnorsuvwxz")                     # letters that are exactly x-height tall
# characters whose lowest ink point sits on the baseline
ON_BASELINE = (set(string.ascii_letters + string.digits) - set("gjpqyQ")) | set(".!?:")
DEFAULT_XH_300DPI = 33                             # ~2.8 mm, used only if nothing can be measured


@dataclass
class Glyph:
    mask: Image.Image   # L mode, 255 = ink
    baseline: float     # px from top of mask
    xh: float           # writer's x-height in this mask's pixels


def code_folder(ch: str) -> str:
    return f"U+{ord(ch):04X}"


def _ink_rows(im: Image.Image):
    rows = np.where(np.asarray(im).max(axis=1) > 60)[0]
    return (int(rows[0]), int(rows[-1])) if len(rows) else None


class FontGlyphSource:
    """Fallback: renders characters from a font file."""

    def __init__(self, font_path: str | None = None, box: int = 160):
        self.box = box
        self.font = self._load(font_path, int(box * 0.55))
        top, bottom = self.font.getbbox("x", anchor="ls")[1::2]
        self.xh = max(1, bottom - top)
        self.cache: dict[str, list[Glyph]] = {}

    @staticmethod
    def _load(font_path, size):
        candidates = [font_path] if font_path else []
        candidates += [str(p) for p in sorted(FONT_DIR.glob("*.[ot]tf"))]
        candidates += FALLBACK_FONTS
        for c in candidates:
            if c and Path(c).exists():
                try:
                    return ImageFont.truetype(c, size)
                except OSError:
                    pass
        return ImageFont.load_default(size=size)

    def variants(self, ch: str) -> list[Glyph]:
        if ch not in self.cache:
            pad = self.box // 4
            w = int(self.font.getlength(ch)) + pad * 2
            img = Image.new("L", (max(w, 1), self.box), 0)
            base = self.box * BASELINE_RATIO
            ImageDraw.Draw(img).text((pad, base), ch, font=self.font, fill=255, anchor="ls")
            bbox = img.getbbox()
            if bbox:
                img = img.crop((bbox[0], 0, bbox[2], self.box))
            self.cache[ch] = [Glyph(img, base, self.xh)]
        return self.cache[ch]


class GlyphBank:
    """Single letters from your letter sheets (several variants each).
    Characters missing from the bank fall back to the font source."""

    def __init__(self, folder: Path = GLYPH_DIR, fallback: FontGlyphSource | None = None):
        self.fallback = fallback or FontGlyphSource()
        self.glyphs: dict[str, list[Glyph]] = {}
        raw: dict[str, list[Image.Image]] = {}
        folder = Path(folder)
        if folder.exists():
            for d in folder.iterdir():
                if d.is_dir() and d.name.startswith("U+"):
                    ims = [Image.open(p).convert("L") for p in sorted(d.glob("*.png"))]
                    if ims:
                        raw[chr(int(d.name[2:], 16))] = ims

        # How far below the printed dashed line do your letters really sit?
        offsets, heights = [], []
        for ch, ims in raw.items():
            for im in ims:
                rows = _ink_rows(im)
                if not rows:
                    continue
                if ch in ON_BASELINE:
                    offsets.append(rows[1] + 1 - im.height * BASELINE_RATIO)
                if ch in X_CHARS:
                    heights.append(rows[1] - rows[0] + 1)
        offset = statistics.median(offsets) if offsets else 0
        self.xh = statistics.median(heights) if heights else DEFAULT_XH_300DPI

        for ch, ims in raw.items():
            out = []
            for im in ims:
                rows = _ink_rows(im)
                if not rows:
                    continue
                if ch in ON_BASELINE:
                    base = rows[1] + 1                       # snap: bottom of the letter = line
                else:
                    base = im.height * BASELINE_RATIO + offset   # g, y, -, = ... keep relative position
                out.append(Glyph(im, base, self.xh))
            if out:
                self.glyphs[ch] = out

    def variants(self, ch: str) -> list[Glyph]:
        return self.glyphs.get(ch) or self.fallback.variants(ch)

    def pick(self, ch: str) -> Glyph:
        return random.choice(self.variants(ch))


class WordBank:
    """Whole words from your copy sheets."""

    def __init__(self, folder: Path = WORD_DIR, xh: float | None = None):
        self.words: dict[str, list[Glyph]] = {}
        folder = Path(folder)
        entries = []
        for f in sorted(folder.glob("page*.json")) if folder.exists() else []:
            try:
                entries += json.loads(f.read_text(encoding="utf-8"))["words"]
            except (ValueError, KeyError):
                continue
        items = []
        for e in entries:
            p = folder / e["file"]
            if p.exists():
                items.append((e["text"], Image.open(p).convert("L"), float(e["baseline"])))

        # your x-height on lines, measured from words like "a", "can", "some", "user"
        hs = []
        for text, im, base in items:
            core = text.strip(".,;:!?")
            rows = _ink_rows(im)
            if core and rows and set(core) <= X_CHARS:
                hs.append(rows[1] - rows[0] + 1)
        xh = statistics.median(hs) if len(hs) >= 3 else (xh or DEFAULT_XH_300DPI)
        self.xh = xh
        for text, im, base in items:
            self.words.setdefault(text, []).append(Glyph(im, base, xh))

    def get(self, token: str) -> list[Glyph] | None:
        return self.words.get(token)

    def __len__(self):
        return sum(len(v) for v in self.words.values())


class Handwriting:
    """Everything the renderer needs: words first, then letters, then font."""

    def __init__(self):
        from .chunks import ChunkBank
        self.letters = GlyphBank()
        self.words = WordBank()
        self.chunks = ChunkBank(self.words.words)

    def pick_letter(self, ch: str) -> Glyph:
        return self.letters.pick(ch)

    def pick_word(self, token: str) -> Glyph | None:
        found = self.words.get(token)
        return random.choice(found) if found else None

    def coverage(self) -> dict:
        g = self.letters.glyphs
        return {
            "characters": len(g),
            "variants": sum(len(v) for v in g.values()),
            "words": len(self.words.words),
            "word_samples": len(self.words),
            "pieces": len(self.chunks.chunks),
        }


_cache: Handwriting | None = None


def get_handwriting(reload: bool = False) -> Handwriting:
    global _cache
    if _cache is None or reload:
        _cache = Handwriting()
    return _cache

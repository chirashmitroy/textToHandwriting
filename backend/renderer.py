"""
Page composer: turns Blocks into page images using a glyph source.

Ink is drawn onto a separate grayscale "ink layer" and coloured at the end,
so overlapping letters blend naturally and the ink colour can change freely.
"""
from dataclasses import dataclass
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .document import Block
from .glyphs import Glyph, Handwriting

PAPERS_MM = {"A4": (210, 297), "A5": (148, 210), "Letter": (215.9, 279.4),
             "Legal": (215.9, 355.6), "B5": (176, 250)}
INKS = {"blue": (22, 45, 140), "black": (28, 28, 34), "red": (165, 25, 25),
        "green": (20, 105, 55), "royal": (35, 70, 190), "purple": (90, 40, 130)}
PAPER_COLORS = {"white": (251, 251, 246), "bright": (255, 255, 255), "cream": (250, 244, 225),
                "yellow": (253, 246, 190), "grey": (238, 238, 236), "old": (240, 228, 200)}
LINE_GAP_MM = {"small": 7.0, "medium": 8.0, "large": 9.5}     # ruled line distance
XH_RATIO = 0.36          # x-height as a share of the line distance (typical notebook writing)
LEAD_PUNCT, TRAIL_PUNCT = "([{\"'", ".,;:!?)]}\"'"
SPACING = {"compact": 0.9, "normal": 1.0, "wide": 1.25}
RULE_COLOR = (178, 204, 232)
MARGIN_COLOR = (228, 140, 140)


@dataclass
class PageOptions:
    paper: str = "A4"
    style: str = "ruled"          # ruled | notebook | legal | blank | grid | dotted
    paper_color: str = "white"
    margin_line: bool = True
    ink: str = "blue"             # name from INKS or "#rrggbb"
    size: str = "medium"
    line_spacing: str = "normal"
    margin_left: float = 25       # mm
    margin_right: float = 12
    margin_top: float = 25
    margin_bottom: float = 15
    variation: float = 0.8        # 0 = perfectly regular, 1 = natural, 2 = messy
    letter_spacing: float = 1.0
    word_spacing: float = 1.0
    slant: float = 0.0            # degrees, + leans right
    pen: str = "normal"           # fine | normal | bold
    date: str = ""                # written at the top of the first page
    page_numbers: bool = False
    effect: str = "none"          # none | scan | photo
    dpi: int = 200
    seed: int | None = None


def ink_rgb(ink: str):
    if ink in INKS:
        return INKS[ink]
    s = ink.lstrip("#")
    if len(s) == 6:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    return INKS["blue"]


class Renderer:
    def __init__(self, hw: Handwriting, opts: PageOptions):
        self.hw = hw
        self.o = opts
        self.rng = random.Random(opts.seed)
        w_mm, h_mm = PAPERS_MM.get(opts.paper, PAPERS_MM["A4"])
        self.W, self.H = self.mm(w_mm), self.mm(h_mm)
        base_gap = self.mm(LINE_GAP_MM.get(opts.size, 8.0))
        self.gap = round(base_gap * SPACING.get(opts.line_spacing, 1.0))
        self.xh = base_gap * XH_RATIO                     # target x-height in page px
        self.left, self.right = self.mm(opts.margin_left), self.W - self.mm(opts.margin_right)
        top, bottom = self.mm(opts.margin_top), self.H - self.mm(opts.margin_bottom)
        self.rules = list(range(top + self.gap, bottom, self.gap))
        self.pages: list[tuple[Image.Image, Image.Image]] = []
        self.row = 0
        self.stats = {"words": 0, "pieces": 0, "letters": 0}

    # ---------- helpers ----------
    def mm(self, v):
        return int(round(v * self.o.dpi / 25.4))

    def j(self, amount):
        """random jitter scaled by the variation setting"""
        a = amount * self.o.variation
        return self.rng.uniform(-a, a)

    def paper(self):
        o = self.o
        bg = PAPER_COLORS.get(o.paper_color, PAPER_COLORS["white"])
        img = Image.new("RGB", (self.W, self.H), bg)
        d = ImageDraw.Draw(img)
        lw = max(1, o.dpi // 100)
        style = o.style
        rule = (160, 190, 150) if style == "legal" else RULE_COLOR
        if style in ("ruled", "notebook", "legal"):
            for y in self.rules:
                d.line([(0, y), (self.W, y)], fill=rule, width=lw)
        elif style == "grid":
            step = self.mm(5)
            for x in range(0, self.W, step):
                d.line([(x, 0), (x, self.H)], fill=RULE_COLOR, width=1)
            for y in range(0, self.H, step):
                d.line([(0, y), (self.W, y)], fill=RULE_COLOR, width=1)
        elif style == "dotted":
            step, r = self.mm(5), max(1, o.dpi // 100)
            for x in range(step, self.W, step):
                for y in range(step, self.H, step):
                    d.ellipse([x - r, y - r, x + r, y + r], fill=RULE_COLOR)
        if o.margin_line and style in ("ruled", "notebook", "legal"):
            mx = self.left - self.mm(3)
            d.line([(mx, 0), (mx, self.H)], fill=MARGIN_COLOR, width=lw)
            if style == "legal":
                d.line([(mx + self.mm(1.2), 0), (mx + self.mm(1.2), self.H)], fill=MARGIN_COLOR, width=lw)
        if style == "notebook":
            # header box like a college notebook: Date ____  Page ____
            x0, y0 = self.W - self.mm(62), self.mm(7)
            x1, y1 = self.W - self.mm(8), self.mm(19)
            d.rounded_rectangle([x0, y0, x1, y1], radius=self.mm(3), outline=MARGIN_COLOR, width=lw)
            mid = (y0 + y1) // 2
            f = ImageFont.load_default(size=self.mm(2.6))
            d.text((x0 + self.mm(2), mid - self.mm(2.8)), "Date", fill=MARGIN_COLOR, font=f)
            d.text((x0 + self.mm(2), mid + self.mm(0.6)), "Page", fill=MARGIN_COLOR, font=f)
            d.line([(x0 + self.mm(11), mid - self.mm(0.5)), (x1 - self.mm(3), mid - self.mm(0.5))],
                   fill=MARGIN_COLOR, width=1)
            d.line([(x0 + self.mm(11), y1 - self.mm(1.8)), (x1 - self.mm(3), y1 - self.mm(1.8))],
                   fill=MARGIN_COLOR, width=1)
            self.header_slots = ((x0 + self.mm(13), mid - self.mm(1)), (x0 + self.mm(13), y1 - self.mm(2.3)))
        return img

    def new_page(self):
        self.pages.append((self.paper(), Image.new("L", (self.W, self.H), 0)))
        self.row = 0

    @property
    def ink(self):
        return getattr(self, "_active", None) or self.pages[-1][1]

    def ensure_row(self):
        if not self.pages or self.row >= len(self.rules):
            self.new_page()

    def next_row(self, n=1):
        self.row += n

    # ---------- planning: which images make up a word ----------
    def plan(self, token: str, scale: float):
        """returns [(glyph, size_factor, gap_after, is_word)] and total width"""
        xh = self.xh * scale
        items = []

        gap = xh * self.hw.chunks.gap * self.o.letter_spacing

        def add_word(g):
            items.append([g, xh / g.xh * (1 + self.j(0.03)), xh * 0.06, "word"])

        def add_letters(text):
            for ch in text:
                g = self.hw.pick_letter(ch)
                items.append([g, xh / g.xh * (1 + self.j(0.05)), gap + xh * self.j(0.03), "letter"])

        def add_pieces(text):
            """build an unknown word from natural pieces of your real words"""
            for part, g in self.hw.chunks.split(text, self.rng):
                if g is None:
                    add_letters(part)
                else:
                    items.append([g, xh / g.xh * (1 + self.j(0.03)), gap + xh * self.j(0.02), "piece"])

        whole = self.hw.pick_word(token)
        if whole:
            add_word(whole)
        else:
            core = token.lstrip(LEAD_PUNCT)
            lead = token[:len(token) - len(core)]
            stripped = core.rstrip(TRAIL_PUNCT)
            trail, core = core[len(stripped):], stripped
            add_letters(lead)
            g = self.hw.pick_word(core) if core else None
            if g:
                add_word(g)
            else:
                add_pieces(core)
            add_letters(trail)
        if items:
            items[-1][2] = 0
        width = sum(g.mask.width * s + gap for g, s, gap, _ in items)
        return items, width

    # ---------- drawing ----------
    def stamp(self, mask: Image.Image, x: float, y: float):
        """max-blend a mask onto the ink layer at (x, y)"""
        x, y = int(round(x)), int(round(y))
        region = self.ink.crop((x, y, x + mask.width, y + mask.height))
        self.ink.paste(ImageChops.lighter(region, mask), (x, y))

    def draw_glyph(self, g: Glyph, s: float, x: float, baseline: float, kind: str):
        w, h = max(1, round(g.mask.width * s)), max(1, round(g.mask.height * s))
        m = g.mask.resize((w, h), Image.LANCZOS)
        if self.o.variation > 0:
            opacity = self.rng.uniform(0.85, 1.0)
            m = m.point(lambda v: int(v * opacity))
        pad = h // 2
        tile = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
        tile.paste(m, (pad, pad))
        anchor = (pad, pad + g.baseline * s)
        if self.o.slant:
            k = math.tan(math.radians(self.o.slant))
            tile = tile.transform(tile.size, Image.AFFINE, (1, k, -k * anchor[1], 0, 1, 0),
                                  resample=Image.BICUBIC)
        natural = kind != "letter"
        tile = tile.rotate(self.j(1.0 if natural else 2.0), resample=Image.BICUBIC, center=anchor)
        dy = self.j(self.xh * (0.03 if natural else 0.05))
        self.stamp(tile, x - anchor[0], baseline + dy - anchor[1])
        self.stats[kind + "s"] += 1
        return w

    def draw_plan(self, items, x, baseline):
        for g, s, gap, kind in items:
            x += self.draw_glyph(g, s, x, baseline, kind) + gap
        return x

    def write(self, text, scale=1.0, indent=0.0, hanging=0.0, prefix=None,
              underline=False, align="left"):
        """lay out wrapped text line by line (left, centre or right), then draw it"""
        plans = [self.plan(t, scale) for t in text.split()]
        if not plans:
            self.next_row()
            return
        start_first = self.left + (hanging if prefix else indent)
        start_rest = self.left + (hanging if hanging else indent)
        # break into lines
        lines, cur, width = [], [], 0.0
        for items, w in plans:
            gap = self.xh * scale * self.o.word_spacing * (1.0 + self.j(0.2))
            start = start_first if not lines else start_rest
            if cur and start + width + gap + w > self.right:
                lines.append((cur, width))
                cur, width = [], 0.0
            if cur:
                cur.append((None, gap))
                width += gap
            cur.append((items, w))
            width += w
        lines.append((cur, width))

        for n, (parts, width) in enumerate(lines):
            self.ensure_row()
            start = start_first if n == 0 else start_rest
            if align == "center":
                x = (self.left + self.right) / 2 - width / 2
            elif align == "right":
                x = self.right - width
            else:
                x = start + self.j(self.xh * 0.1)
            slope = self.j(0.005)
            x0 = x
            if n == 0 and prefix:
                prefix(self.left + indent, self.rules[self.row] - 1)
            for items, w in parts:
                if items is None:
                    x += w
                    continue
                base = self.rules[self.row] - 1 + slope * (x - x0)
                x = self.draw_plan(items, x, base)
            if underline:
                self.underline(x0, x, self.rules[self.row] - 1 + slope * (x - x0), scale)
            self.next_row()

    def underline(self, x0, x1, y, scale):
        d = ImageDraw.Draw(self.ink)
        y += self.xh * 0.45
        width = max(2, int(self.xh * scale * 0.12))
        pts, steps = [], 12
        for i in range(steps + 1):
            t = i / steps
            pts.append((x0 + (x1 - x0) * t, y + self.j(self.xh * 0.06) + math.sin(t * 3) * 2))
        d.line(pts, fill=220, width=width, joint="curve")

    def bullet_dot(self, x, y):
        d = ImageDraw.Draw(self.ink)
        r = self.xh * 0.14 * (1 + self.j(0.2))
        cx, cy = x + self.xh * 0.3, y - self.xh * 0.5
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=230)

    # ---------- blocks ----------
    def render(self, blocks: list[Block]):
        self.pages, self.row = [], 0
        self.new_page()
        indent = self.xh * 1.6
        for i, b in enumerate(blocks):
            if b.kind == "blank":
                if self.row != 0:                       # never start a page with a gap
                    self.next_row()
            elif b.kind == "title":
                self.write(b.text, scale=1.3, underline=True, align="center")
            elif b.kind == "heading":
                scale = {2: 1.12}.get(b.level, 1.0)
                prev = blocks[i - 1].kind if i else "blank"
                if b.level == 2 and self.row != 0 and prev != "blank":
                    self.next_row()
                self.write(b.text, scale=scale, underline=True, align=b.align)
            elif b.kind == "bullet":
                self.write(b.text, indent=indent * 0.5, hanging=indent * 1.2,
                           prefix=self.bullet_dot)
            elif b.kind == "numbered":
                def num(x, y, marker=b.marker):
                    self.draw_plan(self.plan(marker, 1.0)[0], x, y)
                self.write(b.text, indent=indent * 0.5, hanging=indent * 1.6, prefix=num)
            else:                                       # line / paragraph
                self.write(b.text, align=b.align)
        return self.finish()

    def extras(self):
        """date and page numbers, written in your handwriting"""
        o = self.o
        for n, (paper, ink) in enumerate(self.pages):
            self._active = ink
            if o.style == "notebook" and getattr(self, "header_slots", None):
                (dx, dy), (px, py) = self.header_slots
                if o.date and n == 0:
                    self.write_at(o.date, dx, dy, 0.75)
                if o.page_numbers:
                    self.write_at(str(n + 1), px, py, 0.75)
            else:
                if o.date and n == 0:
                    items, w = self.plan(o.date, 0.9)
                    self.write_at(o.date, self.right - w, self.mm(o.margin_top) - self.mm(2), 0.9)
                if o.page_numbers:
                    label = str(n + 1)
                    items, w = self.plan(label, 0.9)
                    self.write_at(label, (self.W - w) / 2, self.H - self.mm(7), 0.9)
        self._active = None

    def write_at(self, text, x, baseline, scale):
        for token in text.split():
            items, width = self.plan(token, scale)
            x = self.draw_plan(items, x, baseline) + self.xh * scale

    def finish(self):
        o = self.o
        self.extras()
        color = Image.new("RGB", (self.W, self.H), ink_rgb(o.ink))
        out = []
        for paper, ink in self.pages:
            if o.pen == "bold":
                ink = ink.filter(ImageFilter.MaxFilter(3))
            elif o.pen == "fine":
                ink = ImageChops.multiply(ink, ink.filter(ImageFilter.MinFilter(3)).point(lambda v: min(255, v * 2)))
            ink = ink.filter(ImageFilter.GaussianBlur(o.dpi / 400))
            page = Image.composite(color, paper, ink)
            out.append(apply_effect(page, o.effect, self.rng))
        return out


def apply_effect(page: Image.Image, effect: str, rng) -> Image.Image:
    """make the page look scanned or photographed"""
    if effect not in ("scan", "photo"):
        return page
    import numpy as np
    w, h = page.size
    a = np.asarray(page).astype(np.float32)
    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, 3 if effect == "scan" else 5, a.shape[:2])
    a += noise[..., None]
    if effect == "photo":
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        cx, cy = w * rng.uniform(0.35, 0.65), h * rng.uniform(0.3, 0.5)
        dist = np.sqrt(((xx - cx) / w) ** 2 + ((yy - cy) / h) ** 2)
        shade = 1.0 - 0.22 * dist ** 1.5 - 0.06 * (xx / w)            # vignette + side light
        a *= shade[..., None]
        a *= np.array([1.0, 0.985, 0.95], dtype=np.float32)              # warm indoor light
    else:
        a = a * 0.97 + 4
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    angle = rng.uniform(-0.4, 0.4) if effect == "scan" else rng.uniform(-1.2, 1.2)
    edge = (235, 235, 232) if effect == "scan" else (70, 66, 60)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=edge)
    return img.filter(ImageFilter.GaussianBlur(0.4 if effect == "scan" else 0.7))

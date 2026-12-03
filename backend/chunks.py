"""
Chunk bank: natural letters and letter groups cut out of your real words.

Your copy-sheet words are made of ink pieces: sometimes one letter ("I", "t"),
sometimes several joined letters ("he", "ment"). For each word we work out which
letters each piece holds, using how wide letters usually are (m is wide, i is
narrow). Every piece, and every run of neighbouring pieces, becomes a chunk:
    "fermentum" -> "fe" + "rm" + "ent" + "um"   (pieces of other words)
so words you never wrote are still built from your flowing handwriting.
"""
from dataclasses import dataclass
import math

import cv2
import numpy as np
from PIL import Image

from .glyphs import Glyph

# typical letter widths, in x-heights
NARROW = set("iljI.,:;'!|")
SEMI = set("tfr1()-")
WIDE = set("mwMW")


def letter_width(ch: str) -> float:
    if ch in NARROW:
        return 0.35
    if ch in SEMI:
        return 0.6
    if ch in WIDE:
        return 1.4
    if ch.isupper():
        return 1.1
    return 0.85


TALL = set("bdhklABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")   # always reach up
MAYBE_TALL = set("tfij!?")                                    # sometimes (t, f, dots)
LOW = set("gjpqy")                                            # always hang below
MAYBE_LOW = set("fQ,;")


@dataclass
class Piece:
    x0: int
    x1: int
    mask: np.ndarray    # full word-height mask containing only this piece's ink
    tall: bool = False  # ink well above x-height
    low: bool = False   # ink below the baseline
    dot: bool = False   # a small separate mark above the letters (i, j dots)


def mark_shape(pieces, baseline, xh):
    for p in pieces:
        rows = np.where(p.mask.max(axis=1) > 60)[0]
        if len(rows):
            p.tall = rows[0] < baseline - 1.5 * xh
            p.low = rows[-1] > baseline + 0.4 * xh
        n, _, st, _ = cv2.connectedComponentsWithStats((p.mask > 60).astype(np.uint8), 8)
        for k in range(1, n):
            top, h, w = st[k, 1], st[k, 3], st[k, 2]
            if h < 0.45 * xh and w < 0.5 * xh and top + h < baseline - 1.0 * xh:
                p.dot = True


def shape_penalty(letters, pieces):
    """does this piece look like it could hold these letters?"""
    tall = any(p.tall for p in pieces)
    low = any(p.low for p in pieces)
    pen = 0.0
    if any(c in TALL for c in letters) and not tall:
        pen += 2.0
    if tall and not any(c in TALL or c in MAYBE_TALL for c in letters):
        pen += 2.0
    if any(c in LOW for c in letters) and not low:
        pen += 2.0
    if low and not any(c in LOW or c in MAYBE_LOW for c in letters):
        pen += 2.0
    if any(p.dot for p in pieces) and not any(c in "ij?!" for c in letters):
        pen += 2.0
    return pen


def pieces_of(mask_img: Image.Image) -> list[Piece]:
    """ink pieces from left to right; dots and crossbars join the piece below them"""
    m = np.asarray(mask_img)
    n, labels, stats, _ = cv2.connectedComponentsWithStats((m > 60).astype(np.uint8), 8)
    comps = sorted((stats[k, 0], stats[k, 0] + stats[k, 2], k) for k in range(1, n)
                   if stats[k, cv2.CC_STAT_AREA] >= 8)
    groups: list[list] = []
    for x0, x1, k in comps:
        if groups:
            gx0, gx1, ks = groups[-1]
            overlap = min(x1, gx1) - max(x0, gx0)
            if overlap > 0.4 * min(x1 - x0, gx1 - gx0):
                groups[-1] = [gx0, max(gx1, x1), ks + [k]]
                continue
        groups.append([x0, x1, [k]])
    out = []
    for x0, x1, ks in groups:
        sel = np.isin(labels, ks)
        out.append(Piece(x0, x1, np.where(sel, m, 0).astype(np.uint8)))
    return out


def align(pieces: list[Piece], text: str, xh: float):
    """Assign consecutive letters to each piece (a piece may hold 1-6 letters,
    a letter may be split over up to 2 pieces). Returns [(letters, [pieces])] or None."""
    m, k = len(pieces), len(text)
    if m == 0 or k == 0:
        return None
    total = pieces[-1].x1 - pieces[0].x0
    unit = total / sum(letter_width(c) for c in text)       # px per x-height-width
    NEG = -1e18
    best = [[NEG] * (k + 1) for _ in range(m + 1)]
    back = [[None] * (k + 1) for _ in range(m + 1)]
    best[0][0] = 0.0
    for i in range(m):
        for j in range(k):
            if best[i][j] == NEG:
                continue
            for np_ in (1, 2):                                  # pieces in this group
                if i + np_ > m:
                    break
                width = pieces[i + np_ - 1].x1 - pieces[i].x0
                for nl in range(1, 7):                          # letters in this group
                    if j + nl > k or (np_ == 2 and nl > 1):
                        break
                    expected = sum(letter_width(c) for c in text[j:j + nl]) * unit
                    r = math.log(max(width, 1) / expected)
                    score = (best[i][j] - r * r - (0.3 if np_ == 2 else 0)
                             - shape_penalty(text[j:j + nl], pieces[i:i + np_]))
                    if score > best[i + np_][j + nl]:
                        best[i + np_][j + nl] = score
                        back[i + np_][j + nl] = (i, j, np_, nl)
    if best[m][k] == NEG:
        return None
    groups, i, j = [], m, k
    while i > 0:
        pi, pj, np_, nl = back[i][j]
        groups.append((text[pj:pj + nl], pieces[pi:pi + np_]))
        i, j = pi, pj
    groups.reverse()
    # reject words where any group is far from its expected width
    for letters, ps in groups:
        width = ps[-1].x1 - ps[0].x0
        expected = sum(letter_width(c) for c in letters) * unit
        if not 0.6 < width / expected < 1.65:
            return None
    return groups


class ChunkBank:
    def __init__(self, words: dict[str, list[Glyph]], max_len: int = 6):
        self.chunks: dict[str, list[Glyph]] = {}
        self.gaps: list[float] = []            # natural gap between pieces, in x-heights
        self.aligned = 0
        for text, glyphs in words.items():
            for g in glyphs:
                self._add_word(text, g, max_len)
        self.gap = float(np.median(self.gaps)) if self.gaps else 0.12
        self._filter()

    def _filter(self):
        """drop pieces whose width doesn't fit your average letter width (usually a
        letter cut off or one too many)"""
        ratios = []
        for text, gs in self.chunks.items():
            exp = sum(letter_width(c) for c in text)
            ratios += [g.mask.width / g.xh / exp for g in gs]
        if not ratios:
            return
        unit = float(np.median(ratios))
        kept = {}
        for text, gs in self.chunks.items():
            exp = sum(letter_width(c) for c in text) * unit
            ok = [g for g in gs if 0.78 < g.mask.width / g.xh / exp < 1.35]
            if ok:
                kept[text] = ok
        kept = {t: v for t, v in ((t, self._agree(t, gs)) for t, gs in kept.items()) if v}
        self.dropped = sum(len(v) for v in self.chunks.values()) - sum(len(v) for v in kept.values())
        self.chunks = kept

    @staticmethod
    def _shape(g: Glyph, n_letters: int):
        im = g.mask.resize((12 * n_letters, 36), Image.BILINEAR)
        return np.asarray(im, dtype=np.float32) / 255.0

    def _agree(self, text: str, gs: list[Glyph]) -> list[Glyph]:
        """keep samples that look like the other samples of the same piece.
        Short pieces with a single sample can't be checked, so they are not trusted."""
        if len(gs) == 1:
            return gs if len(text) >= 4 else []
        feats = [self._shape(g, len(text)) for g in gs]
        med = np.median(np.stack(feats), axis=0)
        dist = np.array([np.abs(f - med).mean() for f in feats])
        widths = np.array([g.mask.width / g.xh for g in gs])
        mw = np.median(widths)
        limit = max(np.median(dist) * 1.6, 0.05)
        ok = [g for g, d, w in zip(gs, dist, widths) if d <= limit and abs(w / mw - 1) < 0.3]
        if len(gs) == 2:
            # two samples: fine for long pieces if they agree; short pieces need 3+
            if len(text) >= 4 and len(ok) == 2:
                return ok
            return gs if len(text) >= 5 else []
        if len(text) == 1:                           # single letters: no wide impostors ("is" as "s")
            ok = [g for g in ok if g.mask.width / g.xh < mw * 1.25]
        return ok

    def _add_word(self, text, g: Glyph, max_len):
        ps = pieces_of(g.mask)
        mark_shape(ps, g.baseline, g.xh)
        groups = align(ps, text, g.xh)
        if not groups:
            return
        self.aligned += 1
        for a, b in zip(ps, ps[1:]):
            self.gaps.append(max(b.x0 - a.x1, 0) / g.xh)
        # every run of neighbouring groups is a chunk: "t", "he", "the" ...
        for s in range(len(groups)):
            letters, pieces = "", []
            for e in range(s, len(groups)):
                letters += groups[e][0]
                pieces += groups[e][1]
                if len(letters) > max_len or not letters.isalnum():
                    break                                   # no punctuation inside chunks
                x0, x1 = pieces[0].x0, pieces[-1].x1
                mask = np.zeros_like(pieces[0].mask)
                for p in pieces:
                    mask = np.maximum(mask, p.mask)
                crop = Image.fromarray(mask[:, max(x0 - 2, 0):x1 + 3])
                self.chunks.setdefault(letters, []).append(Glyph(crop, g.baseline, g.xh))

    def get(self, s: str):
        return self.chunks.get(s)

    def split(self, word: str, rng, max_len: int = 6):
        """cover a word with the longest chunks available; returns [(text, glyph or None)]
        None means: no natural chunk for this single character"""
        n = len(word)
        # fewest pieces, preferring long chunks; small randomness for variety
        best = [math.inf] * (n + 1)
        back = [None] * (n + 1)
        best[0] = 0
        for i in range(n):
            if best[i] == math.inf:
                continue
            for L in range(1, min(max_len, n - i) + 1):
                s = word[i:i + L]
                cost = 1.0 + rng.random() * 0.3 if s in self.chunks else (3.0 if L == 1 else math.inf)
                if best[i] + cost < best[i + L]:
                    best[i + L] = best[i] + cost
                    back[i + L] = (i, s)
        out, i = [], n
        while i > 0:
            j, s = back[i]
            found = self.chunks.get(s)
            out.append((s, rng.choice(found) if found else None))
            i = j
        out.reverse()
        return out

    def stats(self):
        return {"aligned_words": self.aligned, "chunk_types": len(self.chunks),
                "dropped": getattr(self, "dropped", 0),
                "single_letters": sum(1 for c in self.chunks if len(c) == 1)}

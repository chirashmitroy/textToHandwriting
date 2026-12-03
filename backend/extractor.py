"""
Sample sheet extractor.

Reads a photo or scan of a filled sample sheet, finds the 4 corner markers,
straightens the page, cuts out every box and saves the handwriting inside it to
    handwriting/glyphs/U+XXXX/p<page>_<variant>.png
Re-scanning the same page overwrites that page's letters, so you can redo a
page any time.

Command line:
    python -m backend.extractor photo1.jpg photo2.jpg ...
"""
import json
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image

from .glyphs import GLYPH_DIR, code_folder
from . import sentence_sheet as copy_sheet
from .template import (MARKER, MARKER_MARGIN, PAGE_H, PAGE_W, ARUCO_DICT,
                       num_pages, page_cells)

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "handwriting" / "samples"

EDGE = 7              # px ignored at box edges (printed borders)
MIN_INK_PIXELS = 20   # less ink than this = empty box
MIN_SPECK = 8         # smaller dirt specks are removed


class ExtractError(Exception):
    pass


def _detect(gray):
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(ARUCO_DICT),
                                       cv2.aruco.DetectorParameters())
    corners, ids, _ = detector.detectMarkers(gray)
    if ids is None:
        return {}
    return {int(i): c.reshape(4, 2) for i, c in zip(ids.ravel(), corners)}


def _spots():
    m, s = MARKER_MARGIN, MARKER
    return [(m, m), (PAGE_W - m - s, m), (PAGE_W - m - s, PAGE_H - m - s), (m, PAGE_H - m - s)]


def straighten(image_bgr):
    """returns (kind, page index, set name, straightened colour page)
    kind is "letters" or "copy"; set name is "A", "B", ... for copy sheets"""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    found = _detect(gray)
    if len(found) < 3:
        # small or blurry photos: try again on an enlarged copy
        big = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        more = {k: v / 2 for k, v in _detect(big).items()}
        if len(more) > len(found):
            found = more

    groups = {}
    for mid in found:
        groups.setdefault(mid // 4, []).append(mid)
    if not groups:
        raise ExtractError("No corner markers found. Make sure all 4 black corner squares are in the photo.")
    group, ids = max(groups.items(), key=lambda kv: len(kv[1]))
    if group < num_pages():
        kind, page, set_ = "letters", group, None
    elif copy_sheet.find_page(group):
        kind = "copy"
        set_, page = copy_sheet.find_page(group)
    else:
        raise ExtractError("These markers don't belong to the sample sheets.")
    if len(ids) < 3:
        raise ExtractError(f"Only {len(ids)} of 4 corner markers visible. Include the whole page in the photo.")

    src, dst = [], []
    spots = _spots()
    for mid in ids:
        x, y = spots[mid % 4]
        src.extend(found[mid])
        dst.extend([(x, y), (x + MARKER, y), (x + MARKER, y + MARKER), (x, y + MARKER)])
    H, _ = cv2.findHomography(np.float32(src), np.float32(dst), cv2.RANSAC, 8.0)
    color = cv2.warpPerspective(image_bgr, H, (PAGE_W, PAGE_H), flags=cv2.INTER_CUBIC,
                                borderValue=(255, 255, 255))
    return kind, page, set_, color


def ink_map(color):
    """0..255 ink strength, with shadows / uneven lighting removed"""
    gray = cv2.cvtColor(color, cv2.COLOR_BGR2GRAY).astype(np.float32)
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    background = cv2.GaussianBlur(background, (0, 0), 15)
    darkness = 1.0 - np.clip(gray / np.maximum(background, 1), 0, 1)    # 0 = paper
    # printed guides are light; real pen strokes are much darker
    ink = np.clip((darkness - 0.28) / 0.30, 0, 1)
    return (ink * 255).astype(np.uint8)


def clean_cell(mask):
    m = mask.copy()
    m[:EDGE, :] = 0
    m[-EDGE:, :] = 0
    m[:, :EDGE] = 0
    m[:, -EDGE:] = 0
    n, labels, stats, _ = cv2.connectedComponentsWithStats((m > 60).astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= MIN_SPECK
    m[~keep[labels]] = 0
    return m


def extract_letters(color, page, out_dir=GLYPH_DIR):
    ink = ink_map(color)
    saved, empty = [], []
    for cell in page_cells(page):
        x0, y0, x1, y1 = cell["box"]
        m = clean_cell(ink[y0:y1, x0:x1])
        folder = Path(out_dir) / code_folder(cell["char"])
        target = folder / f"p{page + 1}_{cell['variant']}.png"
        if int((m > 60).sum()) < MIN_INK_PIXELS:
            empty.append(cell["char"])
            target.unlink(missing_ok=True)
            continue
        cols = np.where(m.max(axis=0) > 60)[0]
        m = m[:, max(cols[0] - 2, 0):cols[-1] + 3]            # trim sides, keep full height
        folder.mkdir(parents=True, exist_ok=True)
        Image.fromarray(m).save(target)
        saved.append(cell["char"])

    all_chars = [c["char"] for c in page_cells(page)]
    missing = sorted({c for c in all_chars if c not in saved})
    return {"kind": "letters", "page": page + 1, "saved": len(saved),
            "characters": len(set(saved)), "missing": "".join(missing)}


# ---------- copy sheet: whole words ----------
WORD_DIR = ROOT / "handwriting" / "words"
CROP_ABOVE, CROP_BELOW = 150, 110       # word image extends this far around the line
DESCENDERS = set("gjpqyQ,;()")


PUNCT = set(".,;:!?")


def _tokens(text):
    """words, with trailing punctuation as separate tokens that may be attached or apart:
    "However, this" -> [("However", False), (",", True), ("this", False)]"""
    out = []
    for w in text.split():
        core = w.rstrip("".join(PUNCT))
        if core:
            out.append((core, False))
        for ch in w[len(core):]:
            out.append((ch, True))
    return out


def _runs(occupied_cols):
    cols = np.where(occupied_cols)[0]
    if len(cols) == 0:
        return None, None
    br = np.where(np.diff(cols) > 1)[0]
    return np.r_[cols[0], cols[br + 1]], np.r_[cols[br], cols[-1]]


def _split_line(occupied_cols, text):
    """Split one written line into its words.
    Chooses word breaks that are wide gaps AND give each word a width that fits its
    number of letters. Punctuation may be written attached or with a gap.
    returns [(word_text, x_start, x_end), ...] or None if no good split exists"""
    starts, ends = _runs(occupied_cols)
    tokens = _tokens(text)
    if starts is None or not tokens:
        return None
    m, k = len(starts), len(tokens)
    gaps = starts[1:] - ends[:-1]                               # gap after run i = gaps[i]
    size = lambda t: 0.6 if t[1] else len(t[0])                 # letters per token
    per_char = (ends[-1] - starts[0]) / (sum(size(t) for t in tokens) + 0.8 * (k - 1))
    med_gap = max(float(np.median(gaps)) if len(gaps) else 1.0, 1.0)

    NEG = -1e18
    # best[i][j]: runs[:i] used for tokens[:j]; each step = one written group
    best = [[NEG] * (k + 1) for _ in range(m + 1)]
    back = [[None] * (k + 1) for _ in range(m + 1)]
    best[0][0] = 0.0
    for i in range(m):
        for j in range(k):
            if best[i][j] == NEG:
                continue
            # a group is token j, optionally with the punctuation tokens right after it
            for take in range(1, k - j + 1):
                if take > 1 and not tokens[j + take - 1][1]:
                    break
                if tokens[j][1] and take > 1:
                    break
                expected = sum(size(t) for t in tokens[j:j + take]) * per_char
                for i2 in range(i + 1, m + 1):
                    width = ends[i2 - 1] - starts[i]
                    ratio = width / max(expected, 1)
                    if ratio > 4:
                        break
                    score = best[i][j] - 2.0 * np.log(max(ratio, 0.05)) ** 2
                    if i2 < m:
                        score += np.log(gaps[i2 - 1] / med_gap)       # reward breaking at wide gaps
                    if score > best[i2][j + take]:
                        best[i2][j + take] = score
                        back[i2][j + take] = (i, j, take)
    if best[m][k] == NEG:
        return None

    groups, i, j = [], m, k
    while i > 0:
        pi, pj, take = back[i][j]
        groups.append(("".join(t[0] for t in tokens[pj:pj + take]), pi, i, tokens[pj][1]))
        i, j = pi, pj
    groups.reverse()

    out = []
    for text_, a, b, is_punct in groups:
        width = ends[b - 1] - starts[a]
        expected = max(len(text_) if not is_punct else 0.6, 0.6) * per_char
        if not is_punct and not 0.35 < width / expected < 2.8:
            return None                                          # doesn't fit: probably misread
        if a > 0 and gaps[a - 1] < 3:
            return None                                          # "break" inside touching ink
        out.append((text_, starts[a], ends[b - 1], is_punct))
    return out


def _corrections():
    f = ROOT / "handwriting" / "copy_corrections.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _page_key(page, set_):
    """file/correction name of a copy-sheet page: "1".."4" for set A, "B1".. for others"""
    return str(page + 1) if set_ == "A" else f"{set_}{page + 1}"


def extract_words(color, page, set_="A", out_dir=WORD_DIR):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    key = _page_key(page, set_)
    prefix = f"p{key}_" if set_ == "A" else f"{key}_"
    for old in out_dir.glob(f"{prefix}*.png"):
        old.unlink()

    ink = ink_map(color)
    ink[:, :copy_sheet.LEFT - 60] = 0                  # page edges / shadows are not writing
    ink[:, copy_sheet.RIGHT + 60:] = 0
    binary = (ink > 60).astype(np.uint8)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(binary, 8)
    rows = copy_sheet.page_rows(page, set_)

    # each ink blob belongs to the line whose writing band contains its centre
    owner = np.full(n, -1)
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_AREA] < MIN_SPECK:
            continue
        cy = cents[k][1]
        for r in rows:
            if r["rule"] - copy_sheet.ABOVE <= cy <= r["rule"] + 40:
                owner[k] = r["index"]
                break

    records, skipped = [], []
    fixes = _corrections().get(key, {})
    for r in rows:
        blobs = np.where(owner == r["index"])[0]
        if len(blobs) == 0:
            continue                                   # line left empty
        top, bottom = r["rule"] - CROP_ABOVE, r["rule"] + CROP_BELOW
        mine = np.isin(labels[top:bottom], blobs)
        strength = np.where(mine, ink[top:bottom], 0).astype(np.uint8)
        text = fixes.get(str(r["index"] + 1), r["text"])
        parts = _split_line(mine.any(axis=0), text)
        if parts is None:
            skipped.append(r["index"] + 1)
            continue
        crops = [(w, strength[:, max(s - 3, 0):e + 4], p) for w, s, e, p in parts]
        # where does this line's writing really sit? (bottom of words without g, j, p, q, y)
        bottoms = {}
        for j, (w, c, p) in enumerate(crops):
            inked = np.where(c.max(axis=1) > 60)[0]
            if len(inked) and not p and not set(w) & DESCENDERS:
                bottoms[j] = int(inked[-1]) + 1
        offset = float(np.median([b - CROP_ABOVE for b in bottoms.values()])) if bottoms else 0.0
        for j, (w, c, p) in enumerate(crops):
            if p:
                continue                      # lone punctuation: letter sheet covers it
            name = f"{prefix}l{r['index'] + 1}_w{j + 1}.png"
            Image.fromarray(c).save(out_dir / name)
            # every word gets the line's baseline: robust to tails like f, "of", g
            records.append({"text": w, "file": name, "baseline": CROP_ABOVE + offset})

    (out_dir / f"page{key}.json").write_text(
        json.dumps({"page": key, "words": records}, indent=1), encoding="utf-8")
    return {"kind": "copy", "set": set_, "page": page + 1, "saved": len(records),
            "skipped_lines": skipped}


def extract_image(path):
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ExtractError(f"Can't read {Path(path).name} as an image.")
    kind, page, set_, color = straighten(img)
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    tag = kind if kind == "letters" else f"copy{set_}"
    cv2.imwrite(str(SAMPLE_DIR / f"{tag}_page{page + 1}_straightened.jpg"), color)
    return extract_letters(color, page) if kind == "letters" else extract_words(color, page, set_)


def describe(r):
    if r["kind"] == "letters":
        return (f"letter sheet page {r['page']}: {r['saved']} letters saved"
                + (f" (empty: {r['missing']})" if r["missing"] else ""))
    name = "copy sheet" if r["set"] == "A" else f"copy sheet {r['set']}"
    msg = f"{name} page {r['page']}: {r['saved']} words saved"
    if r["skipped_lines"]:
        msg += f" (couldn't split line {', '.join(map(str, r['skipped_lines']))}; rewrite with clearer word gaps)"
    return msg


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python -m backend.extractor photo1.jpg [photo2.jpg ...]")
        sys.exit(1)
    for p in sys.argv[1:]:
        try:
            print(f"{Path(p).name}: {describe(extract_image(p))}")
        except ExtractError as e:
            print(f"{Path(p).name}: {e}")

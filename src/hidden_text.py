"""Find resume text a reader cannot see, so it is neither scored nor sent to the model.

Keyword stuffing hides text from people but not from text extraction: white text on a
white page, text a point or two high, text in the PDF "invisible" render mode, text
placed off the page, and in DOCX, runs marked hidden or coloured like their background.

Detection is deliberately conservative. Text counts as hidden only when the evidence is
clear: white text on a dark sidebar is visible, so colour is compared with whatever was
drawn behind the text (the page, or a filled shape), and where an image or a shading
could be behind it the colour test is skipped. Anything this module cannot interpret is
treated as visible, and if a page cannot be analysed at all it is extracted as before.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, Optional

from pypdf import PageObject, PdfReader
from pypdf.generic import ContentStream, DecodedStreamObject, NameObject

from src.colour import RGB, contrast_ratio, hex_to_rgb

_logger = logging.getLogger(__name__)

# Text drawn smaller than this, in points, is unreadable on a printed page.
MIN_VISIBLE_FONT_PT = 3.0
# WCAG contrast ratio under which text and background are indistinguishable.
# White on white is 1.0; #EEEEEE on white is about 1.16; #DDDDDD on white about 1.36.
MIN_VISIBLE_CONTRAST = 1.25
# How many hidden snippets to keep for the report.
MAX_HIDDEN_SNIPPETS = 12
MAX_SNIPPET_CHARS = 160

_TEXT_SHOW_OPS = {b"Tj", b"TJ", b"'", b'"'}
_PATH_OPS = {b"m", b"l", b"c", b"v", b"y", b"re", b"h"}
_FILL_OPS = {b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}
_END_PATH_OPS = {b"n", b"S", b"s"}

_WHITE: RGB = (1.0, 1.0, 1.0)


@dataclass
class ExtractedText:
    """Text a reader can see, and snippets of text they cannot."""

    text: str
    hidden: list[str] = field(default_factory=list)


def _mult(m: list[float], n: list[float]) -> list[float]:
    """Product of two PDF matrices [a b c d e f]."""
    return [
        m[0] * n[0] + m[1] * n[2],
        m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2],
        m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4],
        m[4] * n[1] + m[5] * n[3] + n[5],
    ]


def _apply(m: list[float], x: float, y: float) -> tuple[float, float]:
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _colour_from_operands(operands: list[Any]) -> Optional[RGB]:
    """An RGB colour from gray, RGB or CMYK operands, or None for anything else."""
    try:
        values = [float(v) for v in operands]
    except (TypeError, ValueError):
        return None  # a pattern name, not a colour
    if len(values) == 1:
        return (values[0], values[0], values[0])
    if len(values) == 3:
        return (values[0], values[1], values[2])
    if len(values) == 4:
        c, m, y, k = values
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return None


@dataclass
class _Region:
    """A filled area of the page: its bounding box and colour (None when unknown)."""

    x0: float
    y0: float
    x1: float
    y1: float
    colour: Optional[RGB]

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


@dataclass
class _State:
    ctm: list[float] = field(default_factory=lambda: [1.0, 0.0, 0.0, 1.0, 0.0, 0.0])
    fill: Optional[RGB] = (0.0, 0.0, 0.0)
    alpha: float = 1.0  # fill opacity, from an ExtGState's /ca
    soft_mask: bool = False  # an ExtGState /SMask makes the painted colour unknowable
    font_size: float = 0.0
    render_mode: int = 0
    leading: float = 0.0

    def copy(self) -> "_State":
        return _State(
            list(self.ctm),
            self.fill,
            self.alpha,
            self.soft_mask,
            self.font_size,
            self.render_mode,
            self.leading,
        )


def _blend(top: RGB, alpha: float, below: RGB) -> RGB:
    return tuple(alpha * t + (1 - alpha) * b for t, b in zip(top, below))  # type: ignore[return-value]


def ext_gstate_opacity(resources: Any) -> dict[str, tuple[float, bool]]:
    """Fill opacity and soft-mask presence of each named ExtGState in *resources*."""
    out: dict[str, tuple[float, bool]] = {}
    try:
        states = resources.get("/ExtGState") if resources is not None else None
        for name, value in (states.get_object() if states is not None else {}).items():
            gs = value.get_object()
            alpha = float(gs.get("/ca", 1.0))
            smask = gs.get("/SMask")
            out[str(name)] = (alpha, smask is not None and str(smask) != "/None")
    except Exception:
        _logger.warning("Could not read a PDF page's graphics states", exc_info=True)
    return out


def _bbox(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def classify_pdf_text_ops(
    operations: list[tuple[Any, bytes]],
    page_box: tuple,
    ext_gstates: Optional[dict[str, tuple[float, bool]]] = None,
) -> set[int]:
    """Indexes of the text-showing operations in *operations* that a reader cannot see.

    *page_box* is the visible area (x0, y0, x1, y1) and *ext_gstates* maps graphics-state
    names to (fill opacity, has soft mask), from ext_gstate_opacity(). Only the page's own
    content stream is interpreted; text inside form XObjects is never flagged.
    """
    ext_gstates = ext_gstates or {}
    hidden: set[int] = set()
    state = _State()
    stack: list[_State] = []
    tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    tlm = list(tm)
    regions: list[_Region] = []
    path_points: list[tuple[float, float]] = []
    colour_reliable = True
    bx0, by0, bx1, by1 = (float(v) for v in page_box)

    def background_at(x: float, y: float) -> Optional[RGB]:
        for region in reversed(regions):
            if region.contains(x, y):
                return region.colour
        return _WHITE

    for index, (operands, op) in enumerate(operations):
        if op == b"q":
            stack.append(state.copy())
        elif op == b"Q":
            if stack:
                state = stack.pop()
        elif op == b"cm" and len(operands) == 6:
            state.ctm = _mult([float(v) for v in operands], state.ctm)
        elif op in (b"g", b"rg", b"k", b"sc", b"scn"):
            state.fill = _colour_from_operands(list(operands))
        elif op == b"cs":
            state.fill = None if str(operands[0]) == "/Pattern" else (0.0, 0.0, 0.0)
        elif op in _PATH_OPS:
            values = [float(v) for v in operands] if op != b"h" else []
            if op == b"re" and len(values) == 4:
                x, y, w, h = values
                for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
                    path_points.append(_apply(state.ctm, px, py))
            else:
                for px, py in zip(values[0::2], values[1::2]):
                    path_points.append(_apply(state.ctm, px, py))
        elif op == b"gs" and operands:
            state.alpha, state.soft_mask = ext_gstates.get(str(operands[0]), (1.0, False))
        elif op in _FILL_OPS:
            if path_points:
                x0, y0, x1, y1 = _bbox(path_points)
                colour = None if state.soft_mask else state.fill
                if colour is not None and state.alpha < 1.0:
                    below = background_at((x0 + x1) / 2, (y0 + y1) / 2)
                    colour = _blend(colour, state.alpha, below) if below is not None else None
                regions.append(_Region(x0, y0, x1, y1, colour=colour))
            path_points = []
        elif op in _END_PATH_OPS:
            path_points = []
        elif op in (b"Do", b"INLINE IMAGE"):
            # An image or form could sit behind later text: its colour is unknown.
            corners = [_apply(state.ctm, px, py) for px, py in ((0, 0), (1, 0), (0, 1), (1, 1))]
            regions.append(_Region(*_bbox(corners), colour=None))
        elif op == b"sh":
            colour_reliable = False  # a shading paints an area this does not track
        elif op == b"BT":
            tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            tlm = list(tm)
        elif op == b"Tf" and len(operands) == 2:
            state.font_size = float(operands[1])
        elif op == b"Tr" and operands:
            state.render_mode = int(operands[0])
        elif op == b"TL" and operands:
            state.leading = float(operands[0])
        elif op == b"Tm" and len(operands) == 6:
            tm = [float(v) for v in operands]
            tlm = list(tm)
        elif op in (b"Td", b"TD") and len(operands) == 2:
            tx, ty = float(operands[0]), float(operands[1])
            if op == b"TD":
                state.leading = -ty
            tlm = _mult([1.0, 0.0, 0.0, 1.0, tx, ty], tlm)
            tm = list(tlm)
        elif op == b"T*":
            tlm = _mult([1.0, 0.0, 0.0, 1.0, 0.0, -state.leading], tlm)
            tm = list(tlm)
        elif op in _TEXT_SHOW_OPS:
            if op in (b"'", b'"'):
                tlm = _mult([1.0, 0.0, 0.0, 1.0, 0.0, -state.leading], tlm)
                tm = list(tlm)
            trm = _mult(tm, state.ctm)
            x, y = trm[4], trm[5]
            size = abs(state.font_size) * math.hypot(trm[2], trm[3])
            if state.render_mode in (3, 7) or (state.alpha <= 0.0 and not state.soft_mask):
                hidden.add(index)
            elif 0 < size < MIN_VISIBLE_FONT_PT:
                hidden.add(index)
            elif not (bx0 - size <= x <= bx1 and by0 - size <= y <= by1):
                hidden.add(index)  # placed off the page
            elif (
                colour_reliable
                and not state.soft_mask
                and state.render_mode in (0, 2, 4, 6)
                and state.fill is not None
            ):
                # Sample a little above the baseline, inside the glyphs.
                background = background_at(x, y + 0.3 * size)
                if background is not None:
                    seen = _blend(state.fill, state.alpha, background)
                    if contrast_ratio(seen, background) < MIN_VISIBLE_CONTRAST:
                        hidden.add(index)
    return hidden


def _page_copy_with(page: PageObject, reader: PdfReader, operations: list) -> PageObject:
    """A detached copy of *page* whose content is *operations*."""
    copy = PageObject(pdf=reader)
    for key, value in page.items():
        if key != "/Contents":
            copy[NameObject(key)] = value
    # Hand over bytes, not parsed operations: pypdf re-parses them keeping text operands
    # as raw glyph codes, which it needs to map through each font's ToUnicode table.
    serialised = ContentStream(None, reader)
    serialised.operations = operations
    content = DecodedStreamObject()
    content.set_data(serialised.get_data())
    copy[NameObject("/Contents")] = content
    return copy


def _snippets(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if line:
            out.append(line[:MAX_SNIPPET_CHARS])
    return out


def split_pdf_page(page: PageObject, reader: PdfReader) -> ExtractedText:
    """Visible text of *page*, and the text hidden on it."""
    try:
        content = page.get_contents()
        operations = list(content.operations) if content is not None else []
        box = page.cropbox if page.get("/CropBox") is not None else page.mediabox
        hidden_ops = classify_pdf_text_ops(
            operations,
            (box.left, box.bottom, box.right, box.top),
            ext_gstate_opacity(page.get("/Resources")),
        )
    except Exception:  # a malformed or unusual page: fall back to plain extraction
        _logger.warning("Hidden-text check skipped for a PDF page", exc_info=True)
        hidden_ops = set()
    if not hidden_ops:
        return ExtractedText(page.extract_text() or "")
    visible_ops = [op for i, op in enumerate(operations) if i not in hidden_ops]
    hidden_only = [
        op for i, op in enumerate(operations) if op[1] not in _TEXT_SHOW_OPS or i in hidden_ops
    ]
    visible = _page_copy_with(page, reader, visible_ops).extract_text() or ""
    hidden = _page_copy_with(page, reader, hidden_only).extract_text() or ""
    return ExtractedText(visible, _snippets(hidden))


# ── DOCX ─────────────────────────────────────────────────────────────────────

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HIGHLIGHT = {
    "white": "FFFFFF", "lightGray": "C0C0C0", "darkGray": "808080", "black": "000000",
    "yellow": "FFFF00", "green": "00FF00", "cyan": "00FFFF", "magenta": "FF00FF",
    "blue": "0000FF", "red": "FF0000", "darkBlue": "000080", "darkCyan": "008080",
    "darkGreen": "008000", "darkMagenta": "800080", "darkRed": "800000", "darkYellow": "808000",
}  # fmt: skip


def _docx_colour(value: Optional[str]) -> Optional[RGB]:
    return None if (value or "").lower() == "auto" else hex_to_rgb(value)


def _rpr_values(rpr) -> dict[str, Any]:
    """Hidden-text properties set directly on a run-properties element."""
    found: dict[str, Any] = {}
    if rpr is None:
        return found
    for tag in ("vanish", "specVanish"):
        el = rpr.find(f"{_W}{tag}")
        if el is not None:
            found["vanish"] = el.get(f"{_W}val", "true") not in ("0", "false", "off")
    color = rpr.find(f"{_W}color")
    if color is not None:
        found["color"] = color.get(f"{_W}val")
    size = rpr.find(f"{_W}sz")
    if size is not None and size.get(f"{_W}val", "").isdigit():
        found["half_points"] = int(size.get(f"{_W}val"))
    shd = rpr.find(f"{_W}shd")
    if shd is not None and shd.get(f"{_W}fill") not in (None, "auto"):
        found["background"] = shd.get(f"{_W}fill")
    highlight = rpr.find(f"{_W}highlight")
    if highlight is not None and highlight.get(f"{_W}val") in _HIGHLIGHT:
        found["background"] = _HIGHLIGHT[highlight.get(f"{_W}val")]
    return found


def _style_rpr_chain(style) -> list[dict[str, Any]]:
    """Run properties from *style* and the styles it is based on, nearest first."""
    chain = []
    seen = 0
    while style is not None and seen < 10:
        chain.append(_rpr_values(style.element.find(f"{_W}rPr")))
        style = style.base_style
        seen += 1
    return chain


def _paragraph_background(paragraph_el) -> Optional[str]:
    """Fill colour behind a paragraph: its own shading, else its table cell's."""
    ppr = paragraph_el.find(f"{_W}pPr")
    shd = ppr.find(f"{_W}shd") if ppr is not None else None
    if shd is not None and shd.get(f"{_W}fill") not in (None, "auto"):
        return shd.get(f"{_W}fill")
    parent = paragraph_el.getparent()
    while parent is not None:
        if parent.tag == f"{_W}tc":
            tcpr = parent.find(f"{_W}tcPr")
            shd = tcpr.find(f"{_W}shd") if tcpr is not None else None
            if shd is not None and shd.get(f"{_W}fill") not in (None, "auto"):
                return shd.get(f"{_W}fill")
            return None
        parent = parent.getparent()
    return None


def _run_text(run_el) -> str:
    parts = []
    for child in run_el.iter():
        if child.tag == f"{_W}t" and child.text:
            parts.append(child.text)
        elif child.tag == f"{_W}tab":
            parts.append("\t")
        elif child.tag in (f"{_W}br", f"{_W}cr"):
            parts.append("\n")
    return "".join(parts)


def _belongs_to(run_el, paragraph_el) -> bool:
    """Whether the nearest paragraph around *run_el* is *paragraph_el*."""
    parent = run_el.getparent()
    while parent is not None and parent.tag != f"{_W}p":
        parent = parent.getparent()
    return parent is paragraph_el


def split_docx_paragraph(paragraph, document_background: Optional[str] = None) -> ExtractedText:
    """Visible text of a python-docx paragraph, and the text hidden in it."""
    para_style_chain = _style_rpr_chain(getattr(paragraph, "style", None))
    para_background = _paragraph_background(paragraph._p) or document_background
    styles = getattr(getattr(paragraph, "part", None), "styles", None)
    visible: list[str] = []
    hidden: list[str] = []
    for run_el in paragraph._p.iter(f"{_W}r"):
        if not _belongs_to(run_el, paragraph._p):
            continue  # a run in a text box nested inside this paragraph
        text = _run_text(run_el)
        if not text:
            continue
        rpr = run_el.find(f"{_W}rPr")
        chain = [_rpr_values(rpr)]
        rstyle = rpr.find(f"{_W}rStyle") if rpr is not None else None
        if rstyle is not None and styles is not None:
            # get_by_id falls back to the default character style for an unknown id.
            chain += _style_rpr_chain(styles.get_by_id(rstyle.get(f"{_W}val"), 2))
        chain += para_style_chain

        def prop(name: str) -> Any:
            return next((props[name] for props in chain if name in props), None)

        colour = _docx_colour(prop("color"))
        background = _docx_colour(prop("background") or para_background) or _WHITE
        half_points = prop("half_points")
        is_hidden = bool(prop("vanish"))
        if half_points is not None and 0 < half_points < MIN_VISIBLE_FONT_PT * 2:
            is_hidden = True
        if colour is not None and contrast_ratio(colour, background) < MIN_VISIBLE_CONTRAST:
            is_hidden = True
        (hidden if is_hidden else visible).append(text)
    return ExtractedText("".join(visible), _snippets("".join(hidden)))


def document_background(document) -> Optional[str]:
    """The page colour a DOCX sets with w:background, if any."""
    background = document.element.find(f"{_W}background")
    return background.get(f"{_W}color") if background is not None else None


def merge_hidden(*groups: list[str]) -> list[str]:
    """Unique snippets from *groups*, in order, capped for the report."""
    out: list[str] = []
    for group in groups:
        for snippet in group:
            if snippet not in out:
                out.append(snippet)
            if len(out) >= MAX_HIDDEN_SNIPPETS:
                return out
    return out

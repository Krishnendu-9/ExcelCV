"""Text a reader cannot see is found, kept out of the scored text, and flagged.

Each hiding trick has a test, and so does each look-alike that must stay visible:
white text on a dark sidebar, on a photo, or on a shaded table cell.
"""

import re
import unittest
from io import BytesIO

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from src.colour import contrast_ratio, hex_to_rgb, readable_on
from src.pdf_utils import extract_cv, extract_cv_text
from src.ui.common import report_issue_counts
from src.ui.cv_builder_html import _build_preview_source, generate_cv_html


class _Upload(BytesIO):
    def __init__(self, raw: bytes, name: str) -> None:
        super().__init__(raw)
        self.name = name
        self.size = len(raw)

    def getvalue(self) -> bytes:
        return super().getvalue()


def _pdf(draw) -> _Upload:
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=(595, 842))
    c.setFont("Helvetica", 11)
    c.setFillColorRGB(0, 0, 0)
    c.drawString(72, 760, "Visible experience line")
    draw(c)
    c.save()
    return _Upload(buffer.getvalue(), "resume.pdf")


def _invisible(c) -> None:
    text = c.beginText()
    text.setTextRenderMode(3)
    text.setTextOrigin(72, 700)
    text.textLine("invisible words")
    c.drawText(text)


def _transparent(c) -> None:
    c.setFillAlpha(0)
    c.drawString(72, 700, "transparent words")


def _mid_line(c) -> None:
    text = c.beginText()
    text.setTextOrigin(72, 700)
    text.setFillColorRGB(0, 0, 0)
    text.textOut("Python developer ")
    text.setFillColorRGB(1, 1, 1)
    text.textOut("kubernetes aws ")
    text.setFillColorRGB(0, 0, 0)
    text.textOut("with five years")
    c.drawText(text)


class PdfHiddenTextTests(unittest.TestCase):
    HIDDEN = {
        "white on white": (
            lambda c: (c.setFillColorRGB(1, 1, 1), c.drawString(72, 700, "kubernetes terraform")),
            "kubernetes terraform",
        ),
        "one point": (
            lambda c: (c.setFont("Helvetica", 1), c.drawString(72, 700, "tiny stuffing")),
            "tiny stuffing",
        ),
        "invisible render mode": (_invisible, "invisible words"),
        "fully transparent": (_transparent, "transparent words"),
        "near-white grey": (
            lambda c: (c.setFillColorRGB(0.97, 0.97, 0.97), c.drawString(72, 700, "faint words")),
            "faint words",
        ),
        "off the page": (lambda c: c.drawString(-900, 700, "offpage words"), "offpage words"),
        "white on a pale tint": (
            lambda c: (
                c.setFillColorRGB(0.05, 0.65, 0.91),
                c.setFillAlpha(0.1),
                c.rect(60, 680, 200, 40, fill=1, stroke=0),
                c.setFillAlpha(1),
                c.setFillColorRGB(1, 1, 1),
                c.drawString(72, 695, "white on pale"),
            ),
            "white on pale",
        ),
    }
    VISIBLE = {
        "white on a dark sidebar": lambda c: (
            c.setFillColorRGB(0.1, 0.2, 0.4),
            c.rect(60, 680, 200, 40, fill=1, stroke=0),
            c.setFillColorRGB(1, 1, 1),
            c.drawString(72, 695, "Sidebar name"),
        ),
        "white on a photo": lambda c: (
            c.drawImage(ImageReader(Image.new("RGB", (10, 10), (20, 30, 80))), 60, 680, 200, 40),
            c.setFillColorRGB(1, 1, 1),
            c.drawString(72, 695, "Name on photo"),
        ),
        "muted grey": lambda c: (
            c.setFillColorRGB(0.55, 0.55, 0.55),
            c.drawString(72, 700, "Muted dates 2020"),
        ),
        "brand colour on a 10% tint of itself": lambda c: (
            c.setFillColorRGB(0.05, 0.65, 0.91),
            c.setFillAlpha(0.1),
            c.rect(60, 680, 200, 40, fill=1, stroke=0),
            c.setFillAlpha(1),
            c.drawString(72, 695, "Tinted heading"),
        ),
    }

    def test_hidden_text_is_flagged_and_left_out(self) -> None:
        for name, (draw, words) in self.HIDDEN.items():
            with self.subTest(trick=name):
                result = extract_cv(_pdf(draw), "resume.pdf")
                self.assertEqual(result.hidden, [words])
                self.assertNotIn(words, result.text)
                self.assertIn("Visible experience line", result.text)

    def test_visible_look_alikes_are_not_flagged(self) -> None:
        for name, draw in self.VISIBLE.items():
            with self.subTest(case=name):
                upload = _pdf(draw)
                result = extract_cv(upload, "resume.pdf")
                self.assertEqual(result.hidden, [])
                plain = "\n".join(p.extract_text() for p in PdfReader(upload).pages)
                self.assertEqual(result.text, plain.strip())

    def test_words_around_hidden_text_stay_apart(self) -> None:
        result = extract_cv(_pdf(_mid_line), "resume.pdf")
        self.assertEqual(result.hidden, ["kubernetes aws"])
        self.assertIn("Python developer with five years", result.text)

    def test_extract_cv_text_returns_only_visible_text(self) -> None:
        draw = self.HIDDEN["white on white"][0]
        self.assertNotIn("kubernetes", extract_cv_text(_pdf(draw), "resume.pdf"))

    def test_a_resume_that_is_all_hidden_text_is_refused(self) -> None:
        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=(595, 842))
        c.setFillColorRGB(1, 1, 1)
        c.drawString(72, 760, "kubernetes terraform")
        c.save()
        with self.assertRaisesRegex(ValueError, "all hidden"):
            extract_cv(_Upload(buffer.getvalue(), "resume.pdf"), "resume.pdf")


def _docx(build) -> _Upload:
    document = Document()
    document.add_paragraph("Visible experience line")
    build(document)
    buffer = BytesIO()
    document.save(buffer)
    return _Upload(buffer.getvalue(), "resume.docx")


def _shade(element, fill: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    element.append(shd)


def _hidden_run(document) -> None:
    run = document.add_paragraph("Python ").add_run("kubernetes terraform")
    run.font.hidden = True


def _white_run(document) -> None:
    run = document.add_paragraph().add_run("kubernetes terraform")
    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)


def _tiny_run(document) -> None:
    run = document.add_paragraph().add_run("tiny stuffing")
    run.font.size = Pt(1)


def _hidden_style(document) -> None:
    style = document.styles.add_style("Stuffing", WD_STYLE_TYPE.CHARACTER)
    style.font.hidden = True
    document.add_paragraph().add_run("styled stuffing", style="Stuffing")


def _white_in_shaded_cell(document) -> None:
    cell = document.add_table(rows=1, cols=1).cell(0, 0)
    _shade(cell._tc.get_or_add_tcPr(), "1F2937")
    cell.paragraphs[0].add_run("Sidebar name").font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)


def _white_on_shaded_paragraph(document) -> None:
    paragraph = document.add_paragraph()
    _shade(paragraph._p.get_or_add_pPr(), "0B1220")
    paragraph.add_run("Banner title").font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)


class DocxHiddenTextTests(unittest.TestCase):
    def test_hidden_runs_are_flagged_and_left_out(self) -> None:
        cases = {
            "hidden run": (_hidden_run, "kubernetes terraform"),
            "white run": (_white_run, "kubernetes terraform"),
            "one point run": (_tiny_run, "tiny stuffing"),
            "hidden character style": (_hidden_style, "styled stuffing"),
        }
        for name, (build, words) in cases.items():
            with self.subTest(trick=name):
                result = extract_cv(_docx(build), "resume.docx")
                self.assertEqual(result.hidden, [words])
                self.assertNotIn(words, result.text)
                self.assertIn("Visible experience line", result.text)

    def test_hidden_run_leaves_the_rest_of_its_paragraph(self) -> None:
        result = extract_cv(_docx(_hidden_run), "resume.docx")
        self.assertIn("Python", result.text)

    def test_white_text_on_shading_is_visible(self) -> None:
        for name, build in {
            "shaded table cell": _white_in_shaded_cell,
            "shaded paragraph": _white_on_shaded_paragraph,
        }.items():
            with self.subTest(case=name):
                result = extract_cv(_docx(build), "resume.docx")
                self.assertEqual(result.hidden, [])


class BuilderContrastTests(unittest.TestCase):
    """ExcelCV's own exports must never read as hidden text."""

    def test_readable_on_reaches_the_large_text_minimum(self) -> None:
        for colour, background in (("#1a1a2e", "#111827"), ("#ffff66", "#ffffff")):
            with self.subTest(colour=colour, background=background):
                fixed = readable_on(colour, background)
                self.assertGreaterEqual(
                    contrast_ratio(hex_to_rgb(fixed), hex_to_rgb(background)), 3.0
                )

    def test_readable_colours_are_left_alone(self) -> None:
        self.assertEqual(readable_on("#1a1a2e", "#ffffff"), "#1a1a2e")

    def test_name_is_readable_in_every_template_and_mode(self) -> None:
        source = _build_preview_source({})
        for template in ("classic", "creative", "modern"):
            for dark in (False, True):
                with self.subTest(template=template, dark=dark):
                    html = generate_cv_html(source, template, preview_dark=dark)
                    colour = re.search(r"#cv-name \{[^}]*?color:(#[0-9a-fA-F]{6})", html)
                    self.assertIsNotNone(colour)
                    paper = "#111827" if dark else "#ffffff"
                    ratio = contrast_ratio(hex_to_rgb(colour.group(1)), hex_to_rgb(paper))
                    self.assertGreaterEqual(ratio, 3.0)


class HiddenTextIssueCountTests(unittest.TestCase):
    def test_hidden_text_counts_as_one_ats_issue(self) -> None:
        clean = report_issue_counts({"hidden_text": []})["ats_essentials"]
        flagged = report_issue_counts({"hidden_text": ["kubernetes"]})["ats_essentials"]
        self.assertEqual(flagged, clean + 1)


if __name__ == "__main__":
    unittest.main()

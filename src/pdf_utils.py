"""CV text extraction helpers used by upload and scoring flows."""

import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.config import MAX_FILE_BYTES
from src.hidden_text import (
    ExtractedText,
    document_background,
    merge_hidden,
    split_docx_paragraph,
    split_pdf_page,
)

_MIN_PARSE_TEXT_CHARS = 800

# Upload limits beyond the 2 MB file cap, because a small file can expand a lot:
# a resume has no business being longer than this many pages ...
MAX_PDF_PAGES = 10
# ... and a DOCX is a zip archive, so a 2 MB upload could inflate to gigabytes (a zip
# bomb). These caps are checked from the archive's directory, before anything is
# decompressed. Real resumes are far below both: typically under 2 MB and 40 entries.
MAX_DOCX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_DOCX_ENTRIES = 1000


def _check_upload_size(raw_bytes: bytes) -> None:
    if len(raw_bytes) > MAX_FILE_BYTES:
        raise ValueError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")


def check_docx_archive(raw_docx: bytes) -> None:
    """Reject a DOCX whose zip directory promises too much data or too many entries."""
    try:
        with zipfile.ZipFile(BytesIO(raw_docx)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise ValueError("This is not a valid DOCX file.") from exc
    if len(entries) > MAX_DOCX_ENTRIES:
        raise ValueError("This DOCX file has too many parts to be a resume.")
    total = sum(max(0, entry.file_size) for entry in entries)
    if total > MAX_DOCX_UNCOMPRESSED_BYTES:
        raise ValueError("This DOCX file expands to more data than a resume could hold.")


def _read_uploaded_bytes(uploaded_file) -> bytes:
    """Read all bytes from an upload-like object without leaving its cursor mid-stream."""
    if hasattr(uploaded_file, "getvalue"):
        data = uploaded_file.getvalue()
        if isinstance(data, (bytes, bytearray)):
            return bytes(data)
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)
    if hasattr(uploaded_file, "read"):
        data = uploaded_file.read()
        if isinstance(data, (bytes, bytearray)):
            return bytes(data)
    raise ValueError("Upload could not be read as bytes.")


def _is_contact_annotation_uri(uri: str) -> bool:
    """Return True when a PDF link annotation URI is useful for contact parsing."""
    value = str(uri or "").strip()
    if not value:
        return False
    lower = value.lower()
    return (
        lower.startswith("mailto:")
        or lower.startswith("tel:")
        or "linkedin.com/" in lower
        or "github.com/" in lower
    )


def _normalize_contact_annotation_uri(uri: str) -> str:
    """Normalize a contact URI into text-friendly form for downstream regex extraction."""
    value = str(uri or "").strip()
    if not value:
        return ""
    lower = value.lower()
    if lower.startswith("mailto:"):
        return value.split(":", 1)[1].strip()
    if lower.startswith("tel:"):
        return value.split(":", 1)[1].strip()
    return value


def _extract_pdf_contact_annotation_uris(reader: PdfReader) -> list[str]:
    """Extract contact URIs from PDF link annotations (mailto/tel/linkedin/github)."""
    found: list[str] = []
    for page in getattr(reader, "pages", []) or []:
        try:
            annots = page.get("/Annots")
        except Exception:
            annots = None
        if not annots:
            continue
        for annot_ref in annots:
            try:
                annot = annot_ref.get_object() if hasattr(annot_ref, "get_object") else annot_ref
                action = annot.get("/A") if hasattr(annot, "get") else None
                uri = action.get("/URI") if action and hasattr(action, "get") else None
                uri_text = str(uri or "").strip()
                if not _is_contact_annotation_uri(uri_text):
                    continue
                normalized = _normalize_contact_annotation_uri(uri_text)
                if normalized:
                    found.append(normalized)
            except Exception:
                continue  # a malformed annotation in an untrusted file: skip just that one
    # Stable de-duplication while preserving first-seen order.
    return list(dict.fromkeys(found))


def extract_pdf_text(uploaded_file) -> str:
    """Return the visible text of all PDF pages or raise on failure."""
    return extract_pdf(uploaded_file).text


def extract_pdf(uploaded_file) -> ExtractedText:
    """Visible text of all PDF pages, and text hidden in them; raises on failure."""
    try:
        raw_bytes = _read_uploaded_bytes(uploaded_file)
        if not raw_bytes:
            raise ValueError("PDF was empty.")
        _check_upload_size(raw_bytes)
        reader = PdfReader(BytesIO(raw_bytes))
        if getattr(reader, "is_encrypted", False):
            try:
                reader.decrypt("")
            except Exception:
                raise ValueError("PDF is password-protected.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError(
                f"This PDF has {len(reader.pages)} pages. Resumes are limited to "
                f"{MAX_PDF_PAGES} pages."
            )
        text_chunks = []
        hidden: list[str] = []
        for page in reader.pages:
            try:
                page_text = split_pdf_page(page, reader)
            except Exception:
                page_text = ExtractedText("")
            text_chunks.append(page_text.text)
            hidden = merge_hidden(hidden, page_text.hidden)
        combined = "\n".join(text_chunks).strip()
        contact_uri_hints = _extract_pdf_contact_annotation_uris(reader)
        if contact_uri_hints:
            combined = (combined + "\n" + "\n".join(contact_uri_hints)).strip()
        if not combined:
            if hidden:
                raise ValueError("This PDF's text is all hidden (white, tiny or invisible).")
            raise ValueError("PDF contained no extractable text (it may be a scanned image).")
        return ExtractedText(combined, hidden)
    except ValueError:
        raise
    except PdfReadError as exc:  # pragma: no cover - Streamlit UI path
        raise ValueError(f"Could not read this PDF ({exc}).") from exc
    except Exception as exc:  # pragma: no cover - Streamlit UI path
        raise ValueError(f"Could not read this PDF ({type(exc).__name__}: {exc}).") from exc


def extract_docx_text(uploaded_file) -> str:
    """Return the visible text of DOCX content or raise on failure."""
    return extract_docx(uploaded_file).text


def extract_docx(uploaded_file) -> ExtractedText:
    """Visible text of DOCX content, and text hidden in it; raises on failure."""
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - environment/config path
        raise ValueError("DOCX support is not installed. Please install python-docx.") from exc

    def _clean_line(text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").strip())

    def _add_line(buffer: list[str], seen: set[str], text: str) -> None:
        line = _clean_line(text)
        if line and line not in seen:
            seen.add(line)
            buffer.append(line)

    hidden: list[str] = []
    page_colour: str | None = None

    def _add_paragraph(buffer: list[str], seen: set[str], paragraph) -> None:
        nonlocal hidden
        try:
            split = split_docx_paragraph(paragraph, page_colour)
        except Exception:  # unusual run markup: keep the paragraph's plain text
            split = ExtractedText(getattr(paragraph, "text", ""))
        _add_line(buffer, seen, split.text)
        hidden = merge_hidden(hidden, split.hidden)

    def _collect_table_text(table, buffer: list[str], seen: set[str]) -> None:
        for row in getattr(table, "rows", []):
            for cell in getattr(row, "cells", []):
                for paragraph in getattr(cell, "paragraphs", []):
                    _add_paragraph(buffer, seen, paragraph)

    def _collect_docx_xml_text(raw_docx: bytes, buffer: list[str], seen: set[str]) -> None:
        """Fallback extractor for DOCX XML parts (captures w:t and drawing text a:t)."""
        try:
            with zipfile.ZipFile(BytesIO(raw_docx)) as archive:
                names = sorted(
                    name
                    for name in archive.namelist()
                    if name.startswith("word/") and name.endswith(".xml")
                )
                for name in names:
                    xml_bytes = archive.read(name)
                    try:
                        root = ET.fromstring(xml_bytes)
                    except ET.ParseError:
                        continue
                    for node in root.iter():
                        tag = str(node.tag)
                        # WordprocessingML text + DrawingML text (often used by text boxes/shapes).
                        if tag.endswith("}t") and node.text:
                            _add_line(buffer, seen, node.text)
        except zipfile.BadZipFile:
            return

    try:
        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)
        raw_docx = uploaded_file.read() if hasattr(uploaded_file, "read") else b""
        if not raw_docx:
            raise ValueError("DOCX contained no extractable text.")
        _check_upload_size(raw_docx)
        check_docx_archive(raw_docx)
        try:
            document = Document(BytesIO(raw_docx))
        except Exception:
            # Some valid DOCX variants may fail python-docx parsing; attempt raw XML extraction.
            xml_lines: list[str] = []
            xml_seen: set[str] = set()
            _collect_docx_xml_text(raw_docx, xml_lines, xml_seen)
            combined = "\n".join(xml_lines).strip()
            if combined:
                return ExtractedText(combined)
            raise

        lines: list[str] = []
        seen: set[str] = set()
        try:
            page_colour = document_background(document)
        except Exception:
            page_colour = None

        # 1) Standard body paragraphs.
        for paragraph in getattr(document, "paragraphs", []):
            _add_paragraph(lines, seen, paragraph)

        # 2) Tables in body (common in resume templates).
        for table in getattr(document, "tables", []):
            _collect_table_text(table, lines, seen)

        # 3) Header/footer text.
        for section in getattr(document, "sections", []):
            header = getattr(section, "header", None)
            footer = getattr(section, "footer", None)
            if header is not None:
                for paragraph in getattr(header, "paragraphs", []):
                    _add_paragraph(lines, seen, paragraph)
                for table in getattr(header, "tables", []):
                    _collect_table_text(table, lines, seen)
            if footer is not None:
                for paragraph in getattr(footer, "paragraphs", []):
                    _add_paragraph(lines, seen, paragraph)
                for table in getattr(footer, "tables", []):
                    _collect_table_text(table, lines, seen)

        # 4) Fallback: raw XML text nodes (helps with some textbox-heavy layouts).
        if not lines:
            for node in document.element.xpath(".//w:t"):
                _add_line(lines, seen, getattr(node, "text", ""))

        # 4b) Fallback for drawing/text-box text (a:t) and all word/*.xml parts.
        if not lines:
            _collect_docx_xml_text(raw_docx, lines, seen)

        # 5) Extra fallback: header/footer XML relationship parts via python-docx rels.
        if not lines:
            for rel in document.part.rels.values():
                reltype = str(getattr(rel, "reltype", "")).lower()
                if not (reltype.endswith("/header") or reltype.endswith("/footer")):
                    continue
                part = getattr(rel, "target_part", None)
                element = getattr(part, "element", None)
                if element is None:
                    continue
                for node in element.xpath(".//w:t"):
                    _add_line(lines, seen, getattr(node, "text", ""))

        combined = "\n".join(lines).strip()
        if not combined:
            if hidden:
                raise ValueError("This DOCX file's text is all hidden (white, tiny or hidden).")
            raise ValueError("DOCX contained no extractable text.")
        return ExtractedText(combined, hidden)
    except Exception as exc:  # pragma: no cover - Streamlit UI path
        if isinstance(exc, ValueError):
            raise
        raise ValueError("Could not read this DOCX file.") from exc


def extract_cv_text(uploaded_file, file_name: str = "") -> str:
    """The visible text of a supported CV file (PDF or DOCX)."""
    return extract_cv(uploaded_file, file_name).text


def extract_cv(uploaded_file, file_name: str = "") -> ExtractedText:
    """Visible text of a supported CV file (PDF or DOCX), and any text hidden in it."""
    candidate_name = file_name or getattr(uploaded_file, "name", "")
    ext = Path(candidate_name).suffix.lower()
    if ext == ".pdf":
        return extract_pdf(uploaded_file)
    if ext == ".docx":
        return extract_docx(uploaded_file)
    raise ValueError("Unsupported file format. Please upload a PDF or DOCX file.")


def parse_confidence_chip(cv_text: str, file_ext: str = ".pdf") -> tuple[str, str]:
    """Return a short parse confidence label and CSS class for a chip."""
    ext = (file_ext or ".pdf").lower()
    source = "DOCX" if ext == ".docx" else "PDF"
    if len(cv_text.strip()) >= _MIN_PARSE_TEXT_CHARS:
        return (f"Parse: text extracted ({source})", "chip")
    return (f"Parse: low text extraction (check {source})", "chip chip-warn")

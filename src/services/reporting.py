"""Markdown and PDF exports of one analysis."""

from io import BytesIO
from typing import Any, Dict, List

_SUBSCORE_LABELS = (
    ("skills_alignment", "Skills Alignment"),
    ("experience_alignment", "Experience Alignment"),
    ("ats_readiness", "ATS Readiness"),
)


def ai_subscore_lines(analysis: Dict[str, Any]) -> List[str]:
    """The Gemini subscores as report lines, or "unavailable" with the reason.

    Analyses saved before ai_status existed always carried three numbers, so a missing
    ai_status with numeric values is shown as before.
    """
    subs = analysis.get("subscores") or {}
    status = analysis.get("ai_status") or {}
    lines = []
    for key, label in _SUBSCORE_LABELS:
        value = subs.get(key) if isinstance(subs, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            lines.append(f"{label} (AI assessment): {int(value)}%")
        else:
            lines.append(f"{label} (AI assessment): unavailable")
    message = str(status.get("message") or "").strip() if isinstance(status, dict) else ""
    if message and not status.get("available", False):
        lines.append(f"AI assessment unavailable: {message}")
    return lines


def build_report_md(name: str, analysis: Dict[str, Any]) -> str:
    def _section(title: str, items: List[str]) -> str:
        if not items:
            return f"### {title}\n- None noted\n"
        return f"### {title}\n" + "\n".join([f"- {item}" for item in items]) + "\n"

    md = [
        f"# CV Analysis Report - {name}",
        f"- Match Score: {analysis.get('match_score', 0)}%",
        *[f"- {line}" for line in ai_subscore_lines(analysis)],
        "",
        _section("Strengths", analysis.get("strengths", [])),
        _section("Missing Skills", analysis.get("missing_skills", [])),
        _section("Missing Keywords (ATS)", analysis.get("missing_keywords", [])),
        _section("Suggestions", analysis.get("suggestions", [])),
    ]
    return "\n".join(md)


def build_report_pdf_bytes(name: str, analysis: Dict[str, Any]) -> bytes:
    """Build a compact PDF report and return bytes."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
    except ImportError as exc:
        raise RuntimeError(
            "PDF export requires reportlab. Install it from requirements.txt."
        ) from exc

    def _normalize_lines(title: str, items: Any) -> List[str]:
        values = items if isinstance(items, list) else []
        if not values:
            return [f"{title}: None noted"]
        lines = [f"{title}:"]
        for item in values:
            text = str(item).strip()
            if text:
                lines.append(f"- {text}")
        return lines if len(lines) > 1 else [f"{title}: None noted"]

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    x = 40
    y = height - 50
    line_h = 15
    max_chars = 105

    content_lines = [
        f"CV Analysis Report - {name}",
        f"Match Score: {analysis.get('match_score', 0)}%",
        *ai_subscore_lines(analysis),
        "",
    ]
    content_lines.extend(_normalize_lines("Strengths", analysis.get("strengths", [])))
    content_lines.append("")
    content_lines.extend(_normalize_lines("Missing Skills", analysis.get("missing_skills", [])))
    content_lines.append("")
    content_lines.extend(
        _normalize_lines("Missing Keywords (ATS)", analysis.get("missing_keywords", []))
    )
    content_lines.append("")
    content_lines.extend(_normalize_lines("Suggestions", analysis.get("suggestions", [])))

    pdf.setFont("Helvetica", 11)
    for raw_line in content_lines:
        line = str(raw_line or "")
        chunks = [line[i : i + max_chars] for i in range(0, len(line), max_chars)] or [""]
        for chunk in chunks:
            if y <= 45:
                pdf.showPage()
                pdf.setFont("Helvetica", 11)
                y = height - 50
            pdf.drawString(x, y, chunk)
            y -= line_h

    pdf.save()
    return buffer.getvalue()

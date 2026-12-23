"""
Common UI helper functions shared across upload/report rendering.
"""

import re
from typing import Any, Dict

from src.services.scoring_constants import ATS_PARSE_RATE_THRESHOLDS


def _markdown_inline_to_html(text: str) -> str:
    """Convert inline Markdown (**bold**, *italic*) to HTML so it renders correctly in unsafe_allow_html blocks."""
    if not text:
        return text
    # Escape HTML to avoid breaking tags or XSS
    s = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # **bold** -> <strong>bold</strong> (do before single *)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    # *italic* -> <em>italic</em>
    s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
    return s


def get_score_color_class(score) -> str:
    """Get CSS class for score color."""
    try:
        score = int(score)
    except (TypeError, ValueError):
        return "score-low"
    if score >= 80:
        return "score-good"
    if score >= 60:
        return "score-medium"
    return "score-low"


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _flagged(metric: Dict[str, Any], list_key: str) -> int:
    """A metric not in "ok" state counts its listed problems, and at least one."""
    if metric.get("status", "ok") == "ok":
        return 0
    return max(1, len(metric.get(list_key) or []))


def report_issue_counts(analysis: Dict[str, Any]) -> Dict[str, int]:
    """Issues per report group, exactly as each group's "N issues found" pill shows them.

    The score card's total, the comparison table's Issues column and saved report
    snapshots all add these up through issue_count(), so every place agrees.
    """
    content = _as_dict(analysis.get("content_metrics"))
    content_issues = 1 if (content.get("ats_parse_rate") or 0) < ATS_PARSE_RATE_THRESHOLDS[0] else 0
    content_issues += _flagged(_as_dict(content.get("quantifying_impact")), "non_quantified_lines")
    content_issues += _flagged(_as_dict(content.get("repetition")), "repeated_words")
    content_issues += _flagged(_as_dict(content.get("spelling_grammar")), "issues_list")
    content_issues += _flagged(_as_dict(content.get("bullets_consistency")), "out_of_range")

    sections = _as_dict(analysis.get("sections_metrics"))
    contact = _as_dict(analysis.get("contact_info"))
    sections_issues = (
        len(_as_dict(sections.get("details")).get("missing_sections") or [])
        + len(contact.get("missing") or [])
        + (1 if _as_dict(sections.get("section_order")).get("status") == "warn" else 0)
    )

    ats = _as_dict(_as_dict(analysis.get("ats_essentials_metrics")).get("details"))
    file_format = _as_dict(ats.get("file_format"))
    format_ok = file_format.get(
        "is_supported_format",
        file_format.get("is_pdf", False) or file_format.get("is_docx", False),
    ) and file_format.get("size_ok", True)
    email = _as_dict(ats.get("email_check"))
    file_name = _as_dict(ats.get("file_name_check"))
    ats_issues = (
        (0 if format_ok else 1)
        + len(ats.get("issues") or [])
        + (0 if email.get("found", False) and email.get("is_professional", True) else 1)
        + (0 if _as_dict(ats.get("header_links")).get("has_links", False) else 1)
        + (len(file_name.get("issues") or []) if file_name.get("status") == "warn" else 0)
        + (1 if analysis.get("hidden_text") else 0)
    )

    insights_issues = (
        len(analysis.get("missing_skills") or [])
        + len(analysis.get("missing_keywords") or [])
        + (1 if analysis.get("suggestions") else 0)
    )

    return {
        "content": content_issues,
        "sections": sections_issues,
        "ats_essentials": ats_issues,
        "insights": insights_issues,
    }


def issue_count(analysis: Dict[str, Any]) -> int:
    """Total issues on the report: the sum of the four groups' counts."""
    return sum(report_issue_counts(analysis).values())

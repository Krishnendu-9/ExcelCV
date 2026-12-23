"""The score card's issue total is the sum of the report groups' "N issues found" pills.

The card used to count only the Insights lists (and one more for a score under 70) while
each group counted its own checks, so a report could say "4 issues" above a Content group
with 5. Both now come from report_issue_counts(), and so do the comparison table's Issues
column and saved report snapshots, through issue_count().
"""

import re
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.services import analysis as analysis_module
from src.services.analysis import analyze_cv
from src.ui.common import issue_count, report_issue_counts

_CV = """Jordan Example
jordan@example.com | +44 7700 900123

Experience
Senior Engineer, Acme Ltd, Feb 2021 – Present
• Built a FastAPI payments service handling 2M requests a day.
• Responsible for many different things across the whole platform team over several years, including on-call rotations and mentoring and planning
• Worked on databases
• Worked on databases

Education
BSc Computer Science, University of Leeds, 2019
"""

_JD = "Senior Backend Engineer: Python, FastAPI, PostgreSQL, Kubernetes, Terraform, AWS."


def _analysis() -> dict:
    with patch.object(analysis_module, "charge_analysis"):
        return analyze_cv(_CV, _JD, file_name="resume.docx", file_size_bytes=20_000, with_ai=False)


def _render(analysis: dict) -> str:
    def page(analysis: dict) -> None:
        from src.ui.report import render_report_page

        render_report_page(analysis, "resume.docx")

    at = AppTest.from_function(page, kwargs={"analysis": analysis}, default_timeout=60).run()
    assert not at.exception, at.exception
    return "\n".join(m.value for m in at.markdown)


class ReportIssueCountTests(unittest.TestCase):
    def test_the_score_card_total_is_the_sum_of_the_group_pills(self) -> None:
        analysis = _analysis()
        html = _render(analysis)
        card = re.search(r'class="issues-text[^"]*"[^>]*>(\d+) issues?<', html)
        self.assertIsNotNone(card, "score card issue count not found")
        pills = [
            0 if text == "No issues found" else int(text.split()[0])
            for text in re.findall(r'report-group-pill">([^<]+)<', html)
        ]
        self.assertEqual(len(pills), 4)
        self.assertGreater(sum(pills), 0, "the sample CV should have issues to count")
        self.assertEqual(int(card.group(1)), sum(pills))
        self.assertEqual(pills, list(report_issue_counts(analysis).values()))

    def test_issue_count_is_the_total_of_the_groups(self) -> None:
        analysis = _analysis()
        self.assertEqual(issue_count(analysis), sum(report_issue_counts(analysis).values()))

    def test_each_group_counts_its_own_checks(self) -> None:
        analysis = {
            "content_metrics": {
                "ats_parse_rate": 70,  # under 80: one issue
                "quantifying_impact": {"status": "warn", "non_quantified_lines": ["a", "b"]},
                "repetition": {"status": "ok", "repeated_words": ["x"]},  # ok: not counted
                "spelling_grammar": {"status": "warn", "issues_list": []},  # at least one
                "bullets_consistency": {"status": "error", "out_of_range": ["1", "2", "3"]},
            },
            "sections_metrics": {
                "details": {"missing_sections": ["Skills"]},
                "section_order": {"status": "warn"},
            },
            "contact_info": {"missing": ["phone", "location"]},
            "ats_essentials_metrics": {
                "details": {
                    "file_format": {"is_supported_format": True, "size_ok": True},
                    "issues": ["table layout"],
                    "email_check": {"found": True, "is_professional": False},
                    "header_links": {"has_links": True},
                    "file_name_check": {"status": "warn", "issues": ["generic", "spaces"]},
                }
            },
            "missing_skills": ["Kubernetes"],
            "missing_keywords": ["Terraform", "AWS"],
            "suggestions": ["one", "two"],  # counted once, as the Insights pill does
            "match_score": 40,  # a low score is not an issue in itself
        }
        self.assertEqual(
            report_issue_counts(analysis),
            {"content": 7, "sections": 4, "ats_essentials": 4, "insights": 4},
        )
        self.assertEqual(issue_count(analysis), 19)

    def test_an_empty_or_old_analysis_does_not_crash(self) -> None:
        counts = report_issue_counts({})
        # Nothing recorded: text extraction 0, no email, no links, unknown file format.
        self.assertEqual(counts, {"content": 1, "sections": 0, "ats_essentials": 3, "insights": 0})


if __name__ == "__main__":
    unittest.main()

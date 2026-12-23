"""Every score in an analysis is computed in code; Gemini only adds three subscores.

What this protects: the README says Gemini "sets no score on the report page". The
report page reads only computed fields, and analyze_cv() asks the model for nothing but
the three subscores, so no model output can reach a score the page shows. When the model
fails, the analysis still succeeds and the subscores are None, and the downloadable
reports say "unavailable" instead of inventing a number.
"""

import json
import unittest
from unittest.mock import patch

from src import llm
from src.services import analysis as analysis_module
from src.services.analysis import AI_SUBSCORES_SCHEMA, SUBSCORE_KEYS, analyze_cv
from src.services.reporting import build_report_md, build_report_pdf_bytes
from src.services.scoring import calculate_ats_essentials, calculate_sections

_CV = """Jane Doe
jane@example.com | +1 555 0100 | linkedin.com/in/janedoe

Summary
Backend engineer with five years of Python and cloud experience.

Experience
Senior Engineer, Acme Corp, 2021 - Present
- Built a FastAPI service handling 2 million requests a day.
- Cut deployment time by 40% by moving CI to GitHub Actions.

Education
BSc Computer Science, State University, 2019

Skills
Python, FastAPI, PostgreSQL, Docker, AWS
"""

_JD = "Backend engineer with Python, FastAPI, Docker and AWS experience."


def _analyze(generate=None, job_desc: str = _JD, **kwargs) -> dict:
    """Run a real analysis with the limits off and llm.generate_json replaced."""
    with (
        patch.object(analysis_module, "charge_analysis"),
        patch.object(llm, "charge_ai_call"),
        patch.object(llm, "generate_json", generate or (lambda *a, **k: None)),
    ):
        return analyze_cv(_CV, job_desc, **kwargs)


def _replying(**scores):
    def generate(prompt, response_model, **_kwargs):
        return response_model(**scores)

    return generate


def _failing(exc: Exception):
    def generate(*_args, **_kwargs):
        raise exc

    return generate


class ComputedScoreTests(unittest.TestCase):
    def _assert_computed_scores(self, analysis: dict) -> None:
        self.assertEqual(analysis["sections_metrics"]["score"], calculate_sections(_CV)[0])
        self.assertEqual(
            analysis["ats_essentials_metrics"]["score"], calculate_ats_essentials(_CV)[0]
        )
        self.assertEqual(analysis["match_score"], analysis["score_breakdown"]["final_score"])

    def test_a_valid_reply_fills_the_subscores_and_nothing_else(self) -> None:
        analysis = _analyze(
            _replying(skills_alignment=11, experience_alignment=12, ats_readiness=13)
        )
        self._assert_computed_scores(analysis)
        self.assertEqual(
            analysis["subscores"],
            {"skills_alignment": 11, "experience_alignment": 12, "ats_readiness": 13},
        )
        self.assertEqual(analysis["ai_status"], {"available": True, "message": ""})
        self.assertNotIn(analysis["match_score"], (11, 12, 13))

    def test_the_same_inputs_always_give_the_same_scores(self) -> None:
        first = _analyze(_replying(skills_alignment=1, experience_alignment=1, ats_readiness=1))
        second = _analyze(_replying(skills_alignment=99, experience_alignment=99, ats_readiness=99))
        first.pop("subscores"), second.pop("subscores")
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_without_a_job_description(self) -> None:
        self._assert_computed_scores(
            _analyze(
                _replying(skills_alignment=5, experience_alignment=5, ats_readiness=5),
                job_desc="",
            )
        )


class AiFailureTests(unittest.TestCase):
    """If Gemini fails, the analysis still succeeds and says the subscores are unavailable."""

    FAILURES = (
        llm.AIError("The AI service is not responding right now."),
        llm.AIQuotaError("quota"),
        llm.AIConfigError("no key"),
        llm.AIRateLimitError("slow down"),
        RuntimeError("something unexpected"),
    )

    def test_every_failure_leaves_a_complete_analysis(self) -> None:
        for exc in self.FAILURES:
            with self.subTest(exc=type(exc).__name__):
                analysis = _analyze(_failing(exc))
                self.assertEqual(analysis["subscores"], {key: None for key in SUBSCORE_KEYS})
                self.assertFalse(analysis["ai_status"]["available"])
                self.assertTrue(analysis["ai_status"]["message"])
                self.assertEqual(analysis["sections_metrics"]["score"], calculate_sections(_CV)[0])

    def test_reports_say_unavailable_instead_of_inventing_a_number(self) -> None:
        analysis = _analyze(_failing(llm.AIQuotaError("The quota is used up.")))
        md = build_report_md("cv.pdf", analysis)
        self.assertIn("Skills Alignment (AI assessment): unavailable", md)
        self.assertIn("AI assessment unavailable: The quota is used up.", md)
        self.assertNotIn(f"Skills Alignment (AI assessment): {analysis['match_score']}%", md)
        self.assertTrue(build_report_pdf_bytes("cv.pdf", analysis).startswith(b"%PDF"))

    def test_comparisons_do_not_call_gemini(self) -> None:
        def must_not_run(*_args, **_kwargs):
            raise AssertionError("Gemini was called for a comparison")

        analysis = _analyze(must_not_run, with_ai=False)
        self.assertEqual(analysis["subscores"], {key: None for key in SUBSCORE_KEYS})
        self.assertFalse(analysis["ai_status"]["available"])


class RequestShapeTests(unittest.TestCase):
    """The request asks for the three subscores and nothing else."""

    def test_schema_names_only_the_three_subscores(self) -> None:
        self.assertEqual(set(AI_SUBSCORES_SCHEMA["properties"]), set(SUBSCORE_KEYS))
        self.assertEqual(set(AI_SUBSCORES_SCHEMA["required"]), set(SUBSCORE_KEYS))
        self.assertFalse(AI_SUBSCORES_SCHEMA["additionalProperties"])

    def test_the_call_uses_the_schema_and_a_deterministic_temperature(self) -> None:
        seen = {}

        def generate(prompt, response_model, **kwargs):
            seen.update(kwargs, prompt=prompt)
            return response_model(skills_alignment=1, experience_alignment=1, ats_readiness=1)

        _analyze(generate)
        self.assertIs(seen["json_schema"], AI_SUBSCORES_SCHEMA)
        self.assertEqual(seen["temperature"], 0.0)
        for retired in ("match_score", "strengths", "missing_keywords", "content_metrics"):
            self.assertNotIn(retired, seen["prompt"])

    def test_old_saved_analyses_still_export(self) -> None:
        """Analyses saved before ai_status existed carry three numbers and no status."""
        old = {"match_score": 70, "subscores": {k: 61 for k in SUBSCORE_KEYS}}
        md = build_report_md("old.pdf", old)
        self.assertIn("Skills Alignment (AI assessment): 61%", md)
        self.assertNotIn("unavailable", md)


if __name__ == "__main__":
    unittest.main()

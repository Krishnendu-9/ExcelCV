"""Every path to the Gemini API checks input length, then the rate limit, before any API
setup, and only src/llm.py talks to the SDK."""

import re
import unittest
from unittest.mock import MagicMock, patch

from src import input_limits, llm
from src.cover_letter import generator, page
from src.cover_letter.models import CoverLetterRequest
from src.services import analysis
from tests.repo_files import REPO_ROOT
from tests.temp_db import TempDatabaseTestCase

_SDK_USE = re.compile(r"from google import genai|google\.genai|google\.generativeai")


def _limited(*_args, **_kwargs):
    raise llm.AIRateLimitError("AI request rate limit reached for this session.")


def _cover_letter(**overrides) -> CoverLetterRequest:
    fields = {"cv_text": "CV body. " * 20, "job_title": "Engineer", "company_name": "Acme"}
    fields.update(overrides)
    return CoverLetterRequest(**fields)


class CallSiteInventoryTests(unittest.TestCase):
    def test_only_the_client_module_imports_the_sdk(self) -> None:
        """A new call site must go through src/llm.py, which bounds and meters calls."""
        found = {
            path.relative_to(REPO_ROOT).as_posix()
            for path in (REPO_ROOT / "src").rglob("*.py")
            if _SDK_USE.search(path.read_text(encoding="utf-8"))
        }
        self.assertEqual(found, {"src/llm.py"})


class RateLimitBeforeApiSetupTests(unittest.TestCase):
    """The limiter runs before the API key is read, for every entry point."""

    def _assert_blocked_before_api(self, call) -> None:
        get_key = MagicMock(return_value="test-key")
        with (
            patch.object(llm, "charge_ai_call", side_effect=_limited),
            patch.object(llm, "get_api_key", get_key),
            patch.object(llm, "_client") as client,
        ):
            call()
        get_key.assert_not_called()
        client.assert_not_called()

    def test_analysis(self) -> None:
        with patch.object(analysis, "charge_analysis"):
            result = {}
            self._assert_blocked_before_api(
                lambda: result.update(analysis.analyze_cv("CV body.", "JD."))
            )
        # Refused by the AI limit, the analysis still completes without subscores.
        self.assertFalse(result["ai_status"]["available"])

    def test_cover_letter(self) -> None:
        def call():
            with self.assertRaisesRegex(RuntimeError, "rate limit"):
                generator.generate_cover_letter_draft(_cover_letter())

        self._assert_blocked_before_api(call)

    def test_the_analysis_limit_refuses_before_any_work(self) -> None:
        with (
            patch.object(
                analysis.rate_limit,
                "hit",
                return_value=analysis.rate_limit.Decision(False, 99, 30),
            ),
            patch.object(analysis, "calculate_sections") as scoring,
        ):
            with self.assertRaisesRegex(analysis.rate_limit.RateLimitExceeded, "30 seconds"):
                analysis.analyze_cv("CV body.", "JD.")
        scoring.assert_not_called()


class LengthCheckBeforeRateLimitTests(unittest.TestCase):
    """Over-long input is rejected with a message and does not spend a rate-limit slot."""

    def _assert_rejected_without_slot(self, call) -> None:
        with (
            patch.object(llm, "charge_ai_call") as ai_limiter,
            patch.object(analysis, "charge_analysis") as analysis_limiter,
        ):
            with self.assertRaises(ValueError):
                call()
        ai_limiter.assert_not_called()
        analysis_limiter.assert_not_called()

    def test_analysis(self) -> None:
        with patch.object(input_limits, "_MAX_JD_INPUT_CHARS", 1000):
            self._assert_rejected_without_slot(lambda: analysis.analyze_cv("CV body.", "j" * 1001))

    def test_cover_letter(self) -> None:
        self._assert_rejected_without_slot(
            lambda: generator.generate_cover_letter_draft(_cover_letter(job_title="t" * 121))
        )


class SharedBudgetTests(TempDatabaseTestCase):
    """The real limiter, on a real (temporary) database."""

    def setUp(self) -> None:
        super().setUp()
        for name, value in (
            ("_per_user_limit", 2),
            ("_per_client_limit", 100),
            ("_actor_key", "user:u1"),
        ):
            patcher = patch.object(llm, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_third_cover_letter_is_refused(self) -> None:
        generate = MagicMock(side_effect=llm.AIError("stub"))
        with patch.object(llm, "generate_json", generate):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "stub"):
                    generator.generate_cover_letter_draft(_cover_letter())
            with self.assertRaisesRegex(RuntimeError, "rate limit reached"):
                generator.generate_cover_letter_draft(_cover_letter())
        self.assertEqual(generate.call_count, 2)

    def test_analysis_and_cover_letters_share_one_budget(self) -> None:
        with (
            patch.object(llm, "get_api_key", return_value=""),
            patch.object(llm, "generate_json", side_effect=llm.AIConfigError("no key")),
        ):
            analysis.analyze_cv("CV body.", "JD.")  # spends one AI slot
            analysis.analyze_cv("CV body.", "JD.")  # spends the second
            with self.assertRaisesRegex(RuntimeError, "rate limit reached"):
                generator.generate_cover_letter_draft(_cover_letter())

    def test_a_daily_budget_caps_the_whole_app(self) -> None:
        with (
            patch.object(llm, "_daily_budget", return_value=1),
            patch.object(llm, "_per_user_limit", return_value=100),
        ):
            llm.charge_ai_call()
            with self.assertRaisesRegex(llm.AIRateLimitError, "today's usage limit"):
                llm.charge_ai_call()


class CoverLetterSignInGateTests(unittest.TestCase):
    def test_guest_gets_sign_in_prompt_and_no_form(self) -> None:
        fake_st = MagicMock()
        fake_st.session_state = {}
        # Enough of Streamlit for the full form to render if the gate were missing, so
        # a missing gate fails on the assertions below rather than on a mock error.
        fake_st.columns.side_effect = lambda spec, **_k: [
            MagicMock() for _ in range(spec if isinstance(spec, int) else len(spec))
        ]
        fake_st.button.return_value = False
        with (
            patch.object(page, "get_session_user", return_value=None),
            patch.object(page, "st", fake_st),
            patch.object(page, "components", MagicMock()),
            patch.object(page, "_load_user_saved_cvs", return_value=[]),
            patch("src.ui.app_utils.st", fake_st),
            patch.object(page, "generate_cover_letter") as generate,
        ):
            page.render_cover_letter_page()

        rendered = " ".join(str(c.args[0]) for c in fake_st.markdown.call_args_list if c.args)
        self.assertIn("Sign in to generate a cover letter", rendered)
        self.assertIn("page=auth", rendered)
        self.assertIn("next=cover-letter", rendered)
        fake_st.file_uploader.assert_not_called()
        fake_st.button.assert_not_called()
        fake_st.text_input.assert_not_called()
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()

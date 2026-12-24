"""The PDF export renders user data in headless Chromium, so the data must not steer it.

The accent colour used to reach the preview's <style> block as it came, and a Backup file
can set it to anything, such as red}</style><img src=http://169.254.169.254/>. The
colour is now rebuilt from its channels on import, on load and in both renderers; the
Chromium page has no network and a time limit; and exports are rate-limited
(docs/KNOWN_ISSUES.md Â§14).
"""

import subprocess
import sys
import types
import unittest
from unittest import mock

from src import rate_limit
from src.colour import css_hex
from src.services.pdf_generator import generate_cv_pdf
from src.ui import cv_builder_page, cv_builder_pdf, cv_builder_state
from src.ui.cv_builder_html import generate_cv_html
from tests.temp_db import TempDatabaseTestCase

HOSTILE = "red}</style><img src=http://169.254.169.254/latest/meta-data/>"
CV = {"personal": {"full_name": "Ada Lovelace", "email": "ada@example.com"}}


class CssHexTests(unittest.TestCase):
    def test_hex_colours_come_back_as_lowercase_rrggbb(self) -> None:
        self.assertEqual(css_hex("#2563EB"), "#2563eb")
        self.assertEqual(css_hex("  2563eb "), "#2563eb")

    def test_anything_else_becomes_the_fallback(self) -> None:
        for value in (HOSTILE, "red", "#12345", "#1234567", "", None, "#12g456"):
            with self.subTest(value=value):
                self.assertEqual(css_hex(value, "#000000"), "#000000")
                self.assertIsNone(css_hex(value))


class RendererTests(unittest.TestCase):
    def test_a_hostile_accent_never_reaches_the_preview(self) -> None:
        for template in ("classic", "modern", "creative"):
            with self.subTest(template=template):
                html = generate_cv_html(CV, template, accent_color=HOSTILE)
                self.assertNotIn("169.254", html)
                self.assertNotIn("<img", html)

    def test_a_real_accent_still_colours_the_preview(self) -> None:
        self.assertIn("#1e3a8a", generate_cv_html(CV, "classic", accent_color="#1E3A8A"))

    def test_the_reportlab_pdf_ignores_a_hostile_accent(self) -> None:
        self.assertTrue(generate_cv_pdf(CV, "classic", accent_color=HOSTILE).startswith(b"%PDF"))


class BuilderStateTests(unittest.TestCase):
    def test_import_and_load_replace_a_hostile_accent_with_the_default(self) -> None:
        state: dict = {"cvb_accent_color": HOSTILE}
        with mock.patch.object(cv_builder_state.st, "session_state", state):
            cv_builder_state._normalize_builder_tuning_state()
        self.assertEqual(state["cvb_accent_color"], cv_builder_state.DEFAULT_ACCENT)

    def test_a_chosen_swatch_is_kept(self) -> None:
        state: dict = {"cvb_accent_color": "#059669"}
        with mock.patch.object(cv_builder_state.st, "session_state", state):
            cv_builder_state._normalize_builder_tuning_state()
        self.assertEqual(state["cvb_accent_color"], "#059669")


class _FakePage:
    def __init__(self, calls: list) -> None:
        self.calls = calls

    def set_default_timeout(self, ms: int) -> None:
        self.calls.append(("timeout", ms))

    def route(self, pattern: str, handler) -> None:
        self.calls.append(("route", pattern))
        self.handler = handler

    def set_content(self, html: str, wait_until: str) -> None:
        self.calls.append(("set_content",))

    def emulate_media(self, media: str) -> None:
        pass

    def pdf(self, **kwargs) -> bytes:
        return b"%PDF"


class ChromiumTests(unittest.TestCase):
    def _fake_playwright(self, calls: list, page: _FakePage) -> types.ModuleType:
        browser = mock.Mock()
        browser.new_page.return_value = page
        browser.close.side_effect = lambda: calls.append(("close",))
        session = mock.MagicMock()
        session.__enter__.return_value.chromium.launch.return_value = browser
        module = types.ModuleType("playwright.sync_api")
        module.sync_playwright = lambda: session  # type: ignore[attr-defined]
        return module

    def test_the_page_has_no_network_and_a_time_limit(self) -> None:
        calls: list = []
        page = _FakePage(calls)
        fake = self._fake_playwright(calls, page)
        with (
            mock.patch.dict(sys.modules, {"playwright.sync_api": fake}),
            mock.patch.object(cv_builder_pdf.sys, "platform", "linux"),
        ):
            self.assertEqual(cv_builder_pdf._render_html_to_pdf_bytes("<p>x</p>"), b"%PDF")
        names = [c[0] for c in calls]
        self.assertLess(names.index("route"), names.index("set_content"))
        self.assertIn(("route", "**/*"), calls)
        self.assertIn(("timeout", cv_builder_pdf._STEP_TIMEOUT_MS), calls)
        self.assertEqual(names[-1], "close")
        route = mock.Mock()
        page.handler(route)
        route.abort.assert_called_once_with()

    def test_the_windows_child_process_has_no_network_and_a_time_limit(self) -> None:
        seen: dict = {}

        def fake_run(args, **kwargs):
            seen["script"], seen["kwargs"] = args[2], kwargs
            return subprocess.CompletedProcess(args, 1, "", "boom")

        with mock.patch.object(cv_builder_pdf.subprocess, "run", fake_run):
            with self.assertRaises(RuntimeError):
                cv_builder_pdf._render_html_to_pdf_bytes_windows_subprocess("<p>x</p>")
        self.assertIn("page.route('**/*', lambda route: route.abort())", seen["script"])
        self.assertIn("page.set_default_timeout(", seen["script"])
        self.assertEqual(seen["kwargs"]["timeout"], cv_builder_pdf._PROCESS_TIMEOUT_SECONDS)

    def test_a_hung_windows_child_process_is_reported_as_a_timeout(self) -> None:
        def hang(args, **kwargs):
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])

        with mock.patch.object(cv_builder_pdf.subprocess, "run", hang):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                cv_builder_pdf._render_html_to_pdf_bytes_windows_subprocess("<p>x</p>")


class ExportErrorTests(unittest.TestCase):
    def test_a_failed_render_shows_a_fixed_message_and_logs_the_detail(self) -> None:
        cv_builder_page._cached_generate_cv_pdf.clear()
        self.addCleanup(cv_builder_page._cached_generate_cv_pdf.clear)

        def fail(html: str) -> bytes:
            raise RuntimeError("Playwright PDF process failed. C:\\Users\\someone\\stack")

        with (
            mock.patch.object(cv_builder_page, "_render_html_to_pdf_bytes", fail),
            self.assertLogs(cv_builder_page._logger.name, "ERROR") as logs,
        ):
            pdf, error = cv_builder_page._cached_generate_cv_pdf(
                "{}", "classic", None, None, 11, 1.4, 8, True, False, "", ""
            )
        self.assertIsNone(pdf)
        self.assertEqual(error, cv_builder_page.PDF_EXPORT_FAILED)
        self.assertIn("someone", "\n".join(logs.output))


class ExportLimitTests(TempDatabaseTestCase):
    def test_exports_are_limited_per_user(self) -> None:
        with (
            mock.patch.object(cv_builder_pdf, "_actor_key", lambda: "user:1"),
            mock.patch.object(cv_builder_pdf, "client_ip", lambda: "203.0.113.5"),
        ):
            for _ in range(cv_builder_pdf._PDF_EXPORTS_PER_ACTOR):
                cv_builder_pdf.charge_pdf_export()
            with self.assertRaisesRegex(rate_limit.RateLimitExceeded, "PDF exports"):
                cv_builder_pdf.charge_pdf_export()


if __name__ == "__main__":
    unittest.main()

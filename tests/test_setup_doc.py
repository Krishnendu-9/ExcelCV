"""docs/SETUP.md must not contradict the README or the code."""

import re
import unittest

from src import config
from tests.repo_files import REPO_ROOT


class SetupDocTests(unittest.TestCase):
    """docs/SETUP.md must not contradict the README or the code."""

    def setUp(self) -> None:
        self.setup = (REPO_ROOT / "docs" / "SETUP.md").read_text(encoding="utf-8")

    def test_documents_playwright_chromium_install(self) -> None:
        install_section = self.setup.split("## 2) Install Dependencies", 1)[1].split("\n## ", 1)[0]
        self.assertIn("-m playwright install chromium", install_section)
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("playwright install chromium", readme)

    def test_session_secret_is_documented_as_required_and_guarded(self) -> None:
        required = self.setup.split("### Required", 1)[1].split("###", 1)[0]
        row = re.search(r"(?m)^\| `SESSION_SECRET` \|(.*)\|\s*$", required)
        self.assertIsNotNone(row, "SESSION_SECRET is not a row of the Required table")
        row_text = row.group(1)
        self.assertIn("refuses to start", row_text)
        self.assertIn("placeholder", row_text)
        self.assertIn(str(config.SESSION_SECRET_MIN_LENGTH), row_text)
        self.assertIn(config.SESSION_SECRET_GENERATOR.split('"', 1)[1].rstrip('"'), row_text)
        self.assertNotIn("excelcv-session-key-change-in-prod", self.setup)

    def test_no_stale_settings(self) -> None:
        self.assertNotIn("runOnSave = true", self.setup)
        self.assertNotIn("5242880", self.setup)
        self.assertNotIn("Python 3.11", self.setup)


class SetupInputCapTests(unittest.TestCase):
    def test_setup_states_the_cv_cap_default(self) -> None:
        from src import input_limits

        setup = (REPO_ROOT / "docs" / "SETUP.md").read_text(encoding="utf-8")
        default = input_limits.DEFAULT_MAX_CV_INPUT_CHARS
        self.assertRegex(setup, rf"\| `GEMINI_MAX_CV_CHARS` \|.*\| `{default}` \|")
        self.assertNotIn("`120000`", setup)


def _github_slug(heading: str) -> str:
    slug = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return slug.replace(" ", "-")


class KnownIssuesDocTests(unittest.TestCase):
    """docs/KNOWN_ISSUES.md records what is open and what was fixed; SETUP.md points to it."""

    def setUp(self) -> None:
        self.doc = (REPO_ROOT / "docs" / "KNOWN_ISSUES.md").read_text(encoding="utf-8")
        self.setup = (REPO_ROOT / "docs" / "SETUP.md").read_text(encoding="utf-8")
        self.slugs = {_github_slug(m.group(1)) for m in re.finditer(r"(?m)^#{1,6} (.+)$", self.doc)}

    def test_setup_links_it_before_the_setup_steps(self) -> None:
        before_steps = self.setup.split("## 1) Prerequisites", 1)[0]
        self.assertIn("(KNOWN_ISSUES.md)", before_steps)

    def test_every_link_into_the_doc_resolves(self) -> None:
        anchors = re.findall(r"KNOWN_ISSUES\.md#([\w-]+)", self.setup)
        anchors += re.findall(r"\]\(#([\w-]+)\)", self.doc)
        self.assertTrue(anchors)
        for anchor in anchors:
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, self.slugs)

    def test_records_the_abuse_findings_as_fixed_and_where(self) -> None:
        for heading, code in (
            (
                "## 1. Login and password-reset throttling trusted spoofable headers",
                "src/client_identity.py",
            ),
            ("## 2. The Gemini rate limit counted user actions, not API calls", "src/llm.py"),
            ("## 3. Anyone could register any number of accounts", "`check_signup_allowed()`"),
        ):
            with self.subTest(heading=heading):
                section = self.doc.split(heading, 1)[1].split("\n## ", 1)[0]
                self.assertIn("**Status: fixed", section)
                self.assertIn(code, section)

    def test_the_summary_table_lists_every_section(self) -> None:
        numbers = re.findall(r"(?m)^## (\d+)\. ", self.doc)
        rows = re.findall(r"(?m)^\| (\d+) \| ", self.doc)
        self.assertEqual(rows, numbers)

    def test_names_only_code_and_settings_that_exist(self) -> None:
        files = [REPO_ROOT / "app.py", *sorted((REPO_ROOT / "src").rglob("*.py"))]
        source = "\n".join(p.read_text(encoding="utf-8") for p in files)
        for name in set(re.findall(r"`(_?\w+)\(\)`", self.doc)):
            with self.subTest(function=name):
                self.assertRegex(
                    source, rf"(?m)^\s*def {re.escape(name)}\(", f"{name}() not in the code"
                )
        settings = r"`((?:AUTH|GEMINI|SMTP|TRUSTED|ANALYSIS)_[A-Z_]+)`"
        for setting in set(re.findall(settings, self.doc)):
            with self.subTest(setting=setting):
                self.assertIn(f'"{setting}"', source)

    def test_notes_that_sign_in_checks_live_in_the_ui_layer(self) -> None:
        section = self.doc.split("## 4. Sign-in checks for AI features live in the UI layer", 1)[1]
        section = section.split("\n## ", 1)[0]
        self.assertIn("Cover Letter", section)
        self.assertIn("HTTP API", section)
        self.assertIn("`generate_cover_letter_draft()`", section)

    def test_records_bullet_suggestions_as_removed_and_how_to_restore(self) -> None:
        section = self.doc.split("## 5. Removed: AI bullet suggestions", 1)[1]
        section = section.split("\n## ", 1)[0]
        self.assertIn("**Status: removed.**", section)
        self.assertIn("`generate_json()`", section)
        for commit in ("3e0f3fb", "88f3f1a"):
            self.assertIn(commit, section)


if __name__ == "__main__":
    unittest.main()

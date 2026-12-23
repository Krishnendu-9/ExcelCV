"""The home page must keep its widgets in place across reruns.

Streamlit tells elements apart by their position in the page. When an element is drawn
on one run and not the next, everything after it shifts, the browser remounts those
widgets, and text typed into a box but not yet sent to the server is lost. The
Compare form lost its job description this way: the scroll script drawn on the run
after the "Compare Resumes" nav click was gone on the next run, so dropping files onto
the uploader right after typing remounted the form and emptied the box. A cache
spinner did the same on the first run of each new process.
"""

import re
import unittest

from streamlit.testing.v1 import AppTest

from tests.repo_files import REPO_ROOT
from tests.temp_db import ensure_user

_USER = {"id": "layout-guard", "email": "layout@example.com", "full_name": "Layout Guard"}


def _widget_positions(node, path=()) -> dict[str, tuple]:
    """Position in the element tree of every widget that has a key."""
    found: dict[str, tuple] = {}
    key = getattr(node, "key", None)
    if isinstance(key, str) and key:
        found[key] = path
    for index, child in getattr(node, "children", {}).items():
        found.update(_widget_positions(child, path + (index,)))
    return found


class HomeLayoutStabilityTests(unittest.TestCase):
    def _positions_before_and_after(self, flag: str) -> tuple[dict, dict]:
        ensure_user(_USER)
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
        at.session_state["user"] = _USER
        at.session_state[flag] = True
        at.query_params["page"] = "home"
        at.run()
        self.assertFalse(at.exception)
        first = _widget_positions(at.main)
        at.run()  # the flag was consumed by the first run
        self.assertFalse(at.exception)
        return first, _widget_positions(at.main)

    def test_compare_form_keeps_its_place_after_the_compare_scroll(self) -> None:
        first, second = self._positions_before_and_after("scroll_to_compare_anchor")
        self.assertIn("compare_jd", first)
        self.assertEqual(first, second)

    def test_page_keeps_its_place_after_the_analyze_scroll(self) -> None:
        first, second = self._positions_before_and_after("scroll_to_analyze_top")
        self.assertEqual(first, second)

    def test_cached_functions_draw_no_spinner(self) -> None:
        # A cache spinner leaves a placeholder only on the run where the function
        # executes, which shifts the page on the run after.
        decorator = re.compile(r"@st\.cache_(?:data|resource)\b(?!\([^)]*show_spinner=False)")
        offenders = [
            f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
            for path in [REPO_ROOT / "app.py", *sorted((REPO_ROOT / "src").rglob("*.py"))]
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if decorator.search(line)
        ]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()

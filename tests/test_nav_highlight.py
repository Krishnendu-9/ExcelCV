"""The top nav lights the link for the page being opened, and none for pages outside it.

The header is drawn before the click that changes page is applied. Links in the nav row
say where they go, but a click on Settings (in the user menu) or a footer link did not,
so the page being left stayed lit; and any page missing from app.py's label map lit
"Analyze CV". Found by scripts/ui_check.py's screenshots.
"""

import re
import unittest

from streamlit.testing.v1 import AppTest

from tests.repo_files import REPO_ROOT
from tests.temp_db import ensure_user

_USER = {"id": "nav-highlight", "email": "nav-highlight@example.com", "full_name": "Nav Check"}


def _nav(at: AppTest, action: str) -> AppTest:
    key = "nav_action_" + "".join(ch if ch.isalnum() else "_" for ch in action)
    return at.button(key=key).click().run()


def _lit(at: AppTest) -> set[str]:
    """data-nav-action of every nav link drawn with the active class, row and menu alike."""
    header = next(m.value for m in at.markdown if "site-nav site-nav-left" in m.value)
    return set(
        re.findall(
            r'class="site-nav-item[^"]*site-nav-item-active"[^>]*data-nav-action="([^"]+)"', header
        )
    )


class NavHighlightTests(unittest.TestCase):
    def test_the_lit_link_follows_the_page(self) -> None:
        ensure_user(_USER)
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
        at.session_state["user"] = _USER
        at.run()
        self.assertFalse(at.exception)

        for action, lit in (
            ("my-comparisons", {"my-comparisons"}),
            ("settings", set()),  # from the user menu
            ("my-comparisons", {"my-comparisons"}),
            ("resume-tips", set()),  # from the footer
            ("my-cvs", {"my-cvs"}),
        ):
            with self.subTest(click=action):
                _nav(at, action)
                self.assertFalse(at.exception)
                self.assertEqual(_lit(at), lit, "on the run of the click")
                at.run()
                self.assertEqual(_lit(at), lit, "on the next run")


if __name__ == "__main__":
    unittest.main()

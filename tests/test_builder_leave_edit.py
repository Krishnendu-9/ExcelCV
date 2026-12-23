"""An edit sent with the click that leaves the builder survives the trip back.

Typing in a builder field and then clicking a nav link without leaving the field first
sends the new value and the click in one run. That run renders the other page, so the
builder's own state handling used to miss the value and Streamlit dropped the field's
key at the end of the run; back in the builder the older text returned (KNOWN_ISSUES §7).
"""

import unittest

from streamlit.testing.v1 import AppTest

from tests.repo_files import REPO_ROOT
from tests.temp_db import ensure_user

_USER = {"id": "builder-leave-guard", "email": "leave@example.com", "full_name": "Leave Guard"}


def _nav(at: AppTest, action: str) -> AppTest:
    key = "nav_action_" + "".join(ch if ch.isalnum() else "_" for ch in action)
    return at.button(key=key).click()


class BuilderLeaveEditTests(unittest.TestCase):
    def test_edit_sent_with_the_leaving_click_survives(self) -> None:
        ensure_user(_USER)
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
        at.session_state["user"] = _USER
        at.query_params["page"] = "resume-builder"
        at.run()
        self.assertFalse(at.exception)

        # The first edit is committed on its own run, as leaving the field would.
        at.text_input(key="cvb_full_name").input("Ada Lovelace").run()
        # The second edit arrives together with the nav click that leaves the builder.
        at.text_input(key="cvb_full_name").input("Ada King")
        _nav(at, "my-cvs").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["page"], "my-cvs")

        _nav(at, "resume-builder").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input(key="cvb_full_name").value, "Ada King")


if __name__ == "__main__":
    unittest.main()

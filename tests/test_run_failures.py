"""A failure outside the page body still leaves the header and its nav links (KNOWN_ISSUES §8).

An exception in a widget callback, or in the steps the entry point runs before the header,
used to replace the whole page with Streamlit's error, so the only way off it was a reload,
which signs the user out and drops unsaved work.
"""

import ast
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from tests.repo_files import REPO_ROOT


def _callback_script() -> None:
    import streamlit as st

    from src.ui.callbacks import safe_callback

    @safe_callback
    def _broken() -> None:
        raise RuntimeError("boom")

    st.button("Go", key="go", on_click=_broken)
    toast = st.session_state.pop("ui_toast", None)
    if toast:
        st.toast(toast["message"])
    st.write("page body")


def _decorated_functions(tree: ast.AST) -> dict[str, bool]:
    """Every function in *tree*, and whether it carries @safe_callback."""
    found: dict[str, bool] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = any(
                isinstance(d, ast.Name) and d.id == "safe_callback" for d in node.decorator_list
            )
    return found


class CallbackGuardTests(unittest.TestCase):
    def test_every_widget_callback_is_wrapped(self) -> None:
        sources = [REPO_ROOT / "app.py", *sorted((REPO_ROOT / "src").rglob("*.py"))]
        checked = 0
        for path in sources:
            tree = ast.parse(Path(path).read_text(encoding="utf-8"))
            functions = _decorated_functions(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                for kw in node.keywords:
                    if kw.arg not in ("on_click", "on_change", "on_submit"):
                        continue
                    if isinstance(kw.value, ast.Constant):
                        continue  # "ignore", "rerun" and None run no code
                    with self.subTest(file=path.name, line=kw.value.lineno):
                        self.assertIsInstance(kw.value, ast.Name, "bind a named function")
                        assert isinstance(kw.value, ast.Name)
                        self.assertTrue(
                            functions.get(kw.value.id),
                            f"{kw.value.id} is a widget callback without @safe_callback",
                        )
                        checked += 1
        self.assertGreater(checked, 0)

    def test_a_failing_callback_leaves_the_page_and_says_so(self) -> None:
        at = AppTest.from_function(_callback_script)
        at.run()
        with self.assertLogs("src.ui.callbacks", level="ERROR"):
            at.button(key="go").click().run()
        self.assertFalse(at.exception)
        self.assertIn("page body", [m.value for m in at.markdown])
        self.assertEqual(len(at.toast), 1)
        self.assertNotIn("boom", at.toast[0].value)


class SetupGuardTests(unittest.TestCase):
    def test_a_failure_before_the_header_keeps_the_nav(self) -> None:
        at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
        with mock.patch("src.auth_utils.revalidate_session_user", side_effect=RuntimeError("db")):
            at.run()
        self.assertFalse(at.exception)
        self.assertEqual(
            [e.value for e in at.error], ["Something went wrong while loading this page."]
        )
        nav_keys = [b.key for b in at.button if str(b.key).startswith("nav_action_")]
        self.assertIn("nav_action_my_cvs", nav_keys)

        # The next run succeeds, and the nav works.
        at.button(key="nav_action_upload_cv").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.error), 0)


if __name__ == "__main__":
    unittest.main()

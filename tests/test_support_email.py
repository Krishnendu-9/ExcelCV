"""The support inbox comes from one setting, SUPPORT_EMAIL.

Users see it in the policy and terms text, their closing cards and the contact page, and
contact and feedback messages are delivered to it. A deployment that sets SUPPORT_EMAIL
must not still show or send to the default anywhere.
"""

import os
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

from src.config import DEFAULT_SUPPORT_EMAIL, support_email
from tests.repo_files import REPO_ROOT

_ADDRESS = "help@example.org"


def _bodies(node):
    body = getattr(getattr(node, "proto", None), "body", None)
    if isinstance(body, str) and body:
        yield body
    for child in getattr(node, "children", {}).values():
        yield from _bodies(child)


class SupportEmailSettingTests(unittest.TestCase):
    def test_default_and_override(self) -> None:
        with mock.patch.dict(os.environ, {"SUPPORT_EMAIL": "  "}):
            self.assertEqual(support_email(), DEFAULT_SUPPORT_EMAIL)
        with mock.patch.dict(os.environ, {"SUPPORT_EMAIL": f" {_ADDRESS} "}):
            self.assertEqual(support_email(), _ADDRESS)

    def test_pages_show_the_configured_address_only(self) -> None:
        with mock.patch.dict(os.environ, {"SUPPORT_EMAIL": _ADDRESS}):
            for page in ("privacy-policy", "terms-of-service", "contact"):
                with self.subTest(page=page):
                    at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=60)
                    at.query_params["page"] = page
                    at.run()
                    self.assertFalse(at.exception)
                    text = "\n".join(_bodies(at.main))
                    self.assertIn(_ADDRESS, text)
                    self.assertNotIn(DEFAULT_SUPPORT_EMAIL, text)
                    self.assertNotIn("{support_email}", text)

    def test_contact_messages_are_delivered_to_the_support_inbox(self) -> None:
        from src import email_utils

        env = {
            "SUPPORT_EMAIL": _ADDRESS,
            "SMTP_USER": "sender@example.com",
            "SMTP_PASSWORD": "not-a-real-password",
            "SMTP_FROM": "sender@example.com",
        }
        with mock.patch.dict(os.environ, env), mock.patch.object(email_utils, "smtplib") as smtp:
            server = smtp.SMTP.return_value.__enter__.return_value
            ok = email_utils.send_contact_email(
                name="Pat", reply_to="", inquiry="Feedback", subject="Hi", message="Hello"
            )
            self.assertTrue(ok)
            sender, recipients, raw = server.sendmail.call_args.args
            self.assertEqual(sender, "sender@example.com")
            self.assertEqual(recipients, [_ADDRESS])
            self.assertIn(f"To: {_ADDRESS}", raw)
            self.assertNotIn("Reply-To:", raw)

            email_utils.send_acknowledgement_email("pat@example.com", "Pat", "Feedback", "Hello")
            _sender, recipients, raw = server.sendmail.call_args.args
            self.assertEqual(recipients, ["pat@example.com"])
            self.assertIn(f"Reply-To: {_ADDRESS}", raw)


if __name__ == "__main__":
    unittest.main()

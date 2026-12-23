"""The Gemini client: bounded attempts, a charge for every call, schema-checked output.

No test talks to Google: the SDK client is replaced by a fake that records each call.
"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from google.genai import errors, types
from pydantic import BaseModel

from src import llm


class _Reply(BaseModel):
    score: int


_SCHEMA = {"type": "object", "properties": {"score": {"type": "integer"}}}


def _api_error(code: int) -> errors.APIError:
    cls = errors.ClientError if code < 500 else errors.ServerError
    return cls(code, {"error": {"code": code, "message": "test", "status": "TEST"}})


class _FakeClient:
    """Plays a script of outcomes: an exception to raise, or reply text to return."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome, usage_metadata=None)


class GenerateJsonTests(unittest.TestCase):
    def setUp(self) -> None:
        env = patch.dict(
            os.environ,
            {"GEMINI_MODEL": "model-a", "GEMINI_FALLBACK_MODEL": "model-b"},
            clear=False,
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GEMINI_MAX_ATTEMPTS", None)
        for target, kwargs in (
            ("get_api_key", {"return_value": "test-key"}),
            ("_sleep_before_retry", {}),
        ):
            patcher = patch.object(llm, target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.charge = MagicMock()
        patcher = patch.object(llm, "charge_ai_call", self.charge)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, client: _FakeClient):
        with patch.object(llm, "_client", return_value=client):
            return llm.generate_json("prompt", _Reply, json_schema=_SCHEMA, temperature=0.0)

    def test_a_valid_reply_is_validated_and_returned(self) -> None:
        client = _FakeClient('{"score": 7}')
        self.assertEqual(self._run(client), _Reply(score=7))
        config = client.calls[0]["config"]
        self.assertEqual(config.response_mime_type, "application/json")
        self.assertEqual(config.response_json_schema, _SCHEMA)
        self.assertIs(config.automatic_continuation, False)
        self.charge.assert_not_called()  # the caller charged the first call

    def test_transient_errors_stop_after_three_calls(self) -> None:
        client = _FakeClient(*[_api_error(503)] * 5)
        with self.assertRaises(llm.AIError):
            self._run(client)
        self.assertEqual([c["model"] for c in client.calls], ["model-a", "model-a", "model-b"])
        self.assertEqual(self.charge.call_count, 2)  # every call after the first is charged

    def test_a_quota_error_moves_to_the_fallback_model_at_once(self) -> None:
        client = _FakeClient(_api_error(429), '{"score": 3}')
        self.assertEqual(self._run(client).score, 3)
        self.assertEqual([c["model"] for c in client.calls], ["model-a", "model-b"])

    def test_quota_on_every_model_raises_a_quota_error(self) -> None:
        client = _FakeClient(_api_error(429), _api_error(429))
        with self.assertRaises(llm.AIQuotaError):
            self._run(client)
        self.assertEqual(len(client.calls), 2)

    def test_a_bad_request_is_not_retried(self) -> None:
        client = _FakeClient(_api_error(400))
        with self.assertRaises(llm.AIError):
            self._run(client)
        self.assertEqual(len(client.calls), 1)

    def test_a_retired_model_moves_to_the_fallback_at_once(self) -> None:
        # Google answers 404 for a model it has retired, as it did for gemini-2.0-flash.
        client = _FakeClient(_api_error(404), '{"score": 4}')
        self.assertEqual(self._run(client).score, 4)
        self.assertEqual([c["model"] for c in client.calls], ["model-a", "model-b"])

    def test_no_model_existing_is_a_config_error(self) -> None:
        client = _FakeClient(_api_error(404), _api_error(404))
        with self.assertRaises(llm.AIConfigError):
            self._run(client)
        self.assertEqual(len(client.calls), 2)

    def test_a_rejected_key_is_a_config_error(self) -> None:
        client = _FakeClient(_api_error(403))
        with self.assertRaises(llm.AIConfigError):
            self._run(client)
        self.assertEqual(len(client.calls), 1)

    def test_a_reply_that_breaks_the_schema_is_retried_then_reported(self) -> None:
        client = _FakeClient('{"score": "high"}', "not json", '{"nope": 1}')
        with self.assertRaises(llm.AIError):
            self._run(client)
        self.assertEqual(len(client.calls), 3)

    def test_the_rate_limit_stops_retries(self) -> None:
        self.charge.side_effect = llm.AIRateLimitError("limit")
        client = _FakeClient(_api_error(503), '{"score": 1}')
        with self.assertRaises(llm.AIRateLimitError):
            self._run(client)
        self.assertEqual(len(client.calls), 1)

    def test_no_api_key_means_no_call(self) -> None:
        client = _FakeClient('{"score": 1}')
        with patch.object(llm, "get_api_key", return_value=""):
            with self.assertRaises(llm.AIConfigError):
                self._run(client)
        self.assertEqual(client.calls, [])

    def test_attempts_are_configurable_but_bounded(self) -> None:
        for value, expected in (("1", 1), ("99", 5), ("junk", 3)):
            with self.subTest(value=value), patch.dict(os.environ, {"GEMINI_MAX_ATTEMPTS": value}):
                self.assertEqual(llm.max_attempts(), expected)


class ClientConfigTests(unittest.TestCase):
    def test_sdk_retries_are_off(self) -> None:
        llm._client.cache_clear()
        self.addCleanup(llm._client.cache_clear)
        with patch("google.genai.Client") as client_cls:
            llm._client("key")
        options = client_cls.call_args.kwargs["http_options"]
        self.assertIsInstance(options, types.HttpOptions)
        self.assertEqual(options.retry_options.attempts, 1)
        self.assertGreater(options.timeout, 0)

    def test_default_models(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEMINI_MODEL", None)
            os.environ.pop("GEMINI_FALLBACK_MODEL", None)
            self.assertEqual(llm.models(), [llm.DEFAULT_MODEL, llm.DEFAULT_FALLBACK_MODEL])
        with patch.dict(os.environ, {"GEMINI_MODEL": "models/x", "GEMINI_FALLBACK_MODEL": "x"}):
            self.assertEqual(llm.models(), ["x"])


if __name__ == "__main__":
    unittest.main()

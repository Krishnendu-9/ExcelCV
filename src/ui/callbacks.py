"""Widget callbacks that cannot take the page down with them.

Streamlit runs on_click and on_change callbacks before the script, outside any guard the
script sets up, so an exception in one replaced the whole page with Streamlit's error: no
header, no nav links, and only a reload, which signs the user out, to get away. Every
callback is wrapped in safe_callback(), which logs the traceback and queues a toast that
the same run shows (tests/test_run_failures.py checks that each callback is wrapped).
"""

from __future__ import annotations

import functools
import logging
from typing import Any, Callable, TypeVar

import streamlit as st

_logger = logging.getLogger(__name__)

CALLBACK_ERROR_MESSAGE = "That action did not work. Please try again."

F = TypeVar("F", bound=Callable[..., Any])


def safe_callback(fn: F) -> F:
    """*fn*, with any exception logged and shown to the user as a toast."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception:
            _logger.exception("Widget callback %s raised", fn.__qualname__)
            st.session_state["ui_toast"] = {"message": CALLBACK_ERROR_MESSAGE, "icon": "⚠️"}
            return None

    return wrapper  # type: ignore[return-value]

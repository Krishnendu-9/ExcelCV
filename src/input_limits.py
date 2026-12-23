"""Size caps on CV, job description and file input, shared by every feature.

Everything accepted is sent to the model whole, so these caps are also the prompt caps.
Text over a cap is rejected with a message, never silently cut.
"""

from src.config import MAX_FILE_BYTES, env_int

# Default CV cap: the text of four A4 pages packed edge to edge at 10 pt, which no real
# resume reaches. Derivation (the values marked "est." are estimates, not measurements):
#   A4 is 595 x 842 pt; with 0.5 in (36 pt) margins the text area is 523 x 770 pt.
#   At 10 pt with an average glyph width of ~0.5 em (est., proportional sans incl.
#   spaces) that is 104 chars per line; at 1.2 line height (est.), 64 lines.
#   104 * 64 = 6,656 chars for a completely full page: an upper bound, since headings,
#   spacing and short lines leave real pages well under it.
#   Four pages (est.: allows a senior three-page resume with room to spare) = 26,624.
_DENSE_PAGE_CHARS = 104 * 64
DEFAULT_MAX_CV_INPUT_CHARS = 4 * _DENSE_PAGE_CHARS
_MAX_CV_INPUT_CHARS = env_int("GEMINI_MAX_CV_CHARS", DEFAULT_MAX_CV_INPUT_CHARS, 2000)
_MAX_JD_INPUT_CHARS = env_int("GEMINI_MAX_JD_CHARS", 40000, 1000)


def _file_size_cap() -> int:
    """Return the file-size guardrail, never above the app's upload cap.

    Streamlit's maxUploadSize and config.MAX_FILE_BYTES (both 2 MB) reject larger files
    before analysis runs, so a higher value here would be unreachable.
    GEMINI_MAX_FILE_SIZE_BYTES can only lower it.
    """
    return min(env_int("GEMINI_MAX_FILE_SIZE_BYTES", MAX_FILE_BYTES, 1), MAX_FILE_BYTES)


_MAX_FILE_SIZE_BYTES = _file_size_cap()


def max_jd_input_chars() -> int:
    """Return the configured job-description cap (GEMINI_MAX_JD_CHARS)."""
    return _MAX_JD_INPUT_CHARS


def validate_job_description_length(job_desc: str) -> None:
    """Raise ValueError when a job description exceeds GEMINI_MAX_JD_CHARS."""
    if len(job_desc or "") > _MAX_JD_INPUT_CHARS:
        raise ValueError(
            f"Job description is too large ({len(job_desc)} chars). "
            f"Please keep it to {_MAX_JD_INPUT_CHARS} characters or fewer."
        )


def max_cv_input_chars() -> int:
    """Return the configured CV cap (GEMINI_MAX_CV_CHARS)."""
    return _MAX_CV_INPUT_CHARS


def validate_cv_length(cv_text: str) -> None:
    """Raise ValueError when CV text exceeds GEMINI_MAX_CV_CHARS."""
    if len(cv_text or "") > _MAX_CV_INPUT_CHARS:
        raise ValueError(
            f"CV content is too large ({len(cv_text)} chars). "
            f"Please keep it to {_MAX_CV_INPUT_CHARS} characters or fewer."
        )


def validate_analysis_inputs(cv_text: str, job_desc: str, file_size_bytes: int) -> None:
    validate_cv_length(cv_text)
    validate_job_description_length(job_desc)
    if file_size_bytes and file_size_bytes > _MAX_FILE_SIZE_BYTES:
        raise ValueError(
            f"Uploaded file is too large ({file_size_bytes} bytes). "
            f"Maximum supported size is {_MAX_FILE_SIZE_BYTES} bytes."
        )

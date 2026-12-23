"""AI generation logic for cover letters.

Gemini returns the letter as schema-checked JSON (see CoverLetterPayload) through the
shared client in src/llm.py, which bounds and meters every API call.
"""

from __future__ import annotations

from typing import Any, Dict, List

from pydantic import BaseModel

from src import llm, prompt_fence
from src.cover_letter.models import CoverLetterDraft, CoverLetterRequest
from src.cover_letter.validators import (
    MAX_ADDITIONAL_INFO_CHARS,
    MAX_APPLICATION_SOURCE_CHARS,
    MAX_CANDIDATE_NAME_CHARS,
    MAX_COMPANY_NAME_CHARS,
    MAX_JOB_TITLE_CHARS,
    validate_draft_quality,
    validate_text_field_lengths,
)
from src.input_limits import (
    max_cv_input_chars,
    max_jd_input_chars,
    validate_cv_length,
    validate_job_description_length,
)


class CoverLetterPayload(BaseModel):
    subject: str
    greeting: str
    paragraphs: List[str]
    closing: str
    signature_name: str


COVER_LETTER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "subject": {"type": "string"},
        "greeting": {"type": "string"},
        "paragraphs": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
        "closing": {"type": "string"},
        "signature_name": {"type": "string"},
    },
    "required": ["subject", "greeting", "paragraphs", "closing", "signature_name"],
    "additionalProperties": False,
}


def _build_prompt(req: CoverLetterRequest, delimiter: str = "") -> str:
    """Build the cover-letter prompt, fencing the CV and JD with a random delimiter.

    A fresh delimiter is generated per call unless one is passed (tests pass one).
    """
    delimiter = delimiter or prompt_fence.new_delimiter()
    jd_text = (
        prompt_fence.sanitize_untrusted(
            req.job_description, max_jd_input_chars(), delimiter=delimiter
        )
        or "Not provided."
    )
    # The short fields are validated in generate_cover_letter_draft(); slicing here only
    # keeps the prompt bounded if the builder is ever called without that check.
    job_title = req.job_title.strip()[:MAX_JOB_TITLE_CHARS]
    company_name = req.company_name.strip()[:MAX_COMPANY_NAME_CHARS]
    candidate_name = req.candidate_name.strip()[:MAX_CANDIDATE_NAME_CHARS]
    add_text = req.additional_information.strip()[:MAX_ADDITIONAL_INFO_CHARS] or "Not provided."
    source_text = req.application_source.strip()[:MAX_APPLICATION_SOURCE_CHARS] or "Not provided."
    # Same rule as the analysis prompt: the prompt cap is the validation cap, so an
    # accepted CV reaches the model whole and a longer one is rejected, never cut.
    cv_text = prompt_fence.sanitize_untrusted(
        req.cv_text, max_cv_input_chars(), delimiter=delimiter
    )
    name_line = candidate_name or "Candidate"
    untrusted_notice = prompt_fence.untrusted_input_notice(delimiter)
    jd_block = prompt_fence.fence("JOB_DESCRIPTION", jd_text, delimiter)
    cv_block = prompt_fence.fence("CV", cv_text, delimiter)

    return f"""
You are an expert career writing assistant.
Write a professional, personalized cover letter.

OUTPUT FIELDS (the response schema enforces the shape):
- subject: "Subject: Application for <Job Title> Position"
- greeting: for example "Dear Hiring Manager,"
- paragraphs: three to five paragraphs of plain prose
- closing: for example "Sincerely,"
- signature_name: "{name_line}"

RULES:
1. Keep letter between 280 and 420 words.
2. Use natural, human tone (not robotic), business professional.
3. Use CV evidence; do not invent fake facts.
4. If Job Description is provided, tailor strongly to it.
5. If Additional Information is provided, include it naturally.
6. If Application Source is provided, add exactly one concise sentence in the opening about it.
7. If Application Source is not provided, do NOT mention "as advertised on..." or any source sentence.
8. NEVER include placeholders like [Company Address], [Platform], <...>.
9. Do not use markdown, bullet points, or headings in paragraphs.

INPUTS:
- Candidate Name: {candidate_name or "Not provided"}
- Job Title: {job_title}
- Company Name: {company_name}
- Application Source: {source_text}
- Additional Information: {add_text}
- Job Description and CV Text: in the fenced blocks below.

{untrusted_notice}

{jd_block}

{cv_block}
"""


def generate_cover_letter_draft(req: CoverLetterRequest) -> CoverLetterDraft:
    """Generate a structured cover letter draft using Gemini.

    Raises ValueError for input problems and llm.AIError (a RuntimeError) when Gemini
    cannot produce a letter; both messages are safe to show a user.
    """
    # Same GEMINI_MAX_CV_CHARS / GEMINI_MAX_JD_CHARS caps as CV analysis, checked
    # before any API setup.
    validate_cv_length(req.cv_text)
    validate_job_description_length(req.job_description)
    validate_text_field_lengths(
        job_title=req.job_title,
        company_name=req.company_name,
        application_source=req.application_source,
        additional_information=req.additional_information,
    )
    # Every Gemini call is metered by the same limits; charged after the free length
    # checks so a rejected input never spends a slot.
    llm.charge_ai_call()
    payload = llm.generate_json(
        _build_prompt(req),
        CoverLetterPayload,
        json_schema=COVER_LETTER_SCHEMA,
        temperature=0.35,
    )

    subject = payload.subject.strip()
    greeting = payload.greeting.strip() or "Dear Hiring Manager,"
    paragraphs = [p.strip() for p in payload.paragraphs if p.strip()]
    closing = payload.closing.strip() or "Sincerely,"
    signature_name = payload.signature_name.strip() or req.candidate_name.strip()

    validate_draft_quality(
        subject=subject,
        greeting=greeting,
        paragraphs=paragraphs,
        closing=closing,
        signature_name=signature_name,
    )

    return CoverLetterDraft(
        subject=subject,
        greeting=greeting,
        paragraphs=paragraphs,
        closing=closing,
        signature_name=signature_name,
    )

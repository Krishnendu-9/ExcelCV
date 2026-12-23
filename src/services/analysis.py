"""The CV analysis pipeline.

analyze_cv() scores a CV against a job description. Every score and every list on the
report (strengths, gaps, keywords, suggestions) is computed in code by
src/services/scoring.py, so the same inputs always give the same result and each number
can be traced to the rule that produced it. Text inside the CV cannot change a score,
because no model output feeds one.

Gemini adds one optional thing: three subscores (skills alignment, experience
alignment, ATS readiness) for the downloadable reports, requested as schema-checked
JSON through src/llm.py. If Gemini is not configured, rate limited, over quota or
returns something invalid, the analysis still succeeds; the subscores are None and
ai_status says why, and the reports print "unavailable" rather than a made-up number.
"""

import logging
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from src import llm, prompt_fence, rate_limit
from src.client_identity import client_ip
from src.config import env_int
from src.input_limits import (
    max_cv_input_chars,
    max_jd_input_chars,
    validate_analysis_inputs,
)
from src.services.scoring import (
    build_jd_skill_matrix,
    calculate_ats_essentials,
    calculate_ats_parse_rate,
    calculate_bullets_consistency,
    calculate_contact_info,
    calculate_file_name_quality,
    calculate_final_score_breakdown,
    calculate_quantifying_impact,
    calculate_repetition,
    calculate_sections,
    calculate_sections_order,
    calculate_spelling_grammar,
    calculate_tailoring,
    generate_section_rewrite_recommendations,
    get_metric_status,
    normalize_score,
)
from src.services.scoring_constants import (
    QUANTIFYING_IMPACT_THRESHOLDS,
    REPETITION_THRESHOLDS,
    SPELLING_GRAMMAR_THRESHOLDS,
)

logger = logging.getLogger(__name__)

SUBSCORE_KEYS = ("skills_alignment", "experience_alignment", "ats_readiness")

_ANALYSIS_MAX_OUTPUT_TOKENS = env_int("GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS", 1024, 256)
# Analyses per user (or guest session) and per client address in one window. They are
# CPU work even without Gemini, so they are limited separately from AI calls.
_ANALYSIS_WINDOW_SECONDS = 60
_ANALYSES_PER_ACTOR = env_int("ANALYSIS_MAX_PER_MINUTE", 30, 1)
_ANALYSES_PER_CLIENT = env_int("ANALYSIS_MAX_PER_MINUTE_PER_CLIENT", 60, 1)


class AISubscores(BaseModel):
    """The only thing the analysis asks Gemini for."""

    skills_alignment: int = Field(ge=0, le=100)
    experience_alignment: int = Field(ge=0, le=100)
    ats_readiness: int = Field(ge=0, le=100)


AI_SUBSCORES_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {key: {"type": "integer", "minimum": 0, "maximum": 100} for key in SUBSCORE_KEYS},
    "required": list(SUBSCORE_KEYS),
    "additionalProperties": False,
}


def charge_analysis() -> None:
    """Count one analysis against the per-actor and per-client limits, or raise."""
    window = _ANALYSIS_WINDOW_SECONDS
    for key, limit in (
        (f"analysis:{llm._actor_key()}", rate_limit.Limit(_ANALYSES_PER_ACTOR, window)),
        (f"analysis:client:{client_ip()}", rate_limit.Limit(_ANALYSES_PER_CLIENT, window)),
    ):
        decision = rate_limit.hit(key, limit)
        if not decision.allowed:
            raise rate_limit.RateLimitExceeded(
                "Too many analyses in a short time. "
                f"Please wait about {decision.retry_after} seconds and try again."
            )


def build_subscores_prompt(cv_text: str, job_desc: str, delimiter: str = "") -> str:
    """Build the subscore prompt, fencing the untrusted CV and JD with a random delimiter.

    A fresh delimiter is generated per call unless one is passed (tests pass one).
    """
    delimiter = delimiter or prompt_fence.new_delimiter()
    # The prompt caps are the validation caps: text that passes validate_analysis_inputs
    # reaches the model whole, and text over a cap is rejected with a message rather than
    # silently cut.
    job_desc_prompt = prompt_fence.sanitize_untrusted(
        job_desc, max_jd_input_chars(), delimiter=delimiter
    )
    cv_text_prompt = prompt_fence.sanitize_untrusted(
        cv_text, max_cv_input_chars(), delimiter=delimiter
    )
    untrusted_notice = prompt_fence.untrusted_input_notice(delimiter)
    job_desc_block = prompt_fence.fence("JOB_DESCRIPTION", job_desc_prompt, delimiter)
    cv_block = prompt_fence.fence("CV", cv_text_prompt, delimiter)

    return f"""You are an experienced technical recruiter. Rate how well the CV fits the job
description on three scales, each an integer from 0 to 100:

- skills_alignment: how many of the skills the job asks for the CV shows evidence of,
  counting clearly transferable skills.
- experience_alignment: how closely the candidate's roles, seniority and achievements
  match the responsibilities in the job description.
- ats_readiness: how well an applicant tracking system could parse the CV text: clear
  section headings, plain structure, the job's key terms present.

Base every score only on the text below. Be balanced: 50 means a partial fit.

{untrusted_notice}

{job_desc_block}

{cv_block}
"""


def _ai_subscores(cv_text: str, job_desc: str) -> tuple[Dict[str, Optional[int]], Dict[str, Any]]:
    """Ask Gemini for the three subscores. Never raises: failures become ai_status."""
    empty: Dict[str, Optional[int]] = {key: None for key in SUBSCORE_KEYS}
    try:
        llm.charge_ai_call()
        result = llm.generate_json(
            build_subscores_prompt(cv_text, job_desc),
            AISubscores,
            json_schema=AI_SUBSCORES_SCHEMA,
            temperature=0.0,
            max_output_tokens=_ANALYSIS_MAX_OUTPUT_TOKENS,
        )
    except llm.AIError as exc:
        logger.info("AI subscores unavailable: %s", exc)
        return empty, {"available": False, "message": str(exc)}
    except Exception:
        logger.exception("AI subscores failed unexpectedly")
        return empty, {"available": False, "message": "The AI assessment failed."}
    return result.model_dump(), {"available": True, "message": ""}


def _as_dict(value: Any) -> Dict[str, Any]:
    """Return a dict or an empty dict when value is not a dict."""
    return value if isinstance(value, dict) else {}


def _merge_unique_items(primary: List[str], secondary: List[str], limit: int = 40) -> List[str]:
    """Merge two ordered string lists, preserving order and removing duplicates."""
    out: List[str] = []
    for item in [*primary, *secondary]:
        text = str(item).strip()
        if not text or text in out:
            continue
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _is_informative_term(value: str) -> bool:
    """Return True for terms that are meaningful enough for insights display."""
    text = str(value or "").strip().lower()
    if not text:
        return False
    if len(text) < 4:
        return False
    generic = {
        "role",
        "team",
        "work",
        "skill",
        "skills",
        "project",
        "projects",
        "manager",
        "management",
        "experience",
        "developer",
        "engineer",
        "required",
        "requiring",
        "requirement",
        "requirements",
        "responsibility",
        "responsibilities",
        "qualification",
        "qualifications",
        "candidate",
    }
    return text not in generic


def _is_noise_keyword(value: str) -> bool:
    """Return True for non-skill boilerplate tokens often present in JD prose."""
    text = str(value or "").strip().lower()
    noise = {
        "role",
        "required",
        "requiring",
        "requirement",
        "requirements",
        "responsibility",
        "responsibilities",
        "qualification",
        "qualifications",
        "candidate",
    }
    return text in noise


def _normalize_gap_term(value: str) -> str:
    """Normalize skill/keyword text for overlap checks."""
    text = str(value or "").strip().lower()
    if not text:
        return ""
    # Remove explanatory suffixes like "(partial evidence)".
    text = re.sub(r"\s*\(.*?\)\s*", " ", text)
    text = re.sub(r"[^a-z0-9\+\#/\.\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _keyword_overlaps_skills(keyword: str, skills: List[str]) -> bool:
    """Return True when a keyword is effectively already covered by skill gaps."""
    k_norm = _normalize_gap_term(keyword)
    if not k_norm:
        return False
    for skill in skills:
        s_norm = _normalize_gap_term(skill)
        if not s_norm:
            continue
        if k_norm == s_norm:
            return True
        if len(k_norm) >= 5 and k_norm in s_norm:
            return True
        if len(s_norm) >= 5 and s_norm in k_norm:
            return True
    return False


def _derive_deterministic_insight_fallbacks(
    *,
    ats_parse_rate: int,
    sections_score: int,
    contact_info: Dict[str, Any],
    tailoring_score: int,
    has_job_description: bool,
    tailoring_details: Dict[str, Any],
    jd_skill_matrix: List[Dict[str, str]],
    rewrite_recommendations: List[Dict[str, str]],
    quant_score: int,
    repetition_score: int,
    spelling_score: int,
    bullets_score: int,
) -> Dict[str, List[str]]:
    """Build evidence-based insight lists from CV/JD signals."""
    strengths: List[str] = []
    missing_skills: List[str] = []
    missing_keywords: List[str] = []
    suggestions: List[str] = []

    found_matrix_terms: List[str] = []
    missing_matrix_terms: List[str] = []
    partial_matrix_terms: List[str] = []
    found_evidence: Dict[str, str] = {}
    partial_evidence: Dict[str, str] = {}
    for row in jd_skill_matrix:
        status = str(row.get("status", "")).strip().lower()
        skill = str(row.get("skill", "")).strip()
        evidence = str(row.get("evidence", "")).strip()
        if not skill:
            continue
        if not _is_informative_term(skill):
            continue
        if status == "found" and skill not in found_matrix_terms:
            found_matrix_terms.append(skill)
            if evidence and "no direct evidence" not in evidence.lower():
                found_evidence[skill] = evidence
        elif status == "missing" and skill not in missing_matrix_terms:
            missing_matrix_terms.append(skill)
        elif status == "partial" and skill not in partial_matrix_terms:
            partial_matrix_terms.append(skill)
            if evidence and "no direct evidence" not in evidence.lower():
                partial_evidence[skill] = evidence

    if has_job_description and found_matrix_terms:
        strengths.append("Matched JD skills: " + ", ".join(found_matrix_terms[:5]) + ".")
        for skill in found_matrix_terms[:2]:
            evidence = found_evidence.get(skill, "")
            if evidence:
                strengths.append(f'{skill}: evidence in CV - "{evidence}".')
    elif has_job_description and partial_matrix_terms:
        strengths.append(
            "Related JD exposure (partial): " + ", ".join(partial_matrix_terms[:4]) + "."
        )
    elif has_job_description:
        matched_from_tailoring = [
            str(x).strip()
            for x in tailoring_details.get("matched_skills", [])
            if str(x).strip() and _is_informative_term(str(x).strip())
        ][:4]
        if matched_from_tailoring:
            strengths.append(
                "Some role-relevant overlap detected: " + ", ".join(matched_from_tailoring) + "."
            )
        else:
            strengths.append("No strong JD-specific strengths found yet for this role.")
    if ats_parse_rate >= 80:
        strengths.append(f"Text extraction is strong ({ats_parse_rate}/100).")
    if sections_score >= 80:
        strengths.append(f"Section structure is solid ({sections_score}/100).")
    if int(contact_info.get("score", 0) or 0) >= 67:
        strengths.append(
            f"Contact completeness is good ({int(contact_info.get('score', 0) or 0)}/100)."
        )
    if has_job_description and tailoring_score >= 75:
        strengths.append(f"Overall JD alignment is strong ({tailoring_score}/100).")
    jd_specificity = tailoring_details.get("jd_specificity", {})
    if isinstance(jd_specificity, dict) and str(jd_specificity.get("status", "")).lower() == "low":
        suggestions.append(
            "The provided job description looks very short/generic. Paste a fuller JD (responsibilities + skills) for accurate tailoring."
        )
    role_baseline = tailoring_details.get("role_baseline", {})
    if isinstance(role_baseline, dict):
        baseline_missing = [
            str(x).strip()
            for x in role_baseline.get("missing", [])
            if str(x).strip() and _is_informative_term(str(x).strip())
        ]
        for skill in baseline_missing:
            if skill not in missing_skills:
                missing_skills.append(skill)
            if len(missing_skills) >= 12:
                break

    for skill in missing_matrix_terms:
        if skill not in missing_skills:
            missing_skills.append(skill)
        if len(missing_skills) >= 12:
            break

    for skill in partial_matrix_terms:
        if skill in missing_skills:
            continue
        evidence = partial_evidence.get(skill, "")
        if evidence:
            missing_skills.append(f'{skill} (partial: "{evidence}")')
        else:
            missing_skills.append(f"{skill} (partial evidence)")
        if len(missing_skills) >= 12:
            break

    mk = tailoring_details.get("missing_keywords", [])
    if isinstance(mk, list):
        for item in mk:
            token = str(item).strip()
            if _is_noise_keyword(token):
                continue
            if _keyword_overlaps_skills(token, missing_skills):
                continue
            if token and token not in missing_keywords:
                missing_keywords.append(token)
            if len(missing_keywords) >= 20:
                break

    # Final fallback: use informative missing keywords as skill gaps.
    if len(missing_skills) < 2 and has_job_description:
        for token in missing_keywords:
            if not _is_informative_term(token):
                continue
            if token in missing_skills:
                continue
            missing_skills.append(token)
            if len(missing_skills) >= 12:
                break

    for rec in rewrite_recommendations[:4]:
        rationale = str(rec.get("rationale", "")).strip()
        if not rationale:
            continue
        text = f"Improve experience bullets: {rationale}."
        if text not in suggestions:
            suggestions.append(text)

    if missing_skills:
        suggestions.append(
            "Add concrete role-specific evidence for these JD skills: "
            + ", ".join(missing_skills[:4])
            + "."
        )
    if missing_keywords:
        suggestions.append(
            "Naturally include missing JD keywords in relevant bullets: "
            + ", ".join(missing_keywords[:5])
            + "."
        )
    if has_job_description and tailoring_score < 70 and missing_skills:
        suggestions.append(
            f"JD alignment is currently {tailoring_score}/100. Prioritize closing the top missing skills first."
        )
    if quant_score < 70:
        suggestions.append(
            f"Quantifying Impact is low ({quant_score}/100). Add measurable outcomes (%, counts, time, revenue)."
        )
    if repetition_score < 80:
        suggestions.append(
            f"Repetition score is {repetition_score}/100. Reduce repeated wording and vary action verbs."
        )
    if spelling_score < 90:
        suggestions.append(
            f"Formatting & Punctuation is {spelling_score}/100. Fix spacing, capitals, bullet styles and line endings for a cleaner layout."
        )
    if bullets_score < 80:
        suggestions.append(
            f"Bullets Consistency is {bullets_score}/100. Keep bullets concise and impact-focused."
        )

    return {
        "strengths": _merge_unique_items(strengths, [], limit=8),
        "missing_skills": _merge_unique_items(missing_skills, [], limit=12),
        "missing_keywords": _merge_unique_items(missing_keywords, [], limit=20),
        "suggestions": _merge_unique_items(suggestions, [], limit=12),
    }


def analyze_cv(
    cv_text: str,
    job_desc: str,
    file_name: str = "",
    file_size_bytes: int = 0,
    *,
    with_ai: bool = True,
) -> Dict[str, Any]:
    """Score *cv_text* against *job_desc* and return the JSON-friendly analysis dict.

    Order matters: input caps first (a rejected input costs nothing), then the analysis
    rate limit, then the computed metrics, then the optional Gemini subscores.
    with_ai=False skips Gemini (comparisons, whose ranking uses computed scores only).
    """
    if not cv_text or not cv_text.strip():
        raise ValueError("CV text is empty. Please upload a readable PDF or DOCX CV.")
    validate_analysis_inputs(cv_text, job_desc, file_size_bytes)
    charge_analysis()

    # Text Extraction (stored as ats_parse_rate): purely programmatic
    ats_parse_rate = calculate_ats_parse_rate(cv_text)

    # Quantifying Impact: purely programmatic
    quant_prog_score, quant_prog_data = calculate_quantifying_impact(cv_text)
    quant_score = quant_prog_score
    quant_details = quant_prog_data["details"]
    quant_status = get_metric_status(quant_score, *QUANTIFYING_IMPACT_THRESHOLDS)

    # Repetition: purely programmatic
    rep_prog_score, rep_prog_data = calculate_repetition(cv_text)
    rep_score = rep_prog_score
    rep_details = rep_prog_data["details"]
    rep_status = get_metric_status(rep_score, *REPETITION_THRESHOLDS)

    # Formatting & Punctuation (stored as spelling_grammar): purely programmatic
    spell_prog_score, spell_prog_data = calculate_spelling_grammar(cv_text)
    spell_score = spell_prog_score
    spell_details = spell_prog_data["details"]
    spell_status = get_metric_status(spell_score, *SPELLING_GRAMMAR_THRESHOLDS)

    # Bullets Consistency: purely programmatic (bullet-length range)
    bullets_prog_score, bullets_prog_data = calculate_bullets_consistency(cv_text)
    bullets_score = bullets_prog_score
    bullets_status = bullets_prog_data.get("status", "ok")
    bullets_details = bullets_prog_data.get("details", "")

    # Contact Information: purely programmatic
    contact_info = calculate_contact_info(cv_text)

    # Sections: purely programmatic
    sections_prog_score, sections_prog_details = calculate_sections(cv_text)
    sections_score = sections_prog_score
    section_order_score, section_order_data = calculate_sections_order(cv_text)

    # ATS Essentials: purely programmatic
    ats_prog_score, ats_prog_details = calculate_ats_essentials(cv_text, file_name, file_size_bytes)
    ats_essentials_score = ats_prog_score

    # File-name quality (purely from the file-name string we already have).
    file_name_score, file_name_data = calculate_file_name_quality(file_name)
    ats_prog_details["file_name_check"] = {"score": file_name_score, **file_name_data}

    # Use the cleaned email from contact_info (has PDF icon artifact removal)
    ci_emails = [c for c in contact_info.get("found", []) if c.get("type") == "email"]
    if ci_emails:
        clean_email = ci_emails[0].get("value", "")
        ats_prog_details["email_check"] = {
            "found": True,
            "email": clean_email,
            "is_professional": ats_prog_details.get("email_check", {}).get("is_professional", True),
        }

    # Tailoring: purely programmatic (CV vs job description keyword overlap)
    tailoring_prog_score, tailoring_prog_details = calculate_tailoring(cv_text, job_desc)
    tailoring_score = tailoring_prog_score

    # Build JD-to-skill evidence matrix.
    jd_skill_matrix = build_jd_skill_matrix(
        cv_text=cv_text,
        job_desc=job_desc,
        tailoring_details=tailoring_prog_details,
    )

    # Build section-level rewrite recommendations.
    rewrite_recommendations = generate_section_rewrite_recommendations(
        cv_text=cv_text,
        quantifying_impact_data=quant_prog_data,
        repetition_data=rep_prog_data,
    )

    has_job_description = bool(job_desc and job_desc.strip())
    fallback_insights = _derive_deterministic_insight_fallbacks(
        ats_parse_rate=ats_parse_rate,
        sections_score=sections_score,
        contact_info=contact_info,
        tailoring_score=tailoring_score,
        has_job_description=has_job_description,
        tailoring_details=tailoring_prog_details,
        jd_skill_matrix=jd_skill_matrix,
        rewrite_recommendations=rewrite_recommendations,
        quant_score=quant_score,
        repetition_score=rep_score,
        spelling_score=spell_score,
        bullets_score=bullets_score,
    )

    # Insights sections are evidence-first and deterministic so they remain
    # grounded in CV↔JD signals and do not vary randomly across model runs.
    merged_strengths = list(fallback_insights["strengths"])
    merged_missing_skills = list(fallback_insights["missing_skills"])
    merged_suggestions = list(fallback_insights["suggestions"])
    merged_missing_keywords = list(fallback_insights["missing_keywords"])

    # Compute deterministic final score with explainable breakdown.
    contact_score_val = contact_info.get("score", 0)
    score_breakdown = calculate_final_score_breakdown(
        ats_parse_rate=ats_parse_rate,
        quant_score=quant_score,
        repetition_score=rep_score,
        spelling_score=spell_score,
        tailoring_score=tailoring_score,
        sections_score=sections_score,
        ats_essentials_score=ats_essentials_score,
        contact_score=contact_score_val,
        has_job_description=has_job_description,
        bullets_consistency_score=bullets_score,
    )
    match_score = normalize_score(score_breakdown.get("final_score", 0))

    if with_ai:
        subscores, ai_status = _ai_subscores(cv_text, job_desc)
    else:
        subscores = {key: None for key in SUBSCORE_KEYS}
        ai_status = {"available": False, "message": "Not requested for comparisons."}

    return {
        "match_score": match_score,
        "strengths": merged_strengths,
        "missing_skills": merged_missing_skills,
        "suggestions": merged_suggestions,
        "missing_keywords": merged_missing_keywords,
        "subscores": subscores,
        "ai_status": ai_status,
        "content_metrics": {
            "ats_parse_rate": ats_parse_rate,
            "quantifying_impact": {
                "score": quant_score,
                "status": quant_status,
                "details": quant_details,
                "total_lines": quant_prog_data.get("total_lines", 0),
                "quantified_count": quant_prog_data.get("quantified_count", 0),
                "non_quantified_lines": quant_prog_data.get("non_quantified_lines", []),
            },
            "repetition": {
                "score": rep_score,
                "status": rep_status,
                "details": rep_details,
                "repeated_words": rep_prog_data.get("repeated_words", []),
            },
            "spelling_grammar": {
                "score": spell_score,
                "status": spell_status,
                "details": spell_details,
                "issues_list": spell_prog_data.get("issues_list", []),
            },
            "bullets_consistency": {
                "score": bullets_score,
                "status": bullets_status,
                "details": bullets_details,
                "total_bullets": bullets_prog_data.get("total_bullets", 0),
                "out_of_range": bullets_prog_data.get("out_of_range", []),
                "min_words": bullets_prog_data.get("min_words", 15),
                "max_words": bullets_prog_data.get("max_words", 45),
            },
        },
        "contact_info": contact_info,
        "sections_metrics": {
            "score": sections_score,
            "details": sections_prog_details,
            "section_order": {"score": section_order_score, **section_order_data},
        },
        "ats_essentials_metrics": {
            "score": ats_essentials_score,
            "details": ats_prog_details,
        },
        "tailoring_metrics": {
            "score": tailoring_score,
            "details": tailoring_prog_details,
        },
        "score_breakdown": score_breakdown,
    }

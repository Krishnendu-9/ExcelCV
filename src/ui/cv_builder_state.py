"""The resume builder's session state: defaults, the mirror that keeps fields
across pages, loading a saved CV and collecting the form back into CV data."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

import streamlit as st

from src.colour import css_hex
from src.database import CV
from src.ui.cv_builder_constants import (
    CVB_INIT_FLAG_KEYS,
    CVB_PERSIST_BASE_KEYS,
    CVR_SECTION_ORDER,
    LEGACY_SECTION_ORDER_V2,
    SECTION_IDS,
)
from src.ui.cv_builder_value_utils import (
    _coerce_bool,
    _default_zoom_for_template,
    _normalize_section_order,
    _normalize_section_visibility,
    _normalize_template,
    _safe_float,
    _safe_int,
)

DEFAULT_ACCENT = "#2563eb"


def _normalize_builder_tuning_state() -> None:
    ss = st.session_state
    ss["cvb_accent_color"] = css_hex(ss.get("cvb_accent_color"), DEFAULT_ACCENT)
    ss["cvb_font_size"] = max(8, min(16, _safe_int(ss.get("cvb_font_size", 11), 11)))
    ss["cvb_line_height"] = max(1.0, min(2.0, _safe_float(ss.get("cvb_line_height", 1.4), 1.4)))
    ss["cvb_entry_spacing"] = max(0, min(24, _safe_int(ss.get("cvb_entry_spacing", 8), 8)))
    ss["cvb_show_icons"] = _coerce_bool(ss.get("cvb_show_icons", True), True)
    default_zoom = _default_zoom_for_template(ss.get("cvb_template"))
    ss["cvb_zoom"] = max(35, min(100, _safe_int(ss.get("cvb_zoom", default_zoom), default_zoom)))


def _clear_link_query_params() -> None:
    for qk in list(st.query_params.keys()):
        if str(qk).startswith("cvb_lurl_"):
            st.query_params.pop(qk, None)


def _query_param_str(name: str) -> str | None:
    """Return a query param as a trimmed string, or None if not present."""
    try:
        params = st.query_params
    except Exception:
        return None
    try:
        raw = params.get(name, None)
    except Exception:
        return None
    if raw is None:
        return None
    if isinstance(raw, list):
        raw = raw[-1] if raw else None
    if raw is None:
        return None
    return str(raw).strip()


def _rerun_resume_builder() -> None:
    """Rerun while pinning the active route to Resume Builder."""
    st.session_state["page"] = "resume-builder"
    current = dict(st.query_params.to_dict())
    target = dict(current)
    target["page"] = "resume-builder"
    target.pop("next", None)
    if target != current:
        st.query_params.from_dict(target)
    st.rerun()


def _copy_state_value(value: object) -> object:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, list):
        return list(value)
    return value


def _persistable_dynamic_keys(ss: Mapping[Any, Any]) -> set[str]:
    keys: set[str] = set()
    for sid in SECTION_IDS:
        keys.add(f"cvb_section_open_{sid}")

    for eid in ss.get("cvb_exp_ids", []):
        keys.update(
            {
                f"cvb_exp_role_{eid}",
                f"cvb_exp_company_{eid}",
                f"cvb_exp_loc_{eid}",
                f"cvb_exp_start_{eid}",
                f"cvb_exp_end_{eid}",
                f"cvb_exp_curr_{eid}",
                f"cvb_exp_desc_{eid}",
                f"cvb_exp_visible_{eid}",
                f"cvb_exp_bcount_{eid}",
            }
        )
        bcount = max(1, _safe_int(ss.get(f"cvb_exp_bcount_{eid}", 1), 1))
        for i in range(bcount):
            keys.add(f"cvb_exp_b_{eid}_{i}")

    for eid in ss.get("cvb_edu_ids", []):
        keys.update(
            {
                f"cvb_edu_inst_{eid}",
                f"cvb_edu_degree_{eid}",
                f"cvb_edu_field_{eid}",
                f"cvb_edu_loc_{eid}",
                f"cvb_edu_start_{eid}",
                f"cvb_edu_end_{eid}",
                f"cvb_edu_curr_{eid}",
                f"cvb_edu_desc_{eid}",
                f"cvb_edu_gpa_{eid}",
                f"cvb_edu_visible_{eid}",
            }
        )

    for sid in ss.get("cvb_skill_ids", []):
        keys.update({f"cvb_skill_item_{sid}", f"cvb_skill_visible_{sid}"})

    for pid in ss.get("cvb_proj_ids", []):
        keys.update(
            {
                f"cvb_proj_name_{pid}",
                f"cvb_proj_role_{pid}",
                f"cvb_proj_desc_{pid}",
                f"cvb_proj_tech_{pid}",
                f"cvb_proj_link_{pid}",
                f"cvb_proj_link_url_{pid}",
                f"cvb_proj_start_{pid}",
                f"cvb_proj_end_{pid}",
                f"cvb_proj_visible_{pid}",
            }
        )

    for lid in ss.get("cvb_lang_ids", []):
        keys.update({f"cvb_lang_name_{lid}", f"cvb_lang_prof_{lid}", f"cvb_lang_visible_{lid}"})

    for cid in ss.get("cvb_cert_ids", []):
        keys.update(
            {
                f"cvb_cert_name_{cid}",
                f"cvb_cert_issuer_{cid}",
                f"cvb_cert_date_{cid}",
                f"cvb_cert_link_{cid}",
                f"cvb_cert_link_url_{cid}",
                f"cvb_cert_visible_{cid}",
            }
        )
    return keys


BUILDER_MIRROR_KEY = "cvb_state_mirror_v1"


def protect_builder_widget_state() -> None:
    """Preserve builder data even when widgets are temporarily not mounted.

    Runs on builder pages, and from app.py on every run of a session that has used the
    builder, so an edit sent with the click that leaves the builder is kept.
    """
    ss = st.session_state
    mirror_key = BUILDER_MIRROR_KEY
    mirror = ss.get(mirror_key, {})
    if not isinstance(mirror, dict):
        mirror = {}

    protected_keys = set(CVB_PERSIST_BASE_KEYS)
    protected_keys.update(_persistable_dynamic_keys(ss))

    for key in list(mirror.keys()):
        if key not in protected_keys:
            mirror.pop(key, None)

    for key in protected_keys:
        if key not in ss and key in mirror:
            ss[key] = _copy_state_value(mirror[key])

    for key in protected_keys:
        if key in ss:
            value = _copy_state_value(ss[key])
            # Re-assigning keeps values from being dropped during Streamlit widget cleanup.
            ss[key] = value
            mirror[key] = _copy_state_value(value)

    ss[mirror_key] = mirror


def _init_builder() -> None:
    # Put back the fields Streamlit dropped while another page was showing, before the
    # defaults below can fill them with "".
    protect_builder_widget_state()
    defaults: dict = {
        "cvb_cv_title": "My Resume",
        "cvb_template": "classic",
        "cvb_loaded_cv_id": None,
        "cvb_last_saved": None,
        "cvb_show_import": False,
        "cvb_accent_color": "#2563eb",
        "cvb_font": "System Sans",
        "cvb_font_size": 11,
        "cvb_line_height": 1.4,
        "cvb_entry_spacing": 8,
        "cvb_show_icons": True,
        "cvb_zoom": 100,
        "cvb_section_order": list(SECTION_IDS),
        "cvb_section_visibility": {sid: True for sid in SECTION_IDS},
        "cvb_full_name": "",
        "cvb_prof_title": "",
        "cvb_email": "",
        "cvb_phone": "",
        "cvb_location": "",
        "cvb_website": "",
        "cvb_linkedin": "",
        "cvb_github": "",
        "cvb_website_url": "",
        "cvb_linkedin_url": "",
        "cvb_github_url": "",
        "cvb_summary": "",
        "cvb_exp_ids": [],
        "cvb_edu_ids": [],
        "cvb_proj_ids": [],
        "cvb_cert_ids": [],
        "cvb_lang_ids": [],
        "cvb_skill_ids": [],
        "cvb_interests": [],
        "cvb_interest_ctr": 0,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v.copy() if isinstance(v, (dict, list)) else v
    st.session_state["cvb_template"] = _normalize_template(st.session_state.get("cvb_template"))
    st.session_state["cvb_section_order"] = _normalize_section_order(
        st.session_state.get("cvb_section_order")
    )
    if st.session_state["cvb_section_order"] == SECTION_IDS:
        st.session_state["cvb_section_order"] = list(CVR_SECTION_ORDER)
    if "cvb_sidebar_layout_v2_migrated" not in st.session_state:
        st.session_state["cvb_section_order"] = list(CVR_SECTION_ORDER)
        st.session_state["cvb_sidebar_layout_v2_migrated"] = True
    if "cvb_sidebar_layout_v3_migrated" not in st.session_state:
        current_order = st.session_state.get("cvb_section_order", [])
        if list(current_order) == _normalize_section_order(LEGACY_SECTION_ORDER_V2):
            st.session_state["cvb_section_order"] = list(CVR_SECTION_ORDER)
        st.session_state["cvb_sidebar_layout_v3_migrated"] = True
    if "cvb_zoom_default_v4_migrated" not in st.session_state:
        current_zoom = _safe_int(st.session_state.get("cvb_zoom", 65), 65)
        if current_zoom in (45, 75, 95):
            st.session_state["cvb_zoom"] = _default_zoom_for_template(
                st.session_state.get("cvb_template", "classic")
            )
        st.session_state["cvb_zoom_default_v4_migrated"] = True
    if "cvb_zoom_default_v5_migrated" not in st.session_state:
        current_zoom = _safe_int(st.session_state.get("cvb_zoom", 100), 100)
        if current_zoom in (65, 90):
            st.session_state["cvb_zoom"] = 100
        st.session_state["cvb_zoom_default_v5_migrated"] = True
    if "cvb_exp_default_seed_v1" not in st.session_state:
        if not st.session_state.get("cvb_exp_ids"):
            eid = str(uuid.uuid4())
            st.session_state["cvb_exp_ids"] = [eid]
            st.session_state[f"cvb_exp_bcount_{eid}"] = 1
            st.session_state[f"cvb_exp_b_{eid}_0"] = ""
            st.session_state[f"cvb_exp_curr_{eid}"] = False
            st.session_state[f"cvb_exp_desc_{eid}"] = ""
            st.session_state[f"cvb_exp_visible_{eid}"] = True
        st.session_state["cvb_exp_default_seed_v1"] = True
    if "cvb_sections_open_default_v1" not in st.session_state:
        for sid in SECTION_IDS:
            st.session_state[f"cvb_section_open_{sid}"] = True
        st.session_state["cvb_sections_open_default_v1"] = True
    if "cvb_sections_open_default_v2" not in st.session_state:
        # One-time migration to clear stale collapsed states from older runs.
        for sid in SECTION_IDS:
            st.session_state[f"cvb_section_open_{sid}"] = True
        st.session_state["cvb_sections_open_default_v2"] = True
    if "cvb_sections_open_default_v3" not in st.session_state:
        # Ensure every section starts expanded for existing sessions too.
        for sid in SECTION_IDS:
            st.session_state[f"cvb_section_open_{sid}"] = True
        st.session_state["cvb_sections_open_default_v3"] = True
    if "cvb_proj_default_seed_v1" not in st.session_state:
        if not st.session_state.get("cvb_proj_ids"):
            pid = str(uuid.uuid4())
            st.session_state["cvb_proj_ids"] = [pid]
            st.session_state[f"cvb_proj_name_{pid}"] = ""
            st.session_state[f"cvb_proj_role_{pid}"] = ""
            st.session_state[f"cvb_proj_desc_{pid}"] = ""
            st.session_state[f"cvb_proj_tech_{pid}"] = ""
            st.session_state[f"cvb_proj_link_{pid}"] = ""
            st.session_state[f"cvb_proj_link_url_{pid}"] = ""
            st.session_state[f"cvb_proj_start_{pid}"] = ""
            st.session_state[f"cvb_proj_end_{pid}"] = ""
            st.session_state[f"cvb_proj_visible_{pid}"] = True
        st.session_state["cvb_proj_default_seed_v1"] = True
    if "cvb_lang_default_seed_v1" not in st.session_state:
        if not st.session_state.get("cvb_lang_ids"):
            lid = str(uuid.uuid4())
            st.session_state["cvb_lang_ids"] = [lid]
            st.session_state[f"cvb_lang_name_{lid}"] = ""
            st.session_state[f"cvb_lang_prof_{lid}"] = "Intermediate"
            st.session_state[f"cvb_lang_visible_{lid}"] = True
        st.session_state["cvb_lang_default_seed_v1"] = True
    if "cvb_cert_default_seed_v1" not in st.session_state:
        if not st.session_state.get("cvb_cert_ids"):
            cid = str(uuid.uuid4())
            st.session_state["cvb_cert_ids"] = [cid]
            st.session_state[f"cvb_cert_name_{cid}"] = ""
            st.session_state[f"cvb_cert_issuer_{cid}"] = ""
            st.session_state[f"cvb_cert_date_{cid}"] = ""
            st.session_state[f"cvb_cert_link_{cid}"] = ""
            st.session_state[f"cvb_cert_link_url_{cid}"] = ""
            st.session_state[f"cvb_cert_visible_{cid}"] = True
        st.session_state["cvb_cert_default_seed_v1"] = True
    if "cvb_item_visibility_defaults_v1" not in st.session_state:
        for eid in st.session_state.get("cvb_exp_ids", []):
            st.session_state.setdefault(f"cvb_exp_visible_{eid}", True)
        for eid in st.session_state.get("cvb_edu_ids", []):
            st.session_state.setdefault(f"cvb_edu_visible_{eid}", True)
        for sid in st.session_state.get("cvb_skill_ids", []):
            st.session_state.setdefault(f"cvb_skill_visible_{sid}", True)
        for pid in st.session_state.get("cvb_proj_ids", []):
            st.session_state.setdefault(f"cvb_proj_visible_{pid}", True)
        for lid in st.session_state.get("cvb_lang_ids", []):
            st.session_state.setdefault(f"cvb_lang_visible_{lid}", True)
        for cid in st.session_state.get("cvb_cert_ids", []):
            st.session_state.setdefault(f"cvb_cert_visible_{cid}", True)
        st.session_state["cvb_item_visibility_defaults_v1"] = True
    if "cvb_link_url_defaults_v1" not in st.session_state:
        for pid in st.session_state.get("cvb_proj_ids", []):
            st.session_state.setdefault(f"cvb_proj_link_url_{pid}", "")
        for cid in st.session_state.get("cvb_cert_ids", []):
            st.session_state.setdefault(f"cvb_cert_link_url_{cid}", "")
        st.session_state["cvb_link_url_defaults_v1"] = True
    if "cvb_edu_desc_migration_v1" not in st.session_state:
        # Older sessions used `cvb_edu_gpa_<id>` for freeform details.
        for eid in st.session_state.get("cvb_edu_ids", []):
            legacy_key = f"cvb_edu_gpa_{eid}"
            desc_key = f"cvb_edu_desc_{eid}"
            if not str(st.session_state.get(desc_key, "")).strip():
                st.session_state[desc_key] = st.session_state.get(legacy_key, "")
        st.session_state["cvb_edu_desc_migration_v1"] = True
    st.session_state["cvb_section_visibility"] = _normalize_section_visibility(
        st.session_state.get("cvb_section_visibility")
    )
    _normalize_builder_tuning_state()
    if "cvb_link_query_bootstrap_v1" not in st.session_state:
        _clear_link_query_params()
        st.session_state["cvb_link_query_bootstrap_v1"] = True
    protect_builder_widget_state()


def collect_cv_data() -> dict:
    ss = st.session_state
    # JS link popover persists explicit URLs into query params as a reliable
    # export-time source when Streamlit widget state lags behind live preview.
    q_linkedin = _query_param_str("cvb_lurl_linkedin")
    q_website = _query_param_str("cvb_lurl_website")
    q_github = _query_param_str("cvb_lurl_github")
    personal = {
        "full_name": ss.get("cvb_full_name", ""),
        "prof_title": ss.get("cvb_prof_title", ""),
        "email": ss.get("cvb_email", ""),
        "phone": ss.get("cvb_phone", ""),
        "location": ss.get("cvb_location", ""),
        "website": ss.get("cvb_website", ""),
        "linkedin": ss.get("cvb_linkedin", ""),
        "github": ss.get("cvb_github", ""),
        "website_url": q_website if q_website is not None else ss.get("cvb_website_url", ""),
        "linkedin_url": q_linkedin if q_linkedin is not None else ss.get("cvb_linkedin_url", ""),
        "github_url": q_github if q_github is not None else ss.get("cvb_github_url", ""),
        "summary": ss.get("cvb_summary", ""),
    }
    experience = []
    for eid in ss.get("cvb_exp_ids", []):
        if not _coerce_bool(ss.get(f"cvb_exp_visible_{eid}", True), True):
            continue
        bcount = ss.get(f"cvb_exp_bcount_{eid}", 1)
        bullets = [ss.get(f"cvb_exp_b_{eid}_{i}", "") for i in range(bcount)]
        experience.append(
            {
                "id": eid,
                "role": ss.get(f"cvb_exp_role_{eid}", ""),
                "company": ss.get(f"cvb_exp_company_{eid}", ""),
                "location": ss.get(f"cvb_exp_loc_{eid}", ""),
                "start_date": ss.get(f"cvb_exp_start_{eid}", ""),
                "end_date": ss.get(f"cvb_exp_end_{eid}", ""),
                "current": ss.get(f"cvb_exp_curr_{eid}", False),
                "description": ss.get(f"cvb_exp_desc_{eid}", ""),
                "bullets": [b for b in bullets if b.strip()],
            }
        )
    education = []
    for eid in ss.get("cvb_edu_ids", []):
        if not _coerce_bool(ss.get(f"cvb_edu_visible_{eid}", True), True):
            continue
        edu_description = str(ss.get(f"cvb_edu_desc_{eid}", ss.get(f"cvb_edu_gpa_{eid}", "")))
        education.append(
            {
                "id": eid,
                "institution": ss.get(f"cvb_edu_inst_{eid}", ""),
                "degree": ss.get(f"cvb_edu_degree_{eid}", ""),
                "field": ss.get(f"cvb_edu_field_{eid}", ""),
                "location": ss.get(f"cvb_edu_loc_{eid}", ""),
                "start_date": ss.get(f"cvb_edu_start_{eid}", ""),
                "end_date": ss.get(f"cvb_edu_end_{eid}", ""),
                "current": ss.get(f"cvb_edu_curr_{eid}", False),
                "description": edu_description,
                "gpa": edu_description,
            }
        )
    skill_items = []
    for sid in ss.get("cvb_skill_ids", []):
        if not _coerce_bool(ss.get(f"cvb_skill_visible_{sid}", True), True):
            continue
        value = ss.get(f"cvb_skill_item_{sid}", "").strip()
        if value:
            skill_items.append({"id": sid, "name": value})
    skills_cats = (
        [{"id": "primary", "name": "Skills", "items": [item["name"] for item in skill_items]}]
        if skill_items
        else []
    )
    projects = []
    for pid in ss.get("cvb_proj_ids", []):
        if not _coerce_bool(ss.get(f"cvb_proj_visible_{pid}", True), True):
            continue
        q_proj_link = _query_param_str(f"cvb_lurl_proj_{pid}")
        projects.append(
            {
                "id": pid,
                "name": ss.get(f"cvb_proj_name_{pid}", ""),
                "role": ss.get(f"cvb_proj_role_{pid}", ""),
                "description": ss.get(f"cvb_proj_desc_{pid}", ""),
                "tech_stack": [
                    t.strip() for t in ss.get(f"cvb_proj_tech_{pid}", "").split(",") if t.strip()
                ],
                "link": ss.get(f"cvb_proj_link_{pid}", ""),
                "link_url": (
                    q_proj_link
                    if q_proj_link is not None
                    else ss.get(f"cvb_proj_link_url_{pid}", "")
                ),
                "start_date": ss.get(f"cvb_proj_start_{pid}", ""),
                "end_date": ss.get(f"cvb_proj_end_{pid}", ""),
            }
        )
    certifications = []
    for cid in ss.get("cvb_cert_ids", []):
        if not _coerce_bool(ss.get(f"cvb_cert_visible_{cid}", True), True):
            continue
        q_cert_link = _query_param_str(f"cvb_lurl_cert_{cid}")
        certifications.append(
            {
                "id": cid,
                "name": ss.get(f"cvb_cert_name_{cid}", ""),
                "issuer": ss.get(f"cvb_cert_issuer_{cid}", ""),
                "date": ss.get(f"cvb_cert_date_{cid}", ""),
                "link": ss.get(f"cvb_cert_link_{cid}", ""),
                "link_url": (
                    q_cert_link
                    if q_cert_link is not None
                    else ss.get(f"cvb_cert_link_url_{cid}", "")
                ),
            }
        )
    languages = []
    for lid in ss.get("cvb_lang_ids", []):
        lang_name = str(ss.get(f"cvb_lang_name_{lid}", "") or "").strip()
        if not lang_name:
            continue
        if not _coerce_bool(ss.get(f"cvb_lang_visible_{lid}", True), True):
            continue
        languages.append(
            {
                "id": lid,
                "language": lang_name,
                "proficiency": ss.get(f"cvb_lang_prof_{lid}", "Intermediate"),
            }
        )
    return {
        "personal": personal,
        "experience": experience,
        "education": education,
        "skills": {"items": skill_items, "categories": skills_cats},
        "projects": projects,
        "certifications": certifications,
        "languages": languages,
        "interests": ss.get("cvb_interests", []),
        "customization": {
            "accent_color": ss.get("cvb_accent_color", "#2563eb"),
            "font": ss.get("cvb_font", "System Sans"),
            "font_size": ss.get("cvb_font_size", 11),
            "line_height": ss.get("cvb_line_height", 1.4),
            "entry_spacing": ss.get("cvb_entry_spacing", 8),
            "show_icons": _coerce_bool(ss.get("cvb_show_icons", True), True),
            "section_order": _normalize_section_order(ss.get("cvb_section_order")),
            "section_visibility": _normalize_section_visibility(ss.get("cvb_section_visibility")),
        },
    }


def load_cv_into_builder(cv_record: CV) -> None:
    d = cv_record.data or {}
    ss = st.session_state
    _clear_link_query_params()
    ss["cvb_cv_title"] = cv_record.title
    ss["cvb_template"] = _normalize_template(cv_record.template)
    ss["cvb_loaded_cv_id"] = cv_record.id
    updated_at = getattr(cv_record, "updated_at", None)
    if updated_at:
        try:
            ss["cvb_last_saved"] = updated_at.strftime("%I:%M %p")
        except Exception:
            ss["cvb_last_saved"] = None
    else:
        ss["cvb_last_saved"] = None
    p = d.get("personal", {})
    for field in [
        "full_name",
        "prof_title",
        "email",
        "phone",
        "location",
        "website",
        "linkedin",
        "github",
        "website_url",
        "linkedin_url",
        "github_url",
        "summary",
    ]:
        ss[f"cvb_{field}"] = p.get(field, "")
    exp_ids = []
    for exp in d.get("experience", []):
        eid = exp.get("id") or str(uuid.uuid4())
        exp_ids.append(eid)
        ss[f"cvb_exp_role_{eid}"] = exp.get("role", "")
        ss[f"cvb_exp_company_{eid}"] = exp.get("company", "")
        ss[f"cvb_exp_loc_{eid}"] = exp.get("location", "")
        ss[f"cvb_exp_start_{eid}"] = exp.get("start_date", "")
        ss[f"cvb_exp_end_{eid}"] = exp.get("end_date", "")
        ss[f"cvb_exp_curr_{eid}"] = exp.get("current", False)
        ss[f"cvb_exp_desc_{eid}"] = exp.get("description", "")
        ss[f"cvb_exp_visible_{eid}"] = True
        bullets = exp.get("bullets", [""])
        ss[f"cvb_exp_bcount_{eid}"] = len(bullets) or 1
        for i, b in enumerate(bullets):
            ss[f"cvb_exp_b_{eid}_{i}"] = b
    ss["cvb_exp_ids"] = exp_ids
    edu_ids = []
    for edu in d.get("education", []):
        eid = edu.get("id") or str(uuid.uuid4())
        edu_ids.append(eid)
        ss[f"cvb_edu_inst_{eid}"] = edu.get("institution", "")
        ss[f"cvb_edu_degree_{eid}"] = edu.get("degree", "")
        ss[f"cvb_edu_field_{eid}"] = edu.get("field", "")
        ss[f"cvb_edu_loc_{eid}"] = edu.get("location", "")
        ss[f"cvb_edu_start_{eid}"] = edu.get("start_date", "")
        ss[f"cvb_edu_end_{eid}"] = edu.get("end_date", "")
        ss[f"cvb_edu_curr_{eid}"] = edu.get("current", False)
        edu_description = edu.get("description", edu.get("gpa", ""))
        ss[f"cvb_edu_desc_{eid}"] = edu_description
        ss[f"cvb_edu_gpa_{eid}"] = edu_description
        ss[f"cvb_edu_visible_{eid}"] = True
    ss["cvb_edu_ids"] = edu_ids
    parsed_skill_items = d.get("skills", {}).get("items", [])
    if not parsed_skill_items:
        for cat in d.get("skills", {}).get("categories", []):
            for item in cat.get("items", []):
                parsed_skill_items.append({"name": item})
    skill_ids = []
    for item in parsed_skill_items:
        sid = item.get("id") or str(uuid.uuid4())
        skill_ids.append(sid)
        ss[f"cvb_skill_item_{sid}"] = item.get("name", "")
        ss[f"cvb_skill_visible_{sid}"] = True
    ss["cvb_skill_ids"] = skill_ids
    ss["cvb_skill_default_seed_done"] = bool(skill_ids)
    proj_ids = []
    for proj in d.get("projects", []):
        pid = proj.get("id") or str(uuid.uuid4())
        proj_ids.append(pid)
        ss[f"cvb_proj_name_{pid}"] = proj.get("name", "")
        ss[f"cvb_proj_role_{pid}"] = proj.get("role", "")
        ss[f"cvb_proj_desc_{pid}"] = proj.get("description", "")
        ss[f"cvb_proj_tech_{pid}"] = ", ".join(proj.get("tech_stack", []))
        ss[f"cvb_proj_link_{pid}"] = proj.get("link", "")
        ss[f"cvb_proj_link_url_{pid}"] = proj.get("link_url", "")
        ss[f"cvb_proj_start_{pid}"] = proj.get("start_date", "")
        ss[f"cvb_proj_end_{pid}"] = proj.get("end_date", "")
        ss[f"cvb_proj_visible_{pid}"] = True
    ss["cvb_proj_ids"] = proj_ids
    cert_ids = []
    for cert in d.get("certifications", []):
        cid = cert.get("id") or str(uuid.uuid4())
        cert_ids.append(cid)
        ss[f"cvb_cert_name_{cid}"] = cert.get("name", "")
        ss[f"cvb_cert_issuer_{cid}"] = cert.get("issuer", "")
        ss[f"cvb_cert_date_{cid}"] = cert.get("date", "")
        ss[f"cvb_cert_link_{cid}"] = cert.get("link", "")
        ss[f"cvb_cert_link_url_{cid}"] = cert.get("link_url", "")
        ss[f"cvb_cert_visible_{cid}"] = True
    ss["cvb_cert_ids"] = cert_ids
    lang_ids = []
    for lang in d.get("languages", []):
        lid = lang.get("id") or str(uuid.uuid4())
        lang_ids.append(lid)
        ss[f"cvb_lang_name_{lid}"] = lang.get("language", "")
        ss[f"cvb_lang_prof_{lid}"] = lang.get("proficiency", "Intermediate")
        ss[f"cvb_lang_visible_{lid}"] = True
    ss["cvb_lang_ids"] = lang_ids
    ss["cvb_interests"] = d.get("interests", [])
    cust = d.get("customization", {})
    ss["cvb_accent_color"] = cust.get("accent_color", ss.get("cvb_accent_color", "#3b82f6"))
    ss["cvb_font"] = cust.get("font", ss.get("cvb_font", "System Sans"))
    ss["cvb_font_size"] = _safe_int(cust.get("font_size", ss.get("cvb_font_size", 11)), 11)
    ss["cvb_line_height"] = _safe_float(
        cust.get("line_height", ss.get("cvb_line_height", 1.4)), 1.4
    )
    ss["cvb_entry_spacing"] = _safe_int(
        cust.get("entry_spacing", ss.get("cvb_entry_spacing", 8)), 8
    )
    ss["cvb_show_icons"] = _coerce_bool(
        cust.get("show_icons", ss.get("cvb_show_icons", True)), True
    )
    if isinstance(cust, dict):
        if "section_order" in cust:
            ss["cvb_section_order"] = _normalize_section_order(cust.get("section_order"))
        if "section_visibility" in cust:
            ss["cvb_section_visibility"] = _normalize_section_visibility(
                cust.get("section_visibility")
            )
    _normalize_builder_tuning_state()
    # This run's _init_builder() mirrored the builder as it was before the load. Mirror
    # the loaded CV now, or leaving the page before the next rerun restores the old one.
    protect_builder_widget_state()


def _builder_backup_data(state: Mapping[Any, Any]) -> dict:
    """The builder state a backup carries, taken from *state*.

    An allowlist: the CV's content and settings (the keys the mirror protects) and the
    one-time setup flags. Everything else in the session is left out: button, uploader
    and date-picker widget keys, the mirror, cached PDF bytes. Streamlit refuses a
    session-state value for a button, so restoring one crashed the builder.

    The link to the saved CV (cvb_loaded_cv_id) and its save time stay out too, so an
    imported backup is an unsaved copy and Save adds it as a new CV. Carrying the link
    made Save overwrite the CV the backup came from, typically with an older version of
    it.
    """
    keys = set(CVB_PERSIST_BASE_KEYS) | _persistable_dynamic_keys(state) | set(CVB_INIT_FLAG_KEYS)
    return {k: _copy_state_value(state[k]) for k in sorted(keys) if k in state}

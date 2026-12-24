"""The resume builder's editor column: one form per CV section, and the month
and year date picker they share."""

from __future__ import annotations

import inspect
import uuid
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, Literal

import streamlit as st

from src.ui.callbacks import safe_callback
from src.ui.cv_builder_constants import PROFICIENCY_OPTIONS
from src.ui.cv_builder_state import _rerun_resume_builder
from src.ui.cv_builder_value_utils import _html_escape

_POPOVER_PARAMS: Mapping[str, inspect.Parameter]
try:
    _POPOVER_PARAMS = inspect.signature(st.popover).parameters
except Exception:
    _POPOVER_PARAMS = {}

_SUPPORTS_POPOVER_KEY = "key" in _POPOVER_PARAMS
_SUPPORTS_POPOVER_ON_CHANGE = "on_change" in _POPOVER_PARAMS


def _parse_date_for_input(value: str | date | None) -> date | None:
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%Y",
        "%b %Y",
        "%B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d-%m-%Y",
        "%m/%d/%Y",
    ):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


_MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _parse_month_year(value: str | date | None) -> tuple[int | None, int | None]:
    if isinstance(value, date):
        return value.month, value.year
    raw = str(value or "").strip()
    if not raw:
        return None, None
    parts = raw.split("/")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        month = int(parts[0])
        year = int(parts[1])
        if 1 <= month <= 12 and 1900 <= year <= 2200:
            return month, year
    parsed = _parse_date_for_input(raw)
    if parsed:
        return parsed.month, parsed.year
    return None, None


def _set_month_year_storage(storage_key: str, month: int | None, year: int | None) -> None:
    if month and year:
        st.session_state[storage_key] = f"{month:02d}/{year:04d}"
    else:
        st.session_state[storage_key] = ""


def _date_field(
    label: str,
    storage_key: str,
    disabled: bool = False,
    allow_present: bool = False,
    current_key: str | None = None,
) -> None:
    ss = st.session_state
    month_key = f"{storage_key}__month"
    year_key = f"{storage_key}__year"
    current_prev_key = f"{storage_key}__current_prev"
    popover_state_key = f"{storage_key}__popover_open"
    popover_close_request_key = f"{storage_key}__popover_close_requested"
    popover_nonce_key = f"{storage_key}__popover_nonce"
    token = abs(hash(storage_key)) % 1000000
    pop_wrap_key = f"cvb-date-popover-{token}"
    year_scroll_key = f"cvb-date-year-scroll-{token}"

    if allow_present and current_key and current_key not in ss:
        ss[current_key] = False
    if allow_present and current_key and current_prev_key not in ss:
        ss[current_prev_key] = bool(ss.get(current_key, False))

    if month_key not in ss or year_key not in ss:
        parsed_month, parsed_year = _parse_month_year(ss.get(storage_key, ""))
        ss[month_key] = parsed_month
        ss[year_key] = parsed_year

    if popover_state_key not in ss:
        ss[popover_state_key] = False
    if popover_nonce_key not in ss:
        ss[popover_nonce_key] = 0
    if ss.pop(popover_close_request_key, False):
        if _SUPPORTS_POPOVER_KEY:
            ss[popover_state_key] = False
        else:
            ss[popover_nonce_key] = int(ss.get(popover_nonce_key, 0)) + 1

    def _close_date_popover() -> None:
        ss[popover_close_request_key] = True
        _rerun_resume_builder()

    is_current = bool(ss.get(current_key, False)) if (allow_present and current_key) else False
    raw_value = str(ss.get(storage_key, "") or "").strip()
    display_value = "Present (Current)" if is_current else (raw_value if raw_value else "MM/YYYY")

    st.markdown(
        f"<div class='cvb-date-field-label'>{_html_escape(label)}</div>", unsafe_allow_html=True
    )
    if disabled:
        st.text_input(label, value=display_value, disabled=True, label_visibility="collapsed")
        return

    popover_kwargs: dict[str, Any] = {"width": "stretch"}
    if _SUPPORTS_POPOVER_KEY:
        popover_kwargs["key"] = popover_state_key
    if _SUPPORTS_POPOVER_ON_CHANGE:
        popover_kwargs["on_change"] = "rerun"

    make_popover = st.popover
    if not _SUPPORTS_POPOVER_KEY:
        # Legacy fallback: render popover in alternating host containers.
        # Moving the widget to a different host forces remount and closes any open popover.
        slot_a = st.container()
        slot_b = st.container()
        if int(ss.get(popover_nonce_key, 0)) % 2 == 0:
            make_popover = slot_a.popover
            slot_b.empty()
        else:
            make_popover = slot_b.popover
            slot_a.empty()

    with make_popover(display_value, **popover_kwargs):
        with st.container(key=pop_wrap_key):
            if allow_present and current_key:
                was_current = bool(ss.get(current_prev_key, False))
                now_current = st.toggle("Present (Current)", key=current_key)
                ss[current_prev_key] = now_current
                if now_current:
                    ss[month_key] = None
                    ss[year_key] = None
                    _set_month_year_storage(storage_key, None, None)
                    if not was_current:
                        _close_date_popover()
                    return

            selected_month = ss.get(month_key)
            selected_year = ss.get(year_key)

            month_col, year_col = st.columns([1, 1], gap="small")
            with month_col:
                st.caption("Month")
                for r in range(4):
                    cols = st.columns(3, gap="small")
                    for c in range(3):
                        m = (r * 3) + c + 1
                        with cols[c]:
                            m_label = _MONTH_ABBR[m - 1]
                            m_type: Literal["primary", "secondary"] = (
                                "primary" if selected_month == m else "secondary"
                            )
                            if st.button(
                                m_label, key=f"{storage_key}__m_{m}", type=m_type, width="stretch"
                            ):
                                ss[month_key] = m
                                selected_month = m
                                _set_month_year_storage(storage_key, selected_month, selected_year)
                                if selected_month and selected_year:
                                    _close_date_popover()

            with year_col:
                st.caption("Year")
                top_year = datetime.now().year + 1
                years = [top_year - i for i in range(48)]
                with st.container(key=year_scroll_key):
                    total_rows = (len(years) + 2) // 3
                    for r in range(total_rows):
                        cols = st.columns(3, gap="small")
                        for c in range(3):
                            idx = (r * 3) + c
                            if idx >= len(years):
                                continue
                            y = years[idx]
                            with cols[c]:
                                y_type: Literal["primary", "secondary"] = (
                                    "primary" if selected_year == y else "secondary"
                                )
                                if st.button(
                                    str(y),
                                    key=f"{storage_key}__y_{y}",
                                    type=y_type,
                                    width="stretch",
                                ):
                                    ss[year_key] = y
                                    selected_year = y
                                    _set_month_year_storage(
                                        storage_key, selected_month, selected_year
                                    )
                                    if selected_month and selected_year:
                                        _close_date_popover()

            if st.button("Clear", key=f"{storage_key}__clear"):
                if allow_present and current_key:
                    ss[current_key] = False
                    ss[current_prev_key] = False
                ss[month_key] = None
                ss[year_key] = None
                _set_month_year_storage(storage_key, None, None)
                _close_date_popover()


def _summary_section() -> None:
    with st.container(key="cvb-summary-inner-card"):
        st.text_area(
            "Professional Summary",
            key="cvb_summary",
            height=130,
            placeholder="Write a short summary of your experience and strengths.",
        )
        summary_val = str(st.session_state.get("cvb_summary", "") or "")
        char_count = len(summary_val)
        st.markdown(f"<div class='cvb-summary-counter'>{char_count}</div>", unsafe_allow_html=True)


def _education_section() -> None:
    edu_ids = list(st.session_state.get("cvb_edu_ids", []))
    if not edu_ids:
        seeded_id = str(uuid.uuid4())
        st.session_state["cvb_edu_ids"] = [seeded_id]
        st.session_state[f"cvb_edu_degree_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_degree_{seeded_id}", ""
        )
        st.session_state[f"cvb_edu_inst_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_inst_{seeded_id}", ""
        )
        st.session_state[f"cvb_edu_loc_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_loc_{seeded_id}", ""
        )
        st.session_state[f"cvb_edu_start_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_start_{seeded_id}", ""
        )
        st.session_state[f"cvb_edu_end_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_end_{seeded_id}", ""
        )
        st.session_state[f"cvb_edu_curr_{seeded_id}"] = bool(
            st.session_state.get(f"cvb_edu_curr_{seeded_id}", False)
        )
        st.session_state[f"cvb_edu_desc_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_desc_{seeded_id}",
            st.session_state.get(f"cvb_edu_gpa_{seeded_id}", ""),
        )
        st.session_state[f"cvb_edu_gpa_{seeded_id}"] = st.session_state.get(
            f"cvb_edu_gpa_{seeded_id}",
            st.session_state[f"cvb_edu_desc_{seeded_id}"],
        )
        st.session_state[f"cvb_edu_visible_{seeded_id}"] = True
        edu_ids = [seeded_id]

    def _remove_education(edu_id: str) -> None:
        ids = list(st.session_state.get("cvb_edu_ids", []))
        if edu_id in ids:
            ids.remove(edu_id)
            st.session_state["cvb_edu_ids"] = ids
        for field in ["degree", "inst", "field", "loc", "start", "end", "curr", "desc", "gpa"]:
            st.session_state.pop(f"cvb_edu_{field}_{edu_id}", None)
        st.session_state.pop(f"cvb_edu_visible_{edu_id}", None)
        st.session_state.pop(f"cvb_edu_start_{edu_id}__month", None)
        st.session_state.pop(f"cvb_edu_start_{edu_id}__year", None)
        st.session_state.pop(f"cvb_edu_end_{edu_id}__month", None)
        st.session_state.pop(f"cvb_edu_end_{edu_id}__year", None)

    for eid in edu_ids:
        with st.container(key=f"cvb-edu-item-{eid}"):
            edu_spacer, edu_actions = st.columns([8.0, 2.0], gap="small")
            with edu_actions:
                eye_col, del_col = st.columns(2, gap="small")
                with eye_col:
                    edu_visible = bool(st.session_state.get(f"cvb_edu_visible_{eid}", True))
                    edu_eye_icon = (
                        ":material/visibility:" if edu_visible else ":material/visibility_off:"
                    )
                    if st.button(
                        edu_eye_icon, key=f"vis_edu_{eid}", type="tertiary", help="Show/Hide in CV"
                    ):
                        st.session_state[f"cvb_edu_visible_{eid}"] = not edu_visible
                        _rerun_resume_builder()
                with del_col:
                    if len(edu_ids) > 1 and st.button(
                        ":material/delete:", key=f"rem_edu_{eid}", type="tertiary"
                    ):
                        _remove_education(eid)
                        _rerun_resume_builder()

            st.text_input(
                "Degree", key=f"cvb_edu_degree_{eid}", placeholder="B.S. Computer Science"
            )

            c1, c2 = st.columns(2)
            with c1:
                st.text_input(
                    "Institution", key=f"cvb_edu_inst_{eid}", placeholder="University of..."
                )
            with c2:
                st.text_input("Location", key=f"cvb_edu_loc_{eid}", placeholder="City, Country")

            # Date row — direct sibling of the Institution/Location row (no
            # extra wrapper container) so Streamlit's natural sibling gap applies.
            c3, c4 = st.columns(2)
            with c3:
                with st.container(key=f"cvb-edu-date-start-{eid}"):
                    _date_field("Start Date", f"cvb_edu_start_{eid}")
            with c4:
                with st.container(key=f"cvb-edu-date-end-{eid}"):
                    _date_field(
                        "End Date",
                        f"cvb_edu_end_{eid}",
                        allow_present=True,
                        current_key=f"cvb_edu_curr_{eid}",
                    )

            st.text_area(
                "Description / Details",
                key=f"cvb_edu_desc_{eid}",
                height=74,
                placeholder="Additional details...",
            )
            st.session_state[f"cvb_edu_gpa_{eid}"] = st.session_state.get(f"cvb_edu_desc_{eid}", "")


def _skills_section() -> None:
    ss = st.session_state
    skill_ids = list(ss.get("cvb_skill_ids", []))

    # Keep Skills consistent with Education/Experience card behavior:
    # show pre-seeded editable rows instead of an empty-state hint.
    if not skill_ids and not ss.get("cvb_skill_default_seed_done", False):
        seeded_ids: list[str] = []
        for _ in range(3):
            sid = str(uuid.uuid4())
            seeded_ids.append(sid)
            ss[f"cvb_skill_item_{sid}"] = ss.get(f"cvb_skill_item_{sid}", "")
            ss[f"cvb_skill_visible_{sid}"] = True
        ss["cvb_skill_ids"] = seeded_ids
        ss["cvb_skill_default_seed_done"] = True
        skill_ids = seeded_ids

    @safe_callback
    def _remove_skill(skill_id: str) -> None:
        ids = list(ss.get("cvb_skill_ids", []))
        if skill_id in ids:
            ids.remove(skill_id)
            ss["cvb_skill_ids"] = ids
        ss.pop(f"cvb_skill_item_{skill_id}", None)
        ss.pop(f"cvb_skill_visible_{skill_id}", None)

    if not skill_ids:
        st.info("Add a skill to continue.")
        return

    for idx, sid in enumerate(skill_ids):
        with st.container(key=f"cvb-skill-item-{sid}"):
            c1, c2, c3 = st.columns([8.0, 0.8, 0.8], gap="small")
            with c1:
                st.text_input(
                    f"Skill {idx + 1}",
                    key=f"cvb_skill_item_{sid}",
                    placeholder="Skill name...",
                    label_visibility="collapsed",
                )
            with c2:
                skill_visible = bool(ss.get(f"cvb_skill_visible_{sid}", True))
                skill_eye_icon = (
                    ":material/visibility:" if skill_visible else ":material/visibility_off:"
                )
                if st.button(
                    skill_eye_icon, key=f"vis_skill_{sid}", type="tertiary", help="Show/Hide in CV"
                ):
                    ss[f"cvb_skill_visible_{sid}"] = not skill_visible
                    _rerun_resume_builder()
            with c3:
                st.button(
                    ":material/delete:",
                    key=f"rem_skill_{sid}",
                    type="tertiary",
                    on_click=_remove_skill,
                    args=(sid,),
                )


def _projects_section() -> None:
    proj_ids = list(st.session_state.get("cvb_proj_ids", []))
    if not proj_ids:
        seeded_id = str(uuid.uuid4())
        st.session_state["cvb_proj_ids"] = [seeded_id]
        st.session_state[f"cvb_proj_name_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_role_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_desc_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_tech_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_link_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_link_url_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_start_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_end_{seeded_id}"] = ""
        st.session_state[f"cvb_proj_visible_{seeded_id}"] = True
        proj_ids = [seeded_id]

    for idx, pid in enumerate(proj_ids):
        with st.container(key=f"cvb-proj-item-{pid}"):
            ph1, ph_eye, ph_del = st.columns([8.0, 1.0, 1.0], gap="small")
            with ph1:
                st.markdown(f"**Project {idx + 1}**")
            with ph_eye:
                proj_visible = bool(st.session_state.get(f"cvb_proj_visible_{pid}", True))
                proj_eye_icon = (
                    ":material/visibility:" if proj_visible else ":material/visibility_off:"
                )
                if st.button(
                    proj_eye_icon, key=f"vis_proj_{pid}", type="tertiary", help="Show/Hide in CV"
                ):
                    st.session_state[f"cvb_proj_visible_{pid}"] = not proj_visible
                    _rerun_resume_builder()
            with ph_del:
                if st.button(":material/delete:", key=f"rem_proj_{pid}", type="tertiary"):
                    st.session_state["cvb_proj_ids"].remove(pid)
                    st.session_state.pop(f"cvb_proj_visible_{pid}", None)
                    st.session_state.pop(f"cvb_proj_link_url_{pid}", None)
                    st.query_params.pop(f"cvb_lurl_proj_{pid}", None)
                    _rerun_resume_builder()
            c1, c2 = st.columns(2)
            with c1:
                st.text_input(
                    "Project Name", key=f"cvb_proj_name_{pid}", placeholder="Enter project name"
                )
            with c2:
                st.text_input(
                    "Your Role", key=f"cvb_proj_role_{pid}", placeholder="Enter your role"
                )

            _date_field("Date", f"cvb_proj_start_{pid}")
            st.text_area(
                "Description",
                key=f"cvb_proj_desc_{pid}",
                height=90,
                placeholder="Describe what the project does and your impact",
            )
            st.text_input(
                "Technologies",
                key=f"cvb_proj_tech_{pid}",
                placeholder="React, Node.js, PostgreSQL",
                help="Comma separated technologies used in this project.",
            )
            with st.container(key=f"cvb-link-field-proj-{pid}"):
                st.text_input(
                    "Project Link",
                    key=f"cvb_proj_link_{pid}",
                    placeholder="Enter project link display text",
                )
            with st.container(key=f"cvb-link-url-proj-{pid}"):
                st.text_input(
                    "Project Link URL",
                    key=f"cvb_proj_link_url_{pid}",
                    label_visibility="collapsed",
                    placeholder="https://project-url.com",
                )


def _languages_section() -> None:
    lang_ids = list(st.session_state.get("cvb_lang_ids", []))
    if not lang_ids:
        seeded_id = str(uuid.uuid4())
        st.session_state["cvb_lang_ids"] = [seeded_id]
        st.session_state[f"cvb_lang_name_{seeded_id}"] = ""
        st.session_state[f"cvb_lang_prof_{seeded_id}"] = "Intermediate"
        st.session_state[f"cvb_lang_visible_{seeded_id}"] = True
        lang_ids = [seeded_id]
    for lid in lang_ids:
        with st.container(key=f"cvb-lang-item-{lid}"):
            c1, c2, c3, c4 = st.columns([3.7, 3.7, 0.8, 0.8])
            with c1:
                st.text_input(
                    "Language",
                    key=f"cvb_lang_name_{lid}",
                    placeholder="e.g. English",
                    label_visibility="collapsed",
                )
            with c2:
                st.selectbox(
                    "Proficiency",
                    PROFICIENCY_OPTIONS,
                    key=f"cvb_lang_prof_{lid}",
                    label_visibility="collapsed",
                )
            with c3:
                lang_visible = bool(st.session_state.get(f"cvb_lang_visible_{lid}", True))
                lang_eye_icon = (
                    ":material/visibility:" if lang_visible else ":material/visibility_off:"
                )
                if st.button(
                    lang_eye_icon, key=f"vis_lang_{lid}", type="tertiary", help="Show/Hide in CV"
                ):
                    st.session_state[f"cvb_lang_visible_{lid}"] = not lang_visible
                    _rerun_resume_builder()
            with c4:
                if st.button(":material/delete:", key=f"rem_lang_{lid}", type="tertiary"):
                    st.session_state["cvb_lang_ids"].remove(lid)
                    st.session_state.pop(f"cvb_lang_visible_{lid}", None)
                    _rerun_resume_builder()


def _certifications_section() -> None:
    cert_ids = list(st.session_state.get("cvb_cert_ids", []))
    if not cert_ids:
        seeded_id = str(uuid.uuid4())
        st.session_state["cvb_cert_ids"] = [seeded_id]
        st.session_state[f"cvb_cert_name_{seeded_id}"] = ""
        st.session_state[f"cvb_cert_issuer_{seeded_id}"] = ""
        st.session_state[f"cvb_cert_date_{seeded_id}"] = ""
        st.session_state[f"cvb_cert_link_{seeded_id}"] = ""
        st.session_state[f"cvb_cert_link_url_{seeded_id}"] = ""
        st.session_state[f"cvb_cert_visible_{seeded_id}"] = True
        cert_ids = [seeded_id]
    for idx, cid in enumerate(cert_ids):
        with st.container(key=f"cvb-cert-item-{cid}"):
            ch1, ch_eye, ch_del = st.columns([8.0, 1.0, 1.0], gap="small")
            with ch1:
                st.markdown(f"**Certification {idx + 1}**")
            with ch_eye:
                cert_visible = bool(st.session_state.get(f"cvb_cert_visible_{cid}", True))
                cert_eye_icon = (
                    ":material/visibility:" if cert_visible else ":material/visibility_off:"
                )
                if st.button(
                    cert_eye_icon, key=f"vis_cert_{cid}", type="tertiary", help="Show/Hide in CV"
                ):
                    st.session_state[f"cvb_cert_visible_{cid}"] = not cert_visible
                    _rerun_resume_builder()
            with ch_del:
                if st.button(":material/delete:", key=f"rem_cert_{cid}", type="tertiary"):
                    st.session_state["cvb_cert_ids"].remove(cid)
                    st.session_state.pop(f"cvb_cert_visible_{cid}", None)
                    st.session_state.pop(f"cvb_cert_link_url_{cid}", None)
                    st.query_params.pop(f"cvb_lurl_cert_{cid}", None)
                    _rerun_resume_builder()
            st.text_input(
                "Title", key=f"cvb_cert_name_{cid}", placeholder="Enter certification title"
            )
            c1, c2 = st.columns(2)
            with c1:
                st.text_input("Issuer", key=f"cvb_cert_issuer_{cid}", placeholder="Enter issuer")
            with c2:
                _date_field("Date", f"cvb_cert_date_{cid}")
            with st.container(key=f"cvb-link-field-cert-{cid}"):
                st.text_input(
                    "Credential URL",
                    key=f"cvb_cert_link_{cid}",
                    placeholder="Enter credential display text",
                )
            with st.container(key=f"cvb-link-url-cert-{cid}"):
                st.text_input(
                    "Credential URL Link",
                    key=f"cvb_cert_link_url_{cid}",
                    label_visibility="collapsed",
                    placeholder="https://credential-url.com",
                )


def _interests_section() -> None:
    interests = list(st.session_state.get("cvb_interests", []))
    if interests:
        for i, interest in enumerate(interests):
            with st.container(key=f"cvb-int-item-{i}"):
                c1, c2 = st.columns([8, 1.4])
                with c1:
                    # Set the row's text through session state: a value= default only
                    # applies when the widget is first drawn, so row i went on showing
                    # its old interest after a delete shifted the list.
                    row_key = f"cvb_interest_readonly_{i}"
                    if st.session_state.get(row_key) != interest:
                        st.session_state[row_key] = interest
                    st.text_input(
                        f"Interest {i + 1}",
                        key=row_key,
                        disabled=True,
                        label_visibility="collapsed",
                    )
                with c2:
                    if st.button("Delete", key=f"rm_int_{i}", help=f"Remove {interest}"):
                        interests.pop(i)
                        st.session_state["cvb_interests"] = interests
                        _rerun_resume_builder()

    ctr = st.session_state.get("cvb_interest_ctr", 0)
    ia, ib = st.columns([4, 1])
    with ia:
        new_tag = st.text_input(
            "Add interest",
            key=f"cvb_new_interest_{ctr}",
            label_visibility="collapsed",
            placeholder="Enter an interest",
        )
    with ib:
        if st.button("Add", key=f"btn_add_int_{ctr}"):
            tag = new_tag.strip()
            if tag and tag not in interests:
                interests.append(tag)
                st.session_state["cvb_interests"] = interests
                st.session_state["cvb_interest_ctr"] = ctr + 1
                _rerun_resume_builder()


# --- Middle-panel runtime overrides (v2) ---
def _personal_section() -> None:
    with st.container(key="cvb-personal-inner-card"):
        st.text_input("Full Name", key="cvb_full_name", placeholder="Enter full name")
        st.text_input(
            "Professional Title", key="cvb_prof_title", placeholder="Enter professional title"
        )

        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Email", key="cvb_email", placeholder="you@email.com")
        with c2:
            st.text_input("Phone", key="cvb_phone", placeholder="Enter phone number")

        c3, c4 = st.columns(2)
        with c3:
            st.text_input("Location", key="cvb_location", placeholder="Enter location")
        with c4:
            with st.container(key="cvb-link-field-linkedin"):
                st.text_input(
                    "LinkedIn", key="cvb_linkedin", placeholder="Enter LinkedIn display text"
                )
            with st.container(key="cvb-link-url-linkedin"):
                st.text_input(
                    "LinkedIn URL",
                    key="cvb_linkedin_url",
                    label_visibility="collapsed",
                    placeholder="https://www.linkedin.com/in/username",
                )

        c5, c6 = st.columns(2)
        with c5:
            with st.container(key="cvb-link-field-website"):
                st.text_input(
                    "Website", key="cvb_website", placeholder="Enter website display text"
                )
            with st.container(key="cvb-link-url-website"):
                st.text_input(
                    "Website URL",
                    key="cvb_website_url",
                    label_visibility="collapsed",
                    placeholder="https://yourwebsite.com",
                )
        with c6:
            with st.container(key="cvb-link-field-github"):
                st.text_input("GitHub", key="cvb_github", placeholder="Enter GitHub display text")
            with st.container(key="cvb-link-url-github"):
                st.text_input(
                    "GitHub URL",
                    key="cvb_github_url",
                    label_visibility="collapsed",
                    placeholder="https://github.com/username",
                )


def _experience_section() -> None:
    exp_ids = list(st.session_state.get("cvb_exp_ids", []))
    if not exp_ids:
        st.info("Add a position to start building your work experience.")
        return

    def _clone_position(source_id: str) -> None:
        new_id = str(uuid.uuid4())
        ids = list(st.session_state.get("cvb_exp_ids", []))
        try:
            insert_at = ids.index(source_id) + 1
        except ValueError:
            insert_at = len(ids)
        ids.insert(insert_at, new_id)
        st.session_state["cvb_exp_ids"] = ids

        for field in ["role", "company", "loc", "start", "end", "curr", "desc"]:
            st.session_state[f"cvb_exp_{field}_{new_id}"] = st.session_state.get(
                f"cvb_exp_{field}_{source_id}",
                "",
            )
        st.session_state[f"cvb_exp_visible_{new_id}"] = True
        bcount = max(1, int(st.session_state.get(f"cvb_exp_bcount_{source_id}", 1)))
        st.session_state[f"cvb_exp_bcount_{new_id}"] = bcount
        for i in range(bcount):
            st.session_state[f"cvb_exp_b_{new_id}_{i}"] = st.session_state.get(
                f"cvb_exp_b_{source_id}_{i}",
                "",
            )

    def _remove_position(exp_id: str) -> None:
        ids = list(st.session_state.get("cvb_exp_ids", []))
        if exp_id in ids:
            ids.remove(exp_id)
            st.session_state["cvb_exp_ids"] = ids
        for field in ["role", "company", "loc", "start", "end", "curr", "desc", "bcount"]:
            st.session_state.pop(f"cvb_exp_{field}_{exp_id}", None)
        st.session_state.pop(f"cvb_exp_visible_{exp_id}", None)
        st.session_state.pop(f"cvb_exp_start_{exp_id}__month", None)
        st.session_state.pop(f"cvb_exp_start_{exp_id}__year", None)
        st.session_state.pop(f"cvb_exp_end_{exp_id}__month", None)
        st.session_state.pop(f"cvb_exp_end_{exp_id}__year", None)
        for key in list(st.session_state.keys()):
            if str(key).startswith(f"cvb_exp_b_{exp_id}_"):
                st.session_state.pop(key, None)

    @safe_callback
    def _remove_bullet(exp_id: str, bullet_index: int) -> None:
        bcount = max(1, int(st.session_state.get(f"cvb_exp_bcount_{exp_id}", 1)))
        if bcount > 1:
            for j in range(bullet_index, bcount - 1):
                st.session_state[f"cvb_exp_b_{exp_id}_{j}"] = st.session_state.get(
                    f"cvb_exp_b_{exp_id}_{j + 1}",
                    "",
                )
            st.session_state.pop(f"cvb_exp_b_{exp_id}_{bcount - 1}", None)
            st.session_state[f"cvb_exp_bcount_{exp_id}"] = bcount - 1
        else:
            st.session_state[f"cvb_exp_b_{exp_id}_0"] = ""

    for idx, eid in enumerate(exp_ids):
        with st.container(key=f"cvb-exp-item-{eid}"):
            ch1, ch2 = st.columns([7.2, 2.8], gap="small")
            with ch1:
                st.markdown(f"**Position {idx + 1}**")
            with ch2:
                with st.container(key=f"cvb-exp-actions-{eid}"):
                    act_dup, act_eye, act_del = st.columns([2.0, 1.0, 1.0], gap="small")
                    with act_dup:
                        if st.button("Duplicate", key=f"dup_exp_{eid}", type="tertiary"):
                            _clone_position(eid)
                            _rerun_resume_builder()
                    with act_eye:
                        exp_visible = bool(st.session_state.get(f"cvb_exp_visible_{eid}", True))
                        exp_eye_icon = (
                            ":material/visibility:" if exp_visible else ":material/visibility_off:"
                        )
                        if st.button(
                            exp_eye_icon,
                            key=f"vis_exp_{eid}",
                            type="tertiary",
                            help="Show/Hide in CV",
                        ):
                            st.session_state[f"cvb_exp_visible_{eid}"] = not exp_visible
                            _rerun_resume_builder()
                    with act_del:
                        if st.button(":material/delete:", key=f"rem_exp_{eid}", type="tertiary"):
                            _remove_position(eid)
                            _rerun_resume_builder()

            c1, c2 = st.columns(2)
            with c1:
                st.text_input("Job Title", key=f"cvb_exp_role_{eid}", placeholder="Enter job title")
            with c2:
                st.text_input("Company", key=f"cvb_exp_company_{eid}", placeholder="Enter company")

            # Date row — rendered as a direct sibling of the Job Title row so it
            # picks up Streamlit's natural vertical-block sibling gap. The two
            # inner cvb-exp-date-{start,end}-{eid} containers are kept because
            # other CSS rules style the popover button + label spacing inside.
            c3, c4 = st.columns(2)
            with c3:
                with st.container(key=f"cvb-exp-date-start-{eid}"):
                    _date_field("Start Date", f"cvb_exp_start_{eid}")
            with c4:
                curr_key = f"cvb_exp_curr_{eid}"
                end_key = f"cvb_exp_end_{eid}"
                with st.container(key=f"cvb-exp-date-end-{eid}"):
                    _date_field(
                        "End Date",
                        end_key,
                        allow_present=True,
                        current_key=curr_key,
                    )
            st.text_input("Location", key=f"cvb_exp_loc_{eid}", placeholder="City, Country")

            st.text_area(
                "Description",
                key=f"cvb_exp_desc_{eid}",
                height=78,
                placeholder="Briefly describe your core responsibilities in this role",
            )

            st.markdown("**Key Achievements**")
            bcount = max(1, int(st.session_state.get(f"cvb_exp_bcount_{eid}", 1)))
            for i in range(bcount):
                bc1, bc2, bc3 = st.columns([0.25, 8.2, 0.55])
                with bc1:
                    st.markdown(
                        "<div style='color:#0b63ce;font-size:1rem;line-height:2.1;'>&bull;</div>",
                        unsafe_allow_html=True,
                    )
                with bc2:
                    # The label is hidden, but screen readers and the live preview's
                    # "Label: value" lines read it, so it must be words, not a key.
                    st.text_input(
                        f"Achievement {i + 1}",
                        key=f"cvb_exp_b_{eid}_{i}",
                        placeholder="Describe an achievement...",
                        label_visibility="collapsed",
                    )
                with bc3:
                    st.button(
                        ":material/close:",
                        key=f"rem_bullet_{eid}_{i}",
                        type="tertiary",
                        help="Remove bullet",
                        on_click=_remove_bullet,
                        args=(eid, i),
                    )

            if st.button("Add bullet point", key=f"add_b_{eid}", type="tertiary"):
                st.session_state[f"cvb_exp_bcount_{eid}"] = bcount + 1
                _rerun_resume_builder()

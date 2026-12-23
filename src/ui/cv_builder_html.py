"""The CV itself as HTML, for the live preview and the PDF export."""

from __future__ import annotations

import json

from src.colour import readable_on
from src.ui.cv_builder_constants import (
    SECTION_ID_TO_LABEL,
    TEMPLATE_CONFIGS,
)
from src.ui.cv_builder_preview_data import (
    _build_preview_data_with_demo_defaults,
    _is_cv_data_effectively_empty,
    _row_has_meaningful_data,
)
from src.ui.cv_builder_value_utils import (
    _date_range,
    _html_attr_escape,
    _html_escape,
    _normalize_contact_link,
    _normalize_section_order,
    _normalize_section_visibility,
    _normalize_template,
    _safe_float,
)


def _build_preview_source(cv_data: dict) -> dict:
    """Return preview data source.

    - Empty builder state: show demo preview.
    - Once user has meaningful data: show only user data.
    """
    if _is_cv_data_effectively_empty(cv_data):
        return _build_preview_data_with_demo_defaults(cv_data)
    src = dict(cv_data) if isinstance(cv_data, dict) else {}
    src["_user_only_preview"] = True
    return src


# --- CVReviewer template-structure overrides (safe, isolated) ---
def generate_cv_html(
    data: dict,
    template: str = "classic",
    accent_color: str | None = None,
    font_family: str | None = None,
    font_size: int = 11,
    line_height: float = 1.4,
    entry_spacing: int = 8,
    show_icons: bool = True,
    preview_dark: bool = False,
    section_visibility: dict | None = None,
    section_order: list | None = None,
    typography_scale: float = 1.0,
) -> str:
    """Generate template-accurate resume preview HTML.

    This override keeps data contracts intact while aligning structure with CVReviewer:
    - modern: strong sidebar + main content
    - classic: ATS single-column
    - creative: light sidebar + editorial right content
    """
    tpl = _normalize_template(template)
    cfg = dict(TEMPLATE_CONFIGS.get(tpl, TEMPLATE_CONFIGS["classic"]))
    if accent_color:
        cfg["primary"] = accent_color
        cfg["rule"] = accent_color
        cfg["link"] = accent_color
    if font_family:
        cfg["font"] = font_family

    vis = _normalize_section_visibility(section_visibility)
    order = _normalize_section_order(section_order)
    scale = max(0.85, min(2.0, _safe_float(typography_scale, 1.0)))
    fs = max(9, int(font_size))
    fs_xs = max(7, fs - 2)
    lh = max(1.15, float(line_height))
    es = max(4, int(entry_spacing))

    def _sx(value: float) -> float:
        return round(float(value) * scale, 2)

    bg_page = "#0b1220" if preview_dark else "#f8fafc"
    paper_bg = "#111827" if preview_dark else "#ffffff"
    text = "#e5e7eb" if preview_dark else "#0f172a"
    muted = "#94a3b8" if preview_dark else "#64748b"
    line = "#334155" if preview_dark else "#dbe4f0"

    strict_user_preview = bool(data.get("_user_only_preview", False))
    p = data.get("personal", {}) or {}
    name_raw = str(p.get("full_name", "") or "").strip()
    name_text = name_raw if strict_user_preview else (name_raw or "Your Name")
    title_text = str(p.get("prof_title", "") or "").strip()
    summary_text = str(p.get("summary", "") or "").strip()
    name = _html_escape(name_text)
    title = _html_escape(title_text)
    summary = _html_escape(summary_text)
    name_hidden_attr = "" if name_text else " style='display:none'"

    contacts_raw = [
        ("email", "Email", p.get("email", "")),
        ("phone", "Phone", p.get("phone", "")),
        ("location", "Location", p.get("location", "")),
        ("linkedin", "LinkedIn", p.get("linkedin", "")),
        ("website", "Website", p.get("website", "")),
        ("github", "GitHub", p.get("github", "")),
    ]
    contact_urls = {
        "linkedin": str(p.get("linkedin_url", "") or "").strip(),
        "website": str(p.get("website_url", "") or "").strip(),
        "github": str(p.get("github_url", "") or "").strip(),
    }
    contacts = []
    for k, lbl, v in contacts_raw:
        display_val = str(v or "").strip()
        href_val = contact_urls.get(k, "")
        if display_val or (k in {"linkedin", "website", "github"} and href_val):
            contacts.append((k, lbl, display_val))
    icon_map = {
        "email": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='currentColor'><path d='M0 4a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2zm2-1a1 1 0 0 0-1 1v.217l7 4.2 7-4.2V4a1 1 0 0 0-1-1zm13 2.383-4.708 2.825L15 11.105zm-.034 6.876-5.64-3.471L8 9.583l-1.326-.795-5.64 3.47A1 1 0 0 0 2 13h12a1 1 0 0 0 .966-.741M1 11.105l4.708-2.897L1 5.383z'/></svg>",
        "phone": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='currentColor'><path d='M3.654 1.328a.678.678 0 0 0-1.015-.063L1.605 2.3c-.483.484-.661 1.169-.45 1.77a17.6 17.6 0 0 0 4.168 6.608 17.6 17.6 0 0 0 6.608 4.168c.601.211 1.286.033 1.77-.45l1.034-1.034a.678.678 0 0 0-.063-1.015l-2.307-1.794a.68.68 0 0 0-.58-.122l-2.19.547a1.75 1.75 0 0 1-1.657-.459L5.482 8.062a1.75 1.75 0 0 1-.46-1.657l.548-2.19a.68.68 0 0 0-.122-.58z'/><path d='M1.884.511a1.745 1.745 0 0 1 2.612.163L6.29 2.98c.329.423.445.974.315 1.494l-.547 2.19a.68.68 0 0 0 .178.643l2.457 2.457a.68.68 0 0 0 .644.178l2.189-.547a1.75 1.75 0 0 1 1.494.315l2.306 1.794c.829.645.905 1.87.163 2.611l-1.034 1.034c-.74.74-1.846 1.065-2.877.702a18.6 18.6 0 0 1-7.01-4.42 18.6 18.6 0 0 1-4.42-7.009c-.362-1.03-.037-2.137.703-2.877z'/></svg>",
        "location": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='currentColor'><path d='M12.166 8.94c-.524 1.062-1.234 2.12-1.96 3.07A32 32 0 0 1 8 14.58a32 32 0 0 1-2.206-2.57c-.726-.95-1.436-2.008-1.96-3.07C3.304 7.867 3 6.862 3 6a5 5 0 0 1 10 0c0 .862-.305 1.867-.834 2.94M8 16s6-5.686 6-10A6 6 0 0 0 2 6c0 4.314 6 10 6 10'/><path d='M8 8a2 2 0 1 1 0-4 2 2 0 0 1 0 4m0 1a3 3 0 1 0 0-6 3 3 0 0 0 0 6'/></svg>",
        "website": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='currentColor'><path d='M0 8a8 8 0 1 1 16 0A8 8 0 0 1 0 8m7.5-6.923c-.67.204-1.335.82-1.887 1.855A8 8 0 0 0 5.145 4H7.5zM4.09 4a9.3 9.3 0 0 1 .64-1.539 7 7 0 0 1 .597-.933A7.03 7.03 0 0 0 2.255 4zm-.582 3.5c.03-.877.138-1.718.312-2.5H1.674a7 7 0 0 0-.656 2.5zM4.847 5a12.5 12.5 0 0 0-.338 2.5H7.5V5zM8.5 5v2.5h2.99a12.5 12.5 0 0 0-.337-2.5zM4.51 8.5a12.5 12.5 0 0 0 .337 2.5H7.5V8.5zm3.99 0V11h2.653c.187-.765.306-1.608.338-2.5zM5.145 12q.208.58.468 1.068c.552 1.035 1.218 1.65 1.887 1.855V12zm.182 2.472a7 7 0 0 1-.597-.933A9.3 9.3 0 0 1 4.09 12H2.255a7 7 0 0 0 3.072 2.472M3.82 11a13.7 13.7 0 0 1-.312-2.5h-2.49c.062.89.291 1.733.656 2.5zm6.853 3.472A7 7 0 0 0 13.745 12H11.91a9.3 9.3 0 0 1-.64 1.539 7 7 0 0 1-.597.933M8.5 12v2.923c.67-.204 1.335-.82 1.887-1.855q.26-.487.468-1.068zm3.68-1h2.146c.365-.767.594-1.61.656-2.5h-2.49a13.7 13.7 0 0 1-.312 2.5m2.802-3.5a7 7 0 0 0-.656-2.5H12.18c.174.782.282 1.623.312 2.5zM11.27 2.461c.247.464.462.98.64 1.539h1.835a7 7 0 0 0-3.072-2.472c.218.284.418.598.597.933M10.855 4a8 8 0 0 0-.468-1.068C9.835 1.897 9.17 1.282 8.5 1.077V4z'/></svg>",
        "linkedin": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='currentColor'><path d='M0 1.146C0 .513.526 0 1.175 0h13.65C15.474 0 16 .513 16 1.146v13.708c0 .633-.526 1.146-1.175 1.146H1.175C.526 16 0 15.487 0 14.854zm4.943 12.248V6.169H2.542v7.225zm-1.2-8.212c.837 0 1.358-.554 1.358-1.248-.015-.709-.52-1.248-1.342-1.248S2.4 3.226 2.4 3.934c0 .694.521 1.248 1.327 1.248zm4.908 8.212V9.359c0-.216.016-.432.08-.586.173-.431.568-.878 1.232-.878.869 0 1.216.662 1.216 1.634v3.865h2.401V9.25c0-2.22-1.184-3.252-2.764-3.252-1.274 0-1.845.7-2.165 1.193v.025h-.016l.016-.025V6.169h-2.4c.03.678 0 7.225 0 7.225z'/></svg>",
        "github": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='currentColor'><path d='M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8'/></svg>",
    }
    icons_class = "icons-on" if show_icons else "icons-off"

    def _classic_contact_row() -> str:
        link_fields = {"linkedin", "website", "github"}

        def _row(order: list[str], row_class: str) -> str:
            chunk: list[str] = []
            for field_key in order:
                raw_val = ""
                for k, _, v in contacts_raw:
                    if k == field_key:
                        raw_val = str(v or "").strip()
                        break
                disp, href = (
                    _normalize_contact_link(
                        field_key,
                        raw_val,
                        contact_urls.get(field_key, ""),
                    )
                    if field_key in link_fields
                    else (raw_val, "")
                )
                visible = bool(str(disp or "").strip())
                hidden = " style='display:none'" if not visible else ""
                ico = icon_map.get(field_key, "")
                if field_key in link_fields:
                    if href:
                        value_html = (
                            f"<a class='ci-link ci-val' data-cf='{field_key}' href='{_html_attr_escape(href)}' "
                            f"target='_blank' rel='noopener noreferrer'>{_html_escape(disp)}</a>"
                        )
                    else:
                        value_html = f"<span class='ci-val' data-cf='{field_key}'>{_html_escape(disp)}</span>"
                else:
                    value_html = f"<span class='ci-val'>{_html_escape(disp)}</span>"
                chunk.append(
                    f"<span class='ci-wrapper' data-cf='{field_key}'{hidden}>"
                    f"<span class='ci-sep' style='display:none'>\u00b7</span>"
                    f"<span class='ci-item'><span class='ci-ico'>{ico}</span>{value_html}</span>"
                    f"</span>"
                )
            return f"<div class='cv-contact-row {row_class}'>{''.join(chunk)}</div>"

        row_top = _row(["email", "phone", "location", "linkedin"], "row-top")
        row_bottom = _row(["website", "github"], "row-bottom")
        any_visible = bool(contacts)
        hidden_row = "" if any_visible else " style='display:none'"
        return f"<div id='cv-contact' class='cv-contact'{hidden_row}>{row_top}{row_bottom}</div>"

    def _modern_contact_stack() -> str:
        link_fields = {"linkedin", "website", "github"}
        parts = []
        for k, _, v in contacts_raw:
            val = str(v or "").strip()
            disp, href = (
                _normalize_contact_link(k, val, contact_urls.get(k, ""))
                if k in link_fields
                else (val, "")
            )
            ico = icon_map.get(k, "")
            hidden_attr = " style='display:none'" if not disp else ""
            if k in link_fields:
                if href:
                    value_html = (
                        f"<a class='ci-link ci-val' data-cf='{k}' href='{_html_attr_escape(href)}' "
                        f"target='_blank' rel='noopener noreferrer'>{_html_escape(disp)}</a>"
                    )
                else:
                    value_html = f"<span class='ci-val' data-cf='{k}'>{_html_escape(disp)}</span>"
            else:
                value_html = f"<span class='ci-val' data-cf='{k}'>{_html_escape(disp)}</span>"
            parts.append(
                f"<p class='contact-item' data-cf='{k}'{hidden_attr}>"
                f"<span class='ci-ico'>{ico}</span>"
                f"{value_html}"
                f"</p>"
            )
        return f"<div class='contact-stack'>{''.join(parts)}</div>"

    def _skills_list() -> list[str]:
        vals: list[str] = []
        for item in data.get("skills", {}).get("items", []):
            name_val = str(item.get("name", "")).strip()
            if name_val:
                vals.append(name_val)
        if not vals:
            for cat in data.get("skills", {}).get("categories", []):
                for it in cat.get("items", []):
                    txt = str(it).strip()
                    if txt:
                        vals.append(txt)
        return vals

    skill_values = _skills_list()

    def _date_range_html(start: str, end: str, current: bool = False) -> str:
        return _html_escape(_date_range(start, end, current))

    def _sec(title_text: str, inner: str) -> str:
        if not inner.strip():
            return ""
        return (
            "<section class='cv-sec'>"
            f"<h2 class='cv-sec-h'>{_html_escape(title_text)}</h2>"
            f"{inner}</section>"
        )

    def _sec_compact(title_text: str, inner: str) -> str:
        if not inner.strip():
            return ""
        return (
            "<section class='cv-sec cv-sec-compact'>"
            f"<h2 class='cv-sec-h'>{_html_escape(title_text)}</h2>"
            f"{inner}</section>"
        )

    def _summary_html() -> str:
        if not summary:
            return ""
        return f"<p id='cv-summary' class='cv-p'>{summary}</p>"

    def _experience_html() -> str:
        parts: list[str] = []
        for exp in data.get("experience", []) or []:
            if not _row_has_meaningful_data(exp):
                continue
            role = _html_escape(exp.get("role", ""))
            company = _html_escape(exp.get("company", ""))
            loc = _html_escape(exp.get("location", ""))
            desc = _html_escape(exp.get("description", ""))
            dr = _date_range_html(
                exp.get("start_date", ""), exp.get("end_date", ""), bool(exp.get("current", False))
            )
            bullets = [str(b).strip() for b in exp.get("bullets", []) if str(b).strip()]

            row_top = (
                "<div class='row-top'>"
                f"<div class='role'>{role}</div>"
                f"<div class='dr'>{dr}</div>"
                "</div>"
            )
            row_sub = f"<div class='row-sub'>{company}{(', ' + loc) if loc else ''}</div>"
            bullet_html = "".join(f"<li>{_html_escape(b)}</li>" for b in bullets)
            parts.append(
                "<div class='cv-entry'>"
                f"{row_top}{row_sub}"
                + (f"<p class='cv-p'>{desc}</p>" if desc else "")
                + (f"<ul class='cv-ul'>{bullet_html}</ul>" if bullet_html else "")
                + "</div>"
            )
        return "".join(parts)

    def _education_html() -> str:
        parts: list[str] = []
        for edu in data.get("education", []) or []:
            if not _row_has_meaningful_data(edu):
                continue
            inst = _html_escape(edu.get("institution", ""))
            degree = _html_escape(edu.get("degree", ""))
            field = _html_escape(edu.get("field", ""))
            loc = _html_escape(edu.get("location", ""))
            details = _html_escape(edu.get("description", edu.get("gpa", "")))
            dr = _date_range_html(
                edu.get("start_date", ""), edu.get("end_date", ""), bool(edu.get("current", False))
            )
            desc_left = " \u00b7 ".join([x for x in [degree, field] if x])

            parts.append(
                "<div class='cv-entry'>"
                "<div class='row-top'>"
                f"<div class='role'>{inst}</div>"
                f"<div class='dr'>{dr}</div>"
                "</div>"
                f"<div class='row-sub'>{desc_left}{(', ' + loc) if loc else ''}</div>"
                + (f"<p class='cv-p'>{details}</p>" if details else "")
                + "</div>"
            )
        return "".join(parts)

    def _projects_html() -> str:
        parts: list[str] = []
        for proj in data.get("projects", []) or []:
            if not _row_has_meaningful_data(proj):
                continue
            name_val = _html_escape(proj.get("name", ""))
            role_val = _html_escape(proj.get("role", ""))
            desc = _html_escape(proj.get("description", ""))
            link_disp, link_href = _normalize_contact_link(
                "website",
                str(proj.get("link", "") or ""),
                str(proj.get("link_url", "") or ""),
            )
            link_val = _html_escape(link_disp)
            link_href_attr = _html_attr_escape(link_href)
            tech = [str(x).strip() for x in proj.get("tech_stack", []) if str(x).strip()]
            dr = _date_range_html(proj.get("start_date", ""), proj.get("end_date", ""), False)
            row_sub = role_val or ""
            if tech:
                tech_line = _html_escape(", ".join(tech))
                row_sub = f"{row_sub}{' \u00b7 ' if row_sub else ''}{tech_line}"
            link_html = ""
            if link_val:
                if link_href:
                    link_html = (
                        f"<p class='cv-link'><a class='ci-link' href='{link_href_attr}' target='_blank' "
                        f"rel='noopener noreferrer'>{link_val}</a></p>"
                    )
                else:
                    link_html = f"<p class='cv-link'>{link_val}</p>"
            parts.append(
                "<div class='cv-entry'>"
                "<div class='row-top'>"
                f"<div class='role'>{name_val}</div>"
                f"<div class='dr'>{dr}</div>"
                "</div>"
                + (f"<div class='row-sub'>{row_sub}</div>" if row_sub else "")
                + (f"<p class='cv-p'>{desc}</p>" if desc else "")
                + link_html
                + "</div>"
            )
        return "".join(parts)

    def _languages_html() -> str:
        rows: list[str] = []
        for lang in data.get("languages", []) or []:
            nm = _html_escape(lang.get("language", ""))
            pf = _html_escape(lang.get("proficiency", ""))
            if not nm:
                continue
            rows.append(f"<div class='kv'><span>{nm}</span><span>{pf}</span></div>")
        return "".join(rows)

    def _certifications_html() -> str:
        rows: list[str] = []
        for cert in data.get("certifications", []) or []:
            nm = _html_escape(cert.get("name", ""))
            if not nm:
                continue
            issuer = _html_escape(cert.get("issuer", ""))
            dt = _html_escape(cert.get("date", ""))
            link_disp, link_href = _normalize_contact_link(
                "website",
                str(cert.get("link", "") or ""),
                str(cert.get("link_url", "") or ""),
            )
            link_val = _html_escape(link_disp)
            link_href_attr = _html_attr_escape(link_href)
            extra = " \u00b7 ".join([x for x in [issuer, dt] if x])
            link_html = ""
            if link_val:
                if link_href:
                    link_html = (
                        f"<p class='cv-link'><a class='ci-link' href='{link_href_attr}' target='_blank' "
                        f"rel='noopener noreferrer'>{link_val}</a></p>"
                    )
                else:
                    link_html = f"<p class='cv-link'>{link_val}</p>"
            rows.append(
                "<div class='cv-entry'>"
                f"<p class='cv-p'><strong>{nm}</strong>{(' \u2014 ' + extra) if extra else ''}</p>"
                + link_html
                + "</div>"
            )
        return "".join(rows)

    def _interests_html() -> str:
        vals = [str(x).strip() for x in (data.get("interests", []) or []) if str(x).strip()]
        if not vals:
            return ""
        return f"<p class='cv-p'>{_html_escape(', '.join(vals))}</p>"

    def _skills_bullet_columns_html(column_count: int) -> str:
        if not skill_values:
            return ""
        cols = max(1, min(3, int(column_count)))
        items = "".join(f"<li>{_html_escape(v)}</li>" for v in skill_values)
        return f"<ul class='skills-grid skills-cols-{cols}'>{items}</ul>"

    section_map = {
        "summary": _summary_html(),
        "experience": _experience_html(),
        "education": _education_html(),
        "skills": _skills_bullet_columns_html(3),
        "projects": _projects_html(),
        "languages": _languages_html(),
        "certifications": _certifications_html(),
        "interests": _interests_html(),
    }

    def _section_label(section_id: str) -> str:
        return SECTION_ID_TO_LABEL.get(section_id, section_id.replace("_", " ").title())

    def _ordered_sections(
        ids: list[str], compact: bool = False, labels: dict[str, str] | None = None
    ) -> str:
        html_parts: list[str] = []
        for sid in ids:
            if sid == "personal":
                continue
            if not vis.get(sid, True):
                continue
            inner = section_map.get(sid, "")
            if not inner.strip():
                continue
            label = (labels or {}).get(sid) or _section_label(sid)
            html_parts.append(_sec_compact(label, inner) if compact else _sec(label, inner))
        return "".join(html_parts)

    # Classic (ATS single column)
    classic_body = (
        f"<div class='cv-paper classic {icons_class}'>"
        "<header class='cv-head center'>"
        f"<h1 id='cv-name'{name_hidden_attr}>{name}</h1>"
        + (
            f"<p class='cv-title' id='cv-title'>{title}</p>"
            if title
            else "<p class='cv-title' id='cv-title' style='display:none'></p>"
        )
        + _classic_contact_row()
        + "</header>"
        + _ordered_sections(order, compact=False)
        + "</div>"
    )

    # Modern (CVReviewer-like blue sidebar)
    left_pref_modern = {"skills", "languages", "certifications", "interests"}
    left_modern_ids = [sid for sid in order if sid in left_pref_modern and vis.get(sid, True)]
    right_modern_ids = [
        sid
        for sid in order
        if sid not in left_pref_modern and sid != "personal" and vis.get(sid, True)
    ]
    modern_left_sections: list[str] = []
    for sid in left_modern_ids:
        if sid == "skills":
            modern_left_sections.append(_sec_compact("Skills", _skills_bullet_columns_html(2)))
        else:
            inner = section_map.get(sid, "")
            if inner.strip():
                modern_left_sections.append(_sec_compact(_section_label(sid), inner))

    # In both sidebar templates the summary follows the section order like every other
    # main-column section. It used to be pinned first, so dragging it did nothing there.
    modern_body = (
        f"<div class='cv-paper modern {icons_class}'>"
        "<div class='modern-grid'>"
        "<aside class='modern-left'>"
        f"<h1 id='cv-name'{name_hidden_attr}>{name}</h1>"
        + (
            f"<p class='cv-title' id='cv-title'>{title}</p>"
            if title
            else "<p class='cv-title' id='cv-title' style='display:none'></p>"
        )
        + _modern_contact_stack()
        + "".join(modern_left_sections)
        + "</aside>"
        "<main class='modern-right'>"
        + _ordered_sections(right_modern_ids, compact=False)
        + "</main>"
        + "</div></div>"
    )

    # Creative (CVReviewer-like light/colored sidebar)
    left_pref_creative = {"skills", "languages", "interests"}
    right_creative_ids = [
        sid
        for sid in order
        if sid not in left_pref_creative and sid != "personal" and vis.get(sid, True)
    ]
    left_creative_ids = [sid for sid in order if sid in left_pref_creative and vis.get(sid, True)]
    creative_left_sections: list[str] = []
    for sid in left_creative_ids:
        if sid == "skills":
            creative_left_sections.append(_sec_compact("Skills", _skills_bullet_columns_html(2)))
        else:
            inner = section_map.get(sid, "")
            if inner.strip():
                creative_left_sections.append(_sec_compact(_section_label(sid), inner))

    creative_body = (
        f"<div class='cv-paper creative {icons_class}'>"
        "<div class='creative-grid'>"
        "<aside class='creative-left'>"
        f"<h1 id='cv-name'{name_hidden_attr}>{name}</h1>"
        + (
            f"<p class='cv-title' id='cv-title'>{title}</p>"
            if title
            else "<p class='cv-title' id='cv-title' style='display:none'></p>"
        )
        + _modern_contact_stack()
        + "".join(creative_left_sections)
        + "</aside>"
        "<main class='creative-right'>"
        + _ordered_sections(right_creative_ids, compact=False, labels={"summary": "About Me"})
        + "</main>"
        + "</div></div>"
    )

    selected_body = classic_body
    if tpl == "modern":
        selected_body = modern_body
    elif tpl == "creative":
        selected_body = creative_body

    live_section_order = json.dumps([sid for sid in order if sid != "personal"])

    # The name and headings use the primary colour; the dark preview, or a pale accent,
    # could otherwise leave them unreadable (and flagged as hidden text on upload).
    primary = readable_on(cfg["primary"], paper_bg)
    primary_soft = f"{primary}1A"
    link_color = readable_on(cfg["link"], paper_bg)

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
* {{ box-sizing: border-box; }}
html, body {{ margin:0; padding:0; }}
body {{
  background:{bg_page};
  font-family:{cfg["font"]};
  color:{text};
  padding:0;
}}
.cv-paper {{
  width:100%;
  background:{paper_bg};
  color:{text};
  border:1px solid {line};
}}
.classic {{ padding:18px 38px; }}
.cv-head.center {{ text-align:center; margin-bottom:8px; }}
#cv-name {{ margin:0; font-size:{_sx(max(20, fs + 8))}px; font-weight:800; color:{primary}; line-height:1.1; }}
.cv-title {{ margin:3px 0 0; color:{muted}; font-size:{_sx(fs)}px; line-height:1.2; }}
.cv-contact {{ margin:5px 0 0; color:{muted}; font-size:{_sx(fs_xs)}px; line-height:1.28; display:flex; flex-direction:column; align-items:center; gap:2px; }}
.cv-contact-row {{ display:flex; align-items:center; justify-content:center; gap:0 1px; flex-wrap:wrap; }}
.ci-wrapper {{ display:inline-flex; align-items:center; min-width:0; flex-shrink:1; }}
.ci-item {{ display:inline-flex; align-items:center; gap:4px; vertical-align:middle; }}
.ci-sep {{ opacity:.75; margin:0 3px; }}
.ci-ico {{ width:{_sx(max(9, fs_xs + 1))}px; height:{_sx(max(9, fs_xs + 1))}px; display:inline-flex; color:currentColor; flex:0 0 auto; }}
.ci-ico svg {{ width:100%; height:100%; display:block; }}
.ci-val {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:{_sx(170)}px; }}
.ci-link {{ color:{link_color}; text-decoration:underline; text-decoration-thickness:1px; text-underline-offset:2px; }}
.ci-link:hover {{ filter:brightness(1.05); }}
.icons-off .ci-ico {{ display:none !important; }}
.cv-sec {{ margin-top:{max(7, es)}px; }}
.cv-sec-h {{
  margin:0 0 5px;
  font-size:{_sx(fs_xs)}px;
  text-transform:uppercase;
  letter-spacing:1px;
  font-weight:800;
  color:{primary};
  border-bottom:1.5px solid {primary};
  padding-bottom:3px;
}}
.cv-sec-compact .cv-sec-h {{
  border-bottom:1px solid {primary};
  font-size:{_sx(max(7, fs_xs - 1))}px;
  margin-bottom:4px;
}}
.cv-entry {{ margin:0 0 {max(5, es - 1)}px; }}
.row-top {{ display:flex; justify-content:space-between; gap:8px; align-items:flex-end; }}
.role {{ font-size:{_sx(fs)}px; font-weight:700; }}
.dr {{ font-size:{_sx(fs_xs)}px; color:{muted}; white-space:nowrap; }}
.row-sub {{ font-size:{_sx(fs_xs)}px; color:{muted}; margin-top:1px; font-style:italic; }}
.cv-ul {{ margin:3px 0 0 14px; padding:0; }}
.cv-ul li {{ margin:1px 0; font-size:{_sx(fs_xs)}px; line-height:{lh}; }}
.cv-p {{ margin:0 0 3px; font-size:{_sx(fs_xs)}px; line-height:{lh}; color:{text}; }}
.cv-link {{ margin:2px 0 0; font-size:{_sx(fs_xs)}px; color:{link_color}; word-break:break-word; }}
.kv {{ display:flex; justify-content:space-between; gap:8px; margin:0 0 3px; font-size:{_sx(fs_xs)}px; line-height:{lh}; }}
.skills-grid {{
  margin:0;
  padding-left:14px;
  display:grid;
  gap:2px 14px;
}}
.skills-grid li {{
  margin:0;
  font-size:{_sx(fs_xs)}px;
  line-height:{lh};
  break-inside:avoid;
}}
.skills-cols-2 {{ grid-template-columns:repeat(2, minmax(0, 1fr)); }}
.skills-cols-3 {{ grid-template-columns:repeat(3, minmax(0, 1fr)); }}

/* Modern template */
.modern .modern-grid {{ display:grid; grid-template-columns: 32% 68%; }}
.modern-left {{
  background:{primary};
  color:#ffffff;
  padding:16px 14px;
  border-right:1px solid {line};
}}
.modern-left #cv-name {{ color:#ffffff; font-size:{_sx(max(18, fs + 7))}px; }}
.modern-left .cv-title {{ color:#dbeafe; }}
.contact-stack {{ margin-top:8px; }}
.contact-stack p {{
  margin:0 0 4px;
  font-size:{_sx(fs_xs)}px;
  line-height:{lh};
  color:inherit;
  word-break:break-word;
}}
.contact-item {{ display:flex; align-items:flex-start; gap:6px; }}
.modern-left .cv-sec {{ margin-top:{max(6, es - 1)}px; }}
.modern-left .cv-sec-h {{
  color:#ffffff;
  border-bottom:1px solid rgba(255,255,255,0.45);
}}
.modern-left .cv-p, .modern-left .kv, .modern-left .row-sub {{ color:#eff6ff; }}
.modern-left .skills-grid li {{ color:#eff6ff; }}
.modern-left .ci-val {{ color:#ffffff; }}
.modern-left .ci-link {{ color:#ffffff; text-decoration-color:rgba(255,255,255,0.75); }}
.modern-left .ci-link:hover {{ color:#ffffff; filter:none; }}
.modern-right {{ padding:14px 16px; }}

/* Creative template */
.creative .creative-grid {{ display:grid; grid-template-columns: 30% 70%; }}
.creative-left {{
  background:{primary_soft};
  border-right:2px solid {primary};
  padding:14px 12px;
}}
.creative-left #cv-name {{ font-size:{_sx(max(18, fs + 7))}px; color:{primary}; }}
.creative-left .cv-title {{ color:{muted}; }}
.creative-left .cv-sec-h {{
  color:{primary};
  border-bottom:1px solid {primary};
}}
.creative-right {{ padding:14px 16px; }}
.creative-right .cv-entry {{
  border-left:2px solid {primary_soft};
  padding-left:10px;
}}
</style>
</head>
<body>
{selected_body}
<script>
function setRealtimeIcons(on) {{
  var papers = document.querySelectorAll('.cv-paper');
  for (var i = 0; i < papers.length; i++) {{
    papers[i].classList.toggle('icons-on', !!on);
    papers[i].classList.toggle('icons-off', !on);
  }}
}}

var __liveSectionOrder = {live_section_order};
var __liveSectionRank = (function() {{
  var out = {{}};
  for (var i = 0; i < __liveSectionOrder.length; i++) out[__liveSectionOrder[i]] = i;
  return out;
}})();

function updateClassicSeps() {{
  var rows = document.querySelectorAll('#cv-contact .cv-contact-row');
  for (var r = 0; r < rows.length; r++) {{
    var wrappers = rows[r].querySelectorAll('.ci-wrapper');
    var firstVisible = true;
    var anyInRow = false;
    for (var i = 0; i < wrappers.length; i++) {{
      if (wrappers[i].style.display === 'none') continue;
      anyInRow = true;
      var sep = wrappers[i].querySelector('.ci-sep');
      if (sep) sep.style.display = firstVisible ? 'none' : '';
      firstVisible = false;
    }}
    rows[r].style.display = anyInRow ? '' : 'none';
  }}
  var contact = document.getElementById('cv-contact');
  if (contact) {{
    var allVisibleWrappers = contact.querySelectorAll('.ci-wrapper');
    var anyVis = false;
    for (var j = 0; j < allVisibleWrappers.length; j++) {{
      if (allVisibleWrappers[j].style.display !== 'none') {{ anyVis = true; break; }}
    }}
    contact.style.display = anyVis ? '' : 'none';
  }}
}}

function coerceContactHref(raw) {{
  var v = String(raw || '').trim();
  if (!v) return '';
  var lower = v.toLowerCase();
  if (lower.indexOf('http://') === 0 || lower.indexOf('https://') === 0 || lower.indexOf('mailto:') === 0 || lower.indexOf('tel:') === 0) {{
    return v;
  }}
  return 'https://' + v.replace(/^\\/+/, '');
}}

var __contactTextByField = {{}};
var __contactLinkByField = {{
  linkedin: '',
  website: '',
  github: ''
}};

function normalizeContactLink(cf, rawText, rawLink) {{
  var text = String(rawText || '').trim();
  var link = String(rawLink || '').trim();
  var href = '';
  if (link) {{
    href = coerceContactHref(link);
  }}
  return {{ text: text, href: href }};
}}

function setContactField(cf, v) {{
  __contactTextByField[cf] = String(v || '');
  var wrapper = document.querySelector('#cv-contact .ci-wrapper[data-cf="' + cf + '"]');
  var linkData = normalizeContactLink(cf, v, __contactLinkByField[cf] || '');
  var isLinkField = (cf === 'linkedin' || cf === 'website' || cf === 'github');
  var textValue = isLinkField ? linkData.text : String(v || '').trim();
  if (wrapper) {{
    var valEl = wrapper.querySelector('.ci-val');
    if (isLinkField && valEl) {{
      if (linkData.href && valEl.tagName !== 'A') {{
        var linkEl = document.createElement('a');
        linkEl.className = valEl.className;
        linkEl.setAttribute('data-cf', cf);
        linkEl.setAttribute('target', '_blank');
        linkEl.setAttribute('rel', 'noopener noreferrer');
        valEl.replaceWith(linkEl);
        valEl = linkEl;
      }} else if (!linkData.href && valEl.tagName === 'A') {{
        var spanEl = document.createElement('span');
        spanEl.className = valEl.className;
        spanEl.setAttribute('data-cf', cf);
        valEl.replaceWith(spanEl);
        valEl = spanEl;
      }}
    }}
    if (valEl) {{
      valEl.textContent = textValue;
      if (isLinkField && valEl.tagName === 'A') {{
        if (linkData.href) valEl.setAttribute('href', linkData.href);
        else valEl.removeAttribute('href');
      }}
    }}
    wrapper.style.display = textValue ? '' : 'none';
    updateClassicSeps();
  }}
  var item = document.querySelector('.contact-item[data-cf="' + cf + '"]');
  if (item) {{
    var valEl2 = item.querySelector('.ci-val');
    if (isLinkField && valEl2) {{
      if (linkData.href && valEl2.tagName !== 'A') {{
        var linkEl2 = document.createElement('a');
        linkEl2.className = valEl2.className;
        linkEl2.setAttribute('data-cf', cf);
        linkEl2.setAttribute('target', '_blank');
        linkEl2.setAttribute('rel', 'noopener noreferrer');
        valEl2.replaceWith(linkEl2);
        valEl2 = linkEl2;
      }} else if (!linkData.href && valEl2.tagName === 'A') {{
        var spanEl2 = document.createElement('span');
        spanEl2.className = valEl2.className;
        spanEl2.setAttribute('data-cf', cf);
        valEl2.replaceWith(spanEl2);
        valEl2 = spanEl2;
      }}
    }}
    if (valEl2) {{
      valEl2.textContent = textValue;
      if (isLinkField && valEl2.tagName === 'A') {{
        if (linkData.href) valEl2.setAttribute('href', linkData.href);
        else valEl2.removeAttribute('href');
      }}
    }}
    item.style.display = textValue ? '' : 'none';
  }}
}}

function setContactLink(cf, rawLink) {{
  __contactLinkByField[cf] = String(rawLink || '').trim();
  setContactField(cf, __contactTextByField[cf] || '');
}}

function __liveSectionTitle(key, label) {{
  if (key.indexOf('cvb_exp_') === 0) return 'WORK EXPERIENCE';
  if (key.indexOf('cvb_edu_') === 0) return 'EDUCATION';
  if (key.indexOf('cvb_skill_') === 0) return 'SKILLS';
  if (key.indexOf('cvb_proj_') === 0) return 'PROJECTS';
  if (key.indexOf('cvb_lang_') === 0) return 'LANGUAGES';
  if (key.indexOf('cvb_cert_') === 0) return 'CERTIFICATIONS';
  if (key.indexOf('cvb_interest_') === 0 || key.indexOf('cvb_interests') === 0) return 'INTERESTS';
  if (key === 'cvb_summary') return 'PROFESSIONAL SUMMARY';
  return (label || 'DETAILS').toUpperCase();
}}

function __liveSectionIdForKey(key) {{
  if (key.indexOf('cvb_exp_') === 0) return 'experience';
  if (key.indexOf('cvb_edu_') === 0) return 'education';
  if (key.indexOf('cvb_skill_') === 0) return 'skills';
  if (key.indexOf('cvb_proj_') === 0) return 'projects';
  if (key.indexOf('cvb_lang_') === 0) return 'languages';
  if (key.indexOf('cvb_cert_') === 0) return 'certifications';
  if (key.indexOf('cvb_interest_') === 0 || key.indexOf('cvb_interests') === 0) return 'interests';
  if (key === 'cvb_summary') return 'summary';
  return '';
}}

function __liveTargetRoot(paper) {{
  return paper.querySelector('.modern-right, .creative-right') || paper;
}}

function __liveEnterUserMode(clearDemo) {{
  var paper = document.querySelector('.cv-paper');
  if (!paper) return null;
  if (!paper.dataset.liveUserMode && clearDemo) {{
    var demoSections = paper.querySelectorAll('.cv-sec, .cv-sec-compact');
    for (var i = 0; i < demoSections.length; i++) demoSections[i].remove();
  }}
  if (!paper.dataset.liveUserMode) paper.dataset.liveUserMode = '1';
  var target = __liveTargetRoot(paper);
  var root = target.querySelector('#cv-live-root');
  if (!root) {{
    root = document.createElement('div');
    root.id = 'cv-live-root';
    target.appendChild(root);
  }}
  return root;
}}

function __liveUpsertField(key, label, value) {{
  var personalKeys = {{
    cvb_full_name: 1,
    cvb_prof_title: 1,
    cvb_email: 1,
    cvb_phone: 1,
    cvb_location: 1,
    cvb_website: 1,
    cvb_linkedin: 1,
    cvb_github: 1,
    cvb_website_url: 1,
    cvb_linkedin_url: 1,
    cvb_github_url: 1
  }};
  if (personalKeys[key]) return;
  // Only a keystroke (cv-rt-user-mode) may swap the formatted sections for plain
  // lines. The load and button-click syncs replay values this preview was already
  // rendered from, so before a keystroke they must leave it alone.
  var paper = document.querySelector('.cv-paper');
  if (!paper || !paper.dataset.liveUserMode) return;

  var root = __liveEnterUserMode(true);
  if (!root) return;
  var sectionId = __liveSectionIdForKey(key);
  var rank = (sectionId && Object.prototype.hasOwnProperty.call(__liveSectionRank, sectionId))
    ? __liveSectionRank[sectionId]
    : 999;
  var secId = __liveSectionTitle(key, label).toLowerCase().replace(/[^a-z0-9]+/g, '-');
  var sec = root.querySelector('[data-live-sec="' + secId + '"]');
  if (!sec) {{
    sec = document.createElement('section');
    sec.className = 'cv-sec';
    sec.setAttribute('data-live-sec', secId);
    sec.setAttribute('data-live-rank', String(rank));
    sec.innerHTML = "<h2 class='cv-sec-h'>" + __liveSectionTitle(key, label) + "</h2><div class='cv-live-lines'></div>";
    var inserted = false;
    var children = root.querySelectorAll('[data-live-sec]');
    for (var ci = 0; ci < children.length; ci++) {{
      var childRank = parseInt(children[ci].getAttribute('data-live-rank') || '999', 10);
      if (rank < childRank) {{
        root.insertBefore(sec, children[ci]);
        inserted = true;
        break;
      }}
    }}
    if (!inserted) root.appendChild(sec);
  }}
  var lines = sec.querySelector('.cv-live-lines');
  if (!lines) return;

  var val = (value || '').trim();
  var line = lines.querySelector('[data-live-key="' + key + '"]');
  if (!val) {{
    if (line) line.remove();
    if (!lines.children.length) sec.remove();
    return;
  }}
  if (!line) {{
    line = document.createElement('p');
    line.className = 'cv-p';
    line.setAttribute('data-live-key', key);
    lines.appendChild(line);
  }}
  var cleanLabel = (label || key).replace(/\\s+/g, ' ').trim();
  line.textContent = cleanLabel + ': ' + val;
}}

updateClassicSeps();

window.addEventListener('message', function(ev) {{
  var d = ev.data;
  if (!d) return;
  if (d.type === 'cv-rt-user-mode') {{
    __liveEnterUserMode(true);
    return;
  }}
  if (d.type === 'cv-rt-widget') {{
    __liveUpsertField(String(d.key || ''), String(d.label || ''), String(d.value || ''));
    return;
  }}
  if (d.type === 'cv-rt-icons-toggle') {{
    setRealtimeIcons(!!d.on);
    return;
  }}
  if (d.type !== 'cv-rt-update') return;

  var el, val;
  if (d.field === 'cvb_full_name') {{
    el = document.getElementById('cv-name');
    if (el) {{
      val = (d.value || '').trim();
      el.textContent = val;
      el.style.display = val ? '' : 'none';
    }}
    return;
  }}
  if (d.field === 'cvb_prof_title') {{
    el = document.getElementById('cv-title');
    if (el) {{
      val = (d.value || '').trim();
      el.textContent = val;
      el.style.display = val ? '' : 'none';
    }}
    return;
  }}
  if (d.field === 'cvb_summary') {{
    el = document.getElementById('cv-summary');
    if (el) {{
      val = (d.value || '').trim();
      el.textContent = val;
      el.style.display = val ? '' : 'none';
    }} else {{
      __liveUpsertField('cvb_summary', 'Professional Summary', String(d.value || ''));
    }}
    return;
  }}
  var keyMap = {{
    cvb_email: 'email',
    cvb_phone: 'phone',
    cvb_location: 'location',
    cvb_website: 'website',
    cvb_linkedin: 'linkedin',
    cvb_github: 'github'
  }};
  if (keyMap[d.field]) {{
    setContactField(keyMap[d.field], (d.value || '').trim());
    return;
  }}
  var linkKeyMap = {{
    cvb_website_url: 'website',
    cvb_linkedin_url: 'linkedin',
    cvb_github_url: 'github'
  }};
  if (linkKeyMap[d.field]) {{
    setContactLink(linkKeyMap[d.field], (d.value || '').trim());
  }}
}});
</script>
</body>
</html>"""

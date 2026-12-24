"""CV Builder page — 3-panel workspace (left rail · editor · preview)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from src.auth_utils import get_session_user
from src.rate_limit import RateLimitExceeded
from src.services import records
from src.ui.cv_builder_assets import (
    _inject_builder_css_native,
    _inject_builder_final_alignment_overrides,
    _inject_middle_section_exact_css,
    _inject_realtime_js,
    _inject_reset_popup_native_js,
    _inject_sections_relay_js,
)
from src.ui.cv_builder_constants import (
    A4_HEIGHT_PX,
    A4_WIDTH_PX,
    ACCENT_COLORS,
    CVB_ENTRY_SPACING_VALUES,
    CVB_LINE_HEIGHT_VALUES,
    CVB_PDF_TYPOGRAPHY_SCALE,
    CVB_SCALE_VALUES,
    CVB_ZOOM_LEVELS,
    FONT_OPTIONS,
    SECTION_ADD_BUTTON_BY_ID,
    SECTION_ICON_BY_ID,
    SECTION_ID_TO_LABEL,
    SECTION_IDS,
    TEMPLATE_CHOICES,
)
from src.ui.cv_builder_forms import (
    _certifications_section,
    _education_section,
    _experience_section,
    _interests_section,
    _languages_section,
    _personal_section,
    _projects_section,
    _skills_section,
    _summary_section,
)
from src.ui.cv_builder_html import _build_preview_source, generate_cv_html
from src.ui.cv_builder_pdf import (
    _build_pdf_ready_html,
    _render_html_to_pdf_bytes,
    charge_pdf_export,
)
from src.ui.cv_builder_state import (
    _builder_backup_data,
    _clear_link_query_params,
    _init_builder,
    _rerun_resume_builder,
    collect_cv_data,
    load_cv_into_builder,
)
from src.ui.cv_builder_value_utils import (
    _coerce_bool,
    _default_zoom_for_template,
    _html_escape,
    _normalize_section_order,
    _normalize_section_visibility,
    _normalize_template,
    _safe_float,
    _safe_int,
)

_logger = logging.getLogger(__name__)


# ─── Load from and save to the database ────────────────────────────────────────


def _load_cv_for_builder_if_requested() -> None:
    load_id = st.session_state.pop("cvb_load_id", None)
    if not load_id:
        return
    user = get_session_user()
    if not user:
        return
    cv = records.get_cv(user["id"], load_id)
    if cv:
        load_cv_into_builder(cv)
        st.session_state["ui_toast"] = {"message": f"Loaded '{cv.title}'", "icon": "✅"}
    else:
        st.warning("CV not found.")


def _save_cv(cv_data: dict, title: str, template: str) -> bool:
    user = get_session_user()
    if not user:
        st.warning("Please sign in to save your CV.")
        return False
    try:
        cv_id = records.save_cv(
            user["id"],
            st.session_state.get("cvb_loaded_cv_id"),
            title=title,
            template=template,
            data=cv_data,
        )
    except Exception:
        _logger.exception("Could not save a resume from the builder")
        return False
    st.session_state["cvb_loaded_cv_id"] = cv_id
    return True


# ─── PDF / backup helpers ─────────────────────────────────────────────────────


PDF_EXPORT_FAILED = "The PDF could not be made. Please try again in a moment."
IMPORT_FAILED = "That file could not be imported. Choose a Backup file saved from this builder."


# Bounded: each entry holds a whole PDF, and the cache is shared by every session.
@st.cache_data(show_spinner=False, max_entries=64, ttl=3600)
def _cached_generate_cv_pdf(
    data_json: str,
    template: str,
    accent_color: str | None,
    font_family: str | None,
    font_size: int,
    line_height: float,
    entry_spacing: int,
    show_icons: bool,
    preview_dark: bool,
    section_visibility_json: str,
    section_order_json: str,
) -> tuple[bytes | None, str]:
    try:
        cv_data = json.loads(data_json) if data_json else {}
        section_visibility = (
            json.loads(section_visibility_json) if section_visibility_json else None
        )
        section_order = json.loads(section_order_json) if section_order_json else None
        preview_source = _build_preview_source(cv_data)
        preview_html = generate_cv_html(
            preview_source,
            template,
            accent_color=accent_color,
            font_family=font_family,
            font_size=font_size,
            line_height=line_height,
            entry_spacing=entry_spacing,
            show_icons=show_icons,
            preview_dark=preview_dark,
            section_visibility=section_visibility,
            section_order=section_order,
            typography_scale=CVB_PDF_TYPOGRAPHY_SCALE,
        )
        pdf_ready_html = _build_pdf_ready_html(preview_html)
        return _render_html_to_pdf_bytes(pdf_ready_html), ""
    except Exception:
        _logger.exception("Could not render the builder's PDF")
        return None, PDF_EXPORT_FAILED


def _pdf_request_payload(
    cv_data: dict,
    template: str,
    accent_color: str | None,
    font_family: str | None,
    font_size: int,
    line_height: float,
    entry_spacing: int,
    show_icons: bool,
    preview_dark: bool,
    section_visibility: dict[str, bool],
    section_order: list[str],
) -> tuple[str, tuple]:
    data_json = json.dumps(cv_data, sort_keys=True)
    section_visibility_json = json.dumps(section_visibility, sort_keys=True)
    section_order_json = json.dumps(section_order)
    payload = {
        "data_json": data_json,
        "template": template,
        "accent_color": accent_color,
        "font_family": font_family,
        "font_size": font_size,
        "line_height": line_height,
        "entry_spacing": entry_spacing,
        "show_icons": show_icons,
        "preview_dark": preview_dark,
        "section_visibility_json": section_visibility_json,
        "section_order_json": section_order_json,
    }
    payload_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return payload_hash, (
        data_json,
        template,
        accent_color,
        font_family,
        font_size,
        line_height,
        entry_spacing,
        show_icons,
        preview_dark,
        section_visibility_json,
        section_order_json,
    )


def _get_backup_json() -> str:
    return json.dumps(_builder_backup_data(st.session_state), indent=2, default=str)


def _build_resume_pdf_filename(ss: Mapping[Any, Any]) -> str:
    full_name = str(ss.get("cvb_full_name", "") or "").strip()
    cv_title = str(ss.get("cvb_cv_title", "") or "").strip()

    if full_name:
        base = f"{full_name}_CV"
    elif cv_title:
        base = cv_title
    else:
        base = "resume"

    base = re.sub(r"\s+", "_", base)
    base = re.sub(r'[<>:"/\\|?*\r\n\t]+', "_", base).strip(" ._")
    if not base:
        base = "resume"
    return f"{base}.pdf"


def _import_from_json(uploaded_file) -> None:
    try:
        payload = uploaded_file.read()
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.decode("utf-8")
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("Backup payload must be a JSON object.")
        # Backups made before the export was filtered carry every widget key too.
        data = _builder_backup_data(data)
        for k in [k for k in st.session_state.keys() if str(k).startswith("cvb_")]:
            st.session_state.pop(k, None)
        _clear_link_query_params()
        for k, v in data.items():
            st.session_state[k] = v
        _init_builder()
        st.session_state["cvb_show_import"] = False
        _rerun_resume_builder()
    except Exception:
        _logger.warning("Could not import a builder backup", exc_info=True)
        st.error(IMPORT_FAILED)


def _reset_all() -> None:
    keys = [k for k in st.session_state if k.startswith("cvb_")]
    for k in keys:
        del st.session_state[k]
    _clear_link_query_params()
    _init_builder()


def _render_backup_button_fragment(backup_payload: str) -> None:
    st.download_button(
        "Backup",
        data=backup_payload,
        file_name="cv_backup.json",
        mime="application/json",
        key="cvb_toolbar_backup",
        on_click="ignore",
    )


def _render_save_button_fragment(template: str) -> None:
    ss = st.session_state
    if st.button("Save", key="cvb_toolbar_save"):
        cv_data = collect_cv_data()
        title = (
            ss.get("cvb_cv_title", "") or ss.get("cvb_toolbar_title_native", "") or "My Resume"
        ).strip()
        if _save_cv(cv_data, title, template):
            ss["cvb_cv_title"] = title
            ss["cvb_last_saved"] = datetime.now().strftime("%I:%M %p")
            _rerun_resume_builder()
        else:
            st.error("Save failed.")


def _render_sections_list_component(
    section_order: list[str], visibility: dict[str, bool], is_dark: bool
) -> None:
    """Render a unified section list via components.html with SortableJS.

    Each row is [grip SVG | truncated label | eye SVG] — all inside one card.
    Order and visibility changes are
    communicated back to Streamlit via a hidden text-input bridge widget.
    """
    ITEM_H = 46
    ITEM_GAP = 8
    n = len(section_order)
    comp_h = max(n * (ITEM_H + ITEM_GAP) + 8, 44)

    bg = "#1e293b" if is_dark else "#ffffff"
    border = "#334155" if is_dark else "#d3dce8"
    text = "#e2e8f0" if is_dark else "#0f172a"
    muted = "#94a3b8" if is_dark else "#64748b"
    hov = "#60a5fa" if is_dark else "#0a64ca"
    pg_bg = "transparent"

    def _item(sid: str) -> str:
        label = f'<span class="sec-label">{SECTION_ID_TO_LABEL.get(sid, sid.title())}</span>'
        if sid == "personal":
            # The resume's header: always first and always shown, so its row has no grip
            # and no eye. Both used to be here; the eye hid only the editor card.
            return f'<li class="sec-item sec-fixed" data-id="{sid}"><span class="grip-gap"></span>{label}</li>'
        return (
            f'<li class="sec-item" data-id="{sid}">'
            '<button type="button" class="grip-btn" tabindex="-1" aria-label="Drag to reorder"></button>'
            f"{label}"
            f'<button type="button" class="eye-btn" data-visible="{str(visibility.get(sid, True)).lower()}"'
            ' aria-label="Toggle visibility"></button>'
            "</li>"
        )

    items_html = "".join(_item(sid) for sid in section_order)

    html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8">
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:{pg_bg};overflow:hidden;font-family:system-ui,-apple-system,sans-serif}}
#sl{{list-style:none;padding:4px 0 2px}}
.sec-item{{
  display:flex;align-items:center;gap:8px;
  padding:0 12px;
  background:{bg};border:1px solid {border};border-radius:8px;
  margin-bottom:{ITEM_GAP}px;height:{ITEM_H}px;
  cursor:default;user-select:none;overflow:hidden;
  transition:border-color .12s,box-shadow .12s;
}}
.sec-item:hover{{border-color:{hov};box-shadow:0 2px 6px rgba(2,132,199,.10)}}
.sec-item.s-ghost{{opacity:.3;background:{bg}}}
.sec-item.s-chosen{{border-color:{hov};box-shadow:0 4px 12px rgba(2,132,199,.15)}}
.grip-btn{{
  cursor:grab;color:{muted};border:none;background:none;
  padding:2px;display:flex;align-items:center;flex-shrink:0;
  border-radius:4px;transition:color .12s;
}}
.grip-btn:hover{{color:{text}}}
.grip-gap{{width:18px;flex-shrink:0}}
.grip-btn:active{{cursor:grabbing}}
.sec-label{{
  flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
  font-size:14px;font-weight:600;color:{text};line-height:1.2;
}}
.eye-btn{{
  border:none;background:none;padding:2px;cursor:pointer;
  color:{muted};display:flex;align-items:center;flex-shrink:0;
  border-radius:4px;transition:color .12s,background-color .12s;
}}
.eye-btn:hover{{color:#fde047;background:rgba(250,204,21,.18);}}
.eye-btn.sec-off{{color:#cbd5e1}}
</style>
</head>
<body>
<ul id="sl">{items_html}</ul>
<script src="https://cdn.jsdelivr.net/npm/sortablejs@1.15.2/Sortable.min.js" integrity="sha384-BSxuMLxX+FCbTdYec3TbXlnMGEEM2QXTFdtDaveen71o+jswm2J36+xFqp8k4VHM" crossorigin="anonymous"></script>
<script>
var GRIP='<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="none"><circle cx="9" cy="5" r="1.5"/><circle cx="9" cy="12" r="1.5"/><circle cx="9" cy="19" r="1.5"/><circle cx="15" cy="5" r="1.5"/><circle cx="15" cy="12" r="1.5"/><circle cx="15" cy="19" r="1.5"/></svg>';
var EYON='<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
var EYOFF='<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" y1="2" x2="22" y2="22"/></svg>';

document.querySelectorAll('.grip-btn').forEach(function(b){{b.innerHTML=GRIP;}});
document.querySelectorAll('.eye-btn').forEach(function(b){{
  var v=b.dataset.visible==='true';
  b.innerHTML=v?EYON:EYOFF;
  if(!v) b.classList.add('sec-off');
}});

function sendEyeToggle(secId){{
  try{{window.parent.postMessage({{type:'cvb-eye-toggle',sectionId:secId}},'*');}}catch(e){{}}
}}
function sendDragEnd(movedId,newPos){{
  try{{window.parent.postMessage({{type:'cvb-drag-end',movedId:movedId,newPos:newPos}},'*');}}catch(e){{}}
}}

if(typeof Sortable!=='undefined'){{
  Sortable.create(document.getElementById('sl'),{{
    animation:150,handle:'.grip-btn',
    ghostClass:'s-ghost',chosenClass:'s-chosen',
    // Personal Information stays first: it cannot be picked up, and nothing can be
    // dropped above it.
    filter:'.sec-fixed',
    onMove:function(evt){{
      return !(evt.related && evt.related.classList.contains('sec-fixed') && !evt.willInsertAfter);
    }},
    onEnd:function(evt){{
      if(!evt || evt.oldIndex === evt.newIndex) return;
      sendDragEnd(evt.item.dataset.id, evt.newIndex);
    }}
  }});
}}

document.querySelectorAll('.eye-btn').forEach(function(btn){{
  btn.addEventListener('click',function(e){{
    e.preventDefault();
    e.stopPropagation();
    var v=this.dataset.visible==='true';
    this.dataset.visible=String(!v);
    this.innerHTML=!v?EYON:EYOFF;
    this.classList.toggle('sec-off',v);
    sendEyeToggle(this.closest('.sec-item').dataset.id);
  }});
}});
</script>
</body></html>"""

    components.html(html, height=comp_h, scrolling=False)


def _render_style_component(
    current_accent: str,
    font_size: int,
    line_height: float,
    entry_spacing: int,
    show_icons: bool,
    is_dark: bool,
) -> None:
    """STYLE section as a custom HTML component.

    Accent swatches (24px circles, 4-per-row grid, ring-2 on selected),
    Font Scale / Line Height / Entry Spacing sliders (6px track),
    Show icons toggle switch (36x20px, sliding thumb).
    All interactions via postMessage -> relay -> hidden buttons.
    """
    lbl_color = "#94a3b8" if is_dark else "#64748b"
    txt_color = "#f1f5f9" if is_dark else "#0f172a"
    track_bg = "#334155" if is_dark else "#e2e8f0"
    tog_off = "#475569" if is_dark else "#e2e8f0"
    ring_bg = "#1e293b" if is_dark else "#ffffff"
    value_color = "#93c5fd" if is_dark else "#0b5cb8"
    sw_border = "#475569" if is_dark else "#cbd5e1"

    # Font scale: clamp to 0.80-1.30 snapped to nearest 0.05
    raw_scale = font_size / 11.0
    scale = max(0.80, min(1.30, round(raw_scale / 0.05) * 0.05))

    # Line height: clamp to 1.0-2.0 snapped to nearest 0.1
    lh = max(1.0, min(2.0, round(line_height / 0.1) * 0.1))

    # Entry spacing: clamp to 0-24 snapped to nearest 2
    es = max(0, min(24, round(entry_spacing / 2) * 2))
    spacing_scale = es / 8.0

    # Build swatches — 4 per row using CSS grid so they never overflow
    accent_name_by_hex = {
        "#2563eb": "Blue",
        "#4f46e5": "Indigo",
        "#059669": "Emerald",
        "#d97706": "Orange",
        "#dc2626": "Red",
        "#64748b": "Slate",
        "#9db6a8": "Muted Mint",
        "#93a8c3": "Soft Steel Blue",
        "#7a8f7a": "Sage",
    }
    swatches_html = ""
    for i, color in enumerate(ACCENT_COLORS):
        active = color.lower() == (current_accent or "").lower()
        sel_cls = " sel" if active else ""
        color_label = accent_name_by_hex.get(color.lower(), "Accent Color")
        swatches_html += (
            f"<button class='sw{sel_cls}' data-idx='{i}' "
            f"style='background:{color}' title='{color_label}'></button>"
        )

    icons_on = "on" if show_icons else ""

    html = f"""<!DOCTYPE html><html><head><meta charset='UTF-8'>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{background:transparent;font-family:Poppins,Montserrat,system-ui,-apple-system,sans-serif;overflow:hidden;padding:2px 0 4px;}}
.lbl{{font-size:12px;font-weight:500;color:{lbl_color};display:block;margin-bottom:8px;line-height:1.2;}}
.swatches{{display:flex;flex-wrap:wrap;gap:8px;width:220px;max-width:100%;padding:4px 6px 2px;box-sizing:border-box;}}
.sw{{
  width:28px;height:28px;border-radius:999px;border:none;cursor:pointer;
  box-shadow:0 0 0 1px {sw_border};outline:none;border:2px solid transparent;
  transition:transform 0.12s,box-shadow 0.12s;
}}
.sw:hover{{transform:scale(1.05);}}
.sw.sel{{transform:none;border-color:#2563eb;box-shadow:inset 0 0 0 2px {ring_bg},0 0 0 1px #2563eb;}}
.section{{margin-top:14px;padding-right:14px;}}
.row-lbl{{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:5px;padding-right:4px;}}
.row-lbl span{{font-size:13px;font-weight:500;color:{lbl_color};}}
.row-lbl strong{{font-size:13px;font-weight:700;color:{value_color};padding-right:6px;}}
input[type=range]{{
  -webkit-appearance:none;width:100%;height:6px;border-radius:9999px;
  background:{track_bg};cursor:pointer;outline:none;border:none;
}}
input[type=range]::-webkit-slider-thumb{{
  -webkit-appearance:none;width:14px;height:14px;border-radius:50%;
  background:#2563eb;cursor:pointer;
  box-shadow:0 1px 3px rgba(0,0,0,0.25);transition:transform 0.12s;
}}
input[type=range]::-webkit-slider-thumb:hover{{transform:scale(1.15);}}
.tog-row{{display:flex;align-items:center;gap:10px;cursor:pointer;margin-top:12px;}}
.tog-track{{
  position:relative;width:36px;height:20px;border-radius:9999px;
  flex-shrink:0;transition:background 0.15s;background:{tog_off};
}}
.tog-track.on{{background:#2563eb;}}
.tog-thumb{{
  position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;
  background:#fff;box-shadow:0 1px 3px rgba(0,0,0,0.2);
  transition:transform 0.15s;
}}
.tog-track.on .tog-thumb{{transform:translateX(16px);}}
.tog-text{{font-size:13px;color:{lbl_color};user-select:none;transition:color 0.12s;}}
.tog-row:hover .tog-text{{color:{txt_color};}}
</style></head><body>
<span class='lbl'>Accent Color</span>
<div class='swatches' id='sw-wrap'>{swatches_html}</div>

<div class='section'>
  <div class='row-lbl'>
    <span>Font Scale</span>
    <strong id='sv'>{scale:.1f}x</strong>
  </div>
  <input type='range' id='sl' min='0.80' max='1.30' step='0.05' value='{scale:.2f}'>
</div>

<div class='section'>
  <div class='row-lbl'>
    <span>Line Height</span>
    <strong id='lhv'>{lh:.1f}x</strong>
  </div>
  <input type='range' id='lh' min='1.0' max='2.0' step='0.1' value='{lh:.1f}'>
</div>

<div class='section'>
  <div class='row-lbl'>
    <span>Spacing</span>
    <strong id='esv'>{spacing_scale:.1f}x</strong>
  </div>
  <input type='range' id='es' min='0' max='24' step='2' value='{es}'>
</div>

<label class='tog-row' id='icons-lbl'>
  <div class='tog-track {icons_on}' id='icons-trk'><div class='tog-thumb'></div></div>
  <span class='tog-text'>Show icons</span>
</label>

<script>
document.querySelectorAll('.sw').forEach(function(b){{
  b.addEventListener('click',function(){{
    try{{window.parent.postMessage({{type:'cvb-acc-select',idx:this.dataset.idx}},'*');}}catch(e){{}}
  }});
}});
var sl=document.getElementById('sl'),sv=document.getElementById('sv');
sl.addEventListener('input',function(){{sv.textContent=parseFloat(this.value).toFixed(1)+'x';}});
sl.addEventListener('change',function(){{
  var v=Math.round(parseFloat(this.value)*100);
  try{{window.parent.postMessage({{type:'cvb-scale-select',val:v}},'*');}}catch(e){{}}
}});
var lhEl=document.getElementById('lh'),lhvEl=document.getElementById('lhv');
lhEl.addEventListener('input',function(){{lhvEl.textContent=parseFloat(this.value).toFixed(1)+'x';}});
lhEl.addEventListener('change',function(){{
  var v=Math.round(parseFloat(this.value)*10);
  try{{window.parent.postMessage({{type:'cvb-lh-select',val:v}},'*');}}catch(e){{}}
}});
var esEl=document.getElementById('es'),esvEl=document.getElementById('esv');
esEl.addEventListener('input',function(){{esvEl.textContent=(parseFloat(this.value)/8).toFixed(1)+'x';}});
esEl.addEventListener('change',function(){{
  var v=Math.round(parseFloat(this.value));
  try{{window.parent.postMessage({{type:'cvb-es-select',val:v}},'*');}}catch(e){{}}
}});
function tog(trackId,msgType){{
  var t=document.getElementById(trackId);
  var on=t.classList.toggle('on');
  try{{window.parent.postMessage({{type:msgType,on:on}},'*');}}catch(e){{}}
}}
document.getElementById('icons-lbl').addEventListener('click',function(e){{e.preventDefault();tog('icons-trk','cvb-icons-toggle');}});
</script>
</body></html>"""
    # Swatches (2 rows of 4 × 24px + gap): ~66px
    # Accent label: ~20px
    # 3 sliders (label+slider+section margin): 3 × 46px = 138px
    # 1 toggle (36px + margin): ~40px
    # padding: ~10px
    # Total: ~314px → use 330 for safety
    components.html(html, height=340, scrolling=False)


def _render_zoom_toolbar_component(zoom: int, is_dark: bool = False) -> None:
    bar_bg = "#0f172a" if is_dark else "#ffffff"
    bar_border = "#334155" if is_dark else "#dbe3ef"
    icon_color = "#94a3b8" if is_dark else "#65758B"
    icon_hover_bg = "rgba(148,163,184,0.14)" if is_dark else "#f3f5f7"
    icon_hover_color = "#bfdbfe" if is_dark else "#0059B3"
    pill_bg = "rgba(37,99,235,.22)" if is_dark else "rgba(0,89,179,.10)"
    pill_border = "rgba(96,165,250,.45)" if is_dark else "rgba(0,89,179,.20)"
    pill_color = "#bfdbfe" if is_dark else "#0059B3"
    html = f"""<!DOCTYPE html>
<html><head><meta charset='UTF-8'>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:transparent;overflow:hidden;font-family:Poppins,Montserrat,system-ui,sans-serif}}
.bar{{
  height:44.8px;
  display:flex;
  align-items:center;
  justify-content:center;
  gap:8px;
  padding:8px 16px;
  background:{bar_bg};
  border-bottom:1px solid {bar_border};
}}
.icon-btn{{
  width:28px;height:28px;border:0;border-radius:8px;background:transparent;
  color:{icon_color};display:inline-flex;align-items:center;justify-content:center;
  padding:6px;cursor:pointer;transition:background .15s,color .15s;
}}
.icon-btn:hover{{background:{icon_hover_bg};color:{icon_hover_color}}}
.icon-btn svg{{width:16px;height:16px;stroke:currentColor;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}}
.zoom-pill{{
  width:56px;min-width:56px;height:19px;border-radius:999px;
  background:{pill_bg};border:1px solid {pill_border};
  color:{pill_color};font-size:10px;font-weight:500;line-height:1;
  display:inline-flex;align-items:center;justify-content:center;
}}
</style></head>
<body>
<div class='bar'>
  <button class='icon-btn' data-act='out' aria-label='Zoom out'>
    <svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><circle cx='11' cy='11' r='7'/><path d='M8 11h6'/><path d='m21 21-4.3-4.3'/></svg>
  </button>
  <span class='zoom-pill'>{zoom}%</span>
  <button class='icon-btn' data-act='in' aria-label='Zoom in'>
    <svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><circle cx='11' cy='11' r='7'/><path d='M11 8v6'/><path d='M8 11h6'/><path d='m21 21-4.3-4.3'/></svg>
  </button>
  <button class='icon-btn' data-act='reset' aria-label='Reset zoom'>
    <svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M15 3h6v6'/><path d='m21 3-7 7'/><path d='m3 21 7-7'/><path d='M9 21H3v-6'/></svg>
  </button>
</div>
<script>
document.querySelectorAll('.icon-btn').forEach(function(btn){{
  btn.addEventListener('click', function(){{
    try {{
      window.parent.postMessage({{type:'cvb-zoom-toolbar', action:this.dataset.act}}, '*');
    }} catch(e) {{}}
  }});
}});
</script>
</body></html>"""
    components.html(html, height=45, scrolling=False)


_RAIL_HEADING_ICONS = {
    "sections": "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M8 6h13'/><path d='M8 12h13'/><path d='M8 18h13'/><path d='M3 6h.01'/><path d='M3 12h.01'/><path d='M3 18h.01'/></svg>",
    "templates": "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><rect width='18' height='18' x='3' y='3' rx='2'/><path d='M3 9h18'/><path d='M9 21V9'/></svg>",
    "style": "<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><circle cx='13.5' cy='6.5' r='.5'/><circle cx='17.5' cy='10.5' r='.5'/><circle cx='8.5' cy='7.5' r='.5'/><circle cx='6.5' cy='12.5' r='.5'/><path d='M12 22a1 1 0 0 0 1-1v-1a2 2 0 0 1 2-2h1a4 4 0 0 0 0-8 7 7 0 1 0-4 12Z'/></svg>",
}


def _render_left_rail_heading(label: str, icon_key: str) -> None:
    icon_svg = _RAIL_HEADING_ICONS.get(icon_key, "")
    icon_html = f"<span class='cvb-rail-heading-icon'>{icon_svg}</span>" if icon_svg else ""
    st.markdown(
        f"<h4 class='cvb-rail-heading'>{icon_html}<span>{_html_escape(label)}</span></h4>",
        unsafe_allow_html=True,
    )


def _render_left_panel_native() -> None:
    ss = st.session_state

    section_order = _normalize_section_order(ss.get("cvb_section_order"))
    visibility = _normalize_section_visibility(ss.get("cvb_section_visibility"))
    ss["cvb_section_order"] = section_order
    ss["cvb_section_visibility"] = visibility

    is_dark = ss.get("theme", "light") == "dark"

    # All relay-driven hidden buttons grouped in one 0-height absolutely-positioned
    # container so they take NO space in the normal flow.
    # JS .click() fires through position:absolute + overflow:hidden; pointer-events:none
    # only blocks user mouse — programmatic .click() always works.
    with st.container(key="cvb-hidden-buttons"):
        # Personal Information is pinned first and always shown, so it has no position
        # or eye buttons; the section list gives its row neither control.
        movable_ids = [sid for sid in SECTION_IDS if sid != "personal"]
        for sid in movable_ids:
            for pos in range(len(SECTION_IDS)):
                if st.button("_", key=f"cvb_pos_{sid}_{pos}"):
                    order = list(ss.get("cvb_section_order", list(SECTION_IDS)))
                    if sid in order:
                        order.remove(sid)
                    order.insert(pos, sid)
                    ss["cvb_section_order"] = _normalize_section_order(order)
                    _rerun_resume_builder()
        for sid in movable_ids:
            if st.button("_", key=f"cvb_eye_{sid}"):
                current_vis = _normalize_section_visibility(ss.get("cvb_section_visibility"))
                current_vis[sid] = not current_vis.get(sid, True)
                ss["cvb_section_visibility"] = current_vis
                _rerun_resume_builder()
        for tpl_key, _, _ in TEMPLATE_CHOICES:
            if st.button("_", key=f"cvb_tpl_{tpl_key}"):
                ss["cvb_template"] = tpl_key
                ss["cvb_zoom"] = _default_zoom_for_template(tpl_key)
                _rerun_resume_builder()
        # Hidden accent color buttons
        for i, color in enumerate(ACCENT_COLORS):
            if st.button("_", key=f"cvb_acc_{i}"):
                ss["cvb_accent_color"] = color
                _rerun_resume_builder()
        # Hidden font scale buttons (scale × 100 as int: 80,85,...,130)
        for sv in CVB_SCALE_VALUES:
            if st.button("_", key=f"cvb_scale_{sv}"):
                ss["cvb_font_size"] = max(8, min(16, round(sv / 100.0 * 11)))
                _rerun_resume_builder()
        # Hidden line-height buttons (val = lh × 10: 10,11,...,20 → 1.0 to 2.0)
        for lhv in CVB_LINE_HEIGHT_VALUES:
            if st.button("_", key=f"cvb_lh_{lhv}"):
                ss["cvb_line_height"] = lhv / 10.0
                _rerun_resume_builder()
        # Hidden entry-spacing buttons (val = px: 0,2,4,...,24)
        for esv in CVB_ENTRY_SPACING_VALUES:
            if st.button("_", key=f"cvb_es_{esv}"):
                ss["cvb_entry_spacing"] = esv
                _rerun_resume_builder()
        # Hidden toggle buttons
        if st.button("_", key="cvb_icons_toggle"):
            ss["cvb_show_icons"] = not ss.get("cvb_show_icons", True)
            _rerun_resume_builder()

    _render_left_rail_heading("Sections", "")
    _render_sections_list_component(section_order, visibility, is_dark)
    st.markdown("<div class='cvb-rail-divider'></div>", unsafe_allow_html=True)
    _render_left_rail_heading("Templates", "templates")
    current_tpl = _normalize_template(ss.get("cvb_template", "classic"))
    ss["cvb_template"] = current_tpl
    _render_template_component(current_tpl, is_dark)

    st.markdown("<div class='cvb-rail-divider'></div>", unsafe_allow_html=True)
    _render_left_rail_heading("Style", "style")
    _render_style_component(
        current_accent=ss.get("cvb_accent_color", "#3b82f6"),
        font_size=_safe_int(ss.get("cvb_font_size", 11), 11),
        line_height=_safe_float(ss.get("cvb_line_height", 1.4), 1.4),
        entry_spacing=_safe_int(ss.get("cvb_entry_spacing", 8), 8),
        show_icons=_coerce_bool(ss.get("cvb_show_icons", True), True),
        is_dark=is_dark,
    )


def _render_middle_panel_native() -> None:
    def _handle_header_add(section_id: str) -> bool:
        if section_id == "experience":
            eid = str(uuid.uuid4())
            st.session_state["cvb_exp_ids"].append(eid)
            st.session_state[f"cvb_exp_role_{eid}"] = ""
            st.session_state[f"cvb_exp_company_{eid}"] = ""
            st.session_state[f"cvb_exp_loc_{eid}"] = ""
            st.session_state[f"cvb_exp_start_{eid}"] = ""
            st.session_state[f"cvb_exp_end_{eid}"] = ""
            st.session_state[f"cvb_exp_curr_{eid}"] = False
            st.session_state[f"cvb_exp_desc_{eid}"] = ""
            st.session_state[f"cvb_exp_bcount_{eid}"] = 1
            st.session_state[f"cvb_exp_b_{eid}_0"] = ""
            st.session_state[f"cvb_exp_visible_{eid}"] = True
            return True
        if section_id == "education":
            eid = str(uuid.uuid4())
            st.session_state["cvb_edu_ids"].append(eid)
            st.session_state[f"cvb_edu_inst_{eid}"] = ""
            st.session_state[f"cvb_edu_degree_{eid}"] = ""
            st.session_state[f"cvb_edu_field_{eid}"] = ""
            st.session_state[f"cvb_edu_loc_{eid}"] = ""
            st.session_state[f"cvb_edu_start_{eid}"] = ""
            st.session_state[f"cvb_edu_end_{eid}"] = ""
            st.session_state[f"cvb_edu_curr_{eid}"] = False
            st.session_state[f"cvb_edu_desc_{eid}"] = ""
            st.session_state[f"cvb_edu_gpa_{eid}"] = ""
            st.session_state[f"cvb_edu_visible_{eid}"] = True
            return True
        if section_id == "skills":
            sid = str(uuid.uuid4())
            st.session_state["cvb_skill_ids"].append(sid)
            st.session_state[f"cvb_skill_item_{sid}"] = ""
            st.session_state[f"cvb_skill_visible_{sid}"] = True
            st.session_state["cvb_skill_default_seed_done"] = True
            return True
        if section_id == "projects":
            pid = str(uuid.uuid4())
            st.session_state["cvb_proj_ids"].append(pid)
            st.session_state[f"cvb_proj_name_{pid}"] = ""
            st.session_state[f"cvb_proj_role_{pid}"] = ""
            st.session_state[f"cvb_proj_desc_{pid}"] = ""
            st.session_state[f"cvb_proj_tech_{pid}"] = ""
            st.session_state[f"cvb_proj_link_{pid}"] = ""
            st.session_state[f"cvb_proj_link_url_{pid}"] = ""
            st.session_state[f"cvb_proj_start_{pid}"] = ""
            st.session_state[f"cvb_proj_end_{pid}"] = ""
            st.session_state[f"cvb_proj_visible_{pid}"] = True
            return True
        if section_id == "languages":
            lid = str(uuid.uuid4())
            st.session_state["cvb_lang_ids"].append(lid)
            st.session_state[f"cvb_lang_name_{lid}"] = ""
            st.session_state[f"cvb_lang_prof_{lid}"] = "Intermediate"
            st.session_state[f"cvb_lang_visible_{lid}"] = True
            return True
        if section_id == "certifications":
            cid = str(uuid.uuid4())
            st.session_state["cvb_cert_ids"].append(cid)
            st.session_state[f"cvb_cert_name_{cid}"] = ""
            st.session_state[f"cvb_cert_issuer_{cid}"] = ""
            st.session_state[f"cvb_cert_date_{cid}"] = ""
            st.session_state[f"cvb_cert_link_{cid}"] = ""
            st.session_state[f"cvb_cert_link_url_{cid}"] = ""
            st.session_state[f"cvb_cert_visible_{cid}"] = True
            return True
        return False

    ss = st.session_state
    order = _normalize_section_order(ss.get("cvb_section_order"))
    visibility = _normalize_section_visibility(ss.get("cvb_section_visibility"))
    ss["cvb_section_visibility"] = visibility

    render_map = {
        "personal": _personal_section,
        "summary": _summary_section,
        "experience": _experience_section,
        "education": _education_section,
        "skills": _skills_section,
        "projects": _projects_section,
        "languages": _languages_section,
        "certifications": _certifications_section,
        "interests": _interests_section,
    }
    visible_order = [sid for sid in order if visibility.get(sid, True)]
    if not visible_order:
        st.info("All sections are hidden. Enable sections from the left sidebar.")
        return

    # Custom section: header row (icon + label on left, chevron button
    # on right) + conditionally-rendered content. Replaces st.expander entirely so we
    # have full control over the visual layout.
    for sid in visible_order:
        label = SECTION_ID_TO_LABEL.get(sid, sid.title())
        icon_md = SECTION_ICON_BY_ID.get(sid, "")
        state_key = f"cvb_section_open_{sid}"
        if state_key not in ss:
            ss[state_key] = True
        is_open = bool(ss[state_key])

        with st.container(key=f"cvb-section-{sid}"):
            # Header row: title on left, chevron button on right
            with st.container(key=f"cvb-section-header-{sid}"):
                add_label = SECTION_ADD_BUTTON_BY_ID.get(sid)
                if add_label:
                    hl, ha, hr = st.columns([14, 6, 1], gap="small")
                else:
                    hl, hr = st.columns([20, 1], gap="small")
                with hl:
                    title_md = f"{icon_md} **{label}**" if icon_md else f"**{label}**"
                    st.markdown(title_md)
                if add_label:
                    add_btn_label = f":material/add: {add_label}"
                    with ha:
                        if st.button(add_btn_label, key=f"cvb_section_add_{sid}", type="secondary"):
                            if _handle_header_add(sid):
                                _rerun_resume_builder()
                with hr:
                    with st.container(key=f"cvb-section-chevron-{sid}"):
                        chevron_glyph = (
                            ":material/keyboard_arrow_down:"
                            if is_open
                            else ":material/chevron_right:"
                        )
                        if st.button(
                            chevron_glyph,
                            key=f"cvb_section_toggle_{sid}",
                            type="tertiary",
                            help="Collapse" if is_open else "Expand",
                        ):
                            ss[state_key] = not is_open
                            _rerun_resume_builder()

            # Content — only rendered when open. Widget values in st.session_state persist
            # across collapse/expand because session_state is independent of widget render.
            if is_open:
                with st.container(key=f"cvb-section-content-{sid}"):
                    render_map[sid]()


def _render_right_panel_native(cv_data: dict, is_dark: bool) -> None:
    ss = st.session_state
    zoom = _safe_int(
        ss.get("cvb_zoom", _default_zoom_for_template(ss.get("cvb_template", "classic"))), 100
    )
    levels = CVB_ZOOM_LEVELS

    with st.container(key="cvb-zoom-hidden-buttons"):
        if st.button("_", key="cvb_zoom_out_relay"):
            idx = levels.index(zoom) if zoom in levels else levels.index(45)
            ss["cvb_zoom"] = levels[max(0, idx - 1)]
            _rerun_resume_builder()
        if st.button("_", key="cvb_zoom_in_relay"):
            idx = levels.index(zoom) if zoom in levels else levels.index(45)
            ss["cvb_zoom"] = levels[min(len(levels) - 1, idx + 1)]
            _rerun_resume_builder()
        if st.button("_", key="cvb_zoom_reset_relay"):
            ss["cvb_zoom"] = _default_zoom_for_template(ss.get("cvb_template", "classic"))
            _rerun_resume_builder()

    template = _normalize_template(ss.get("cvb_template", "classic"))
    accent = ss.get("cvb_accent_color") or None
    font = FONT_OPTIONS.get(ss.get("cvb_font", "System Sans"))
    font_size = _safe_int(ss.get("cvb_font_size", 11), 11)
    line_height = _safe_float(ss.get("cvb_line_height", 1.4), 1.4)
    entry_spacing = _safe_int(ss.get("cvb_entry_spacing", 8), 8)
    sec_vis = ss.get("cvb_section_visibility")
    sec_order = ss.get("cvb_section_order")

    preview_source = _build_preview_source(cv_data)

    preview_html = generate_cv_html(
        preview_source,
        template,
        accent_color=accent,
        font_family=font,
        font_size=font_size,
        line_height=line_height,
        entry_spacing=entry_spacing,
        show_icons=_coerce_bool(ss.get("cvb_show_icons", True), True),
        preview_dark=is_dark,
        section_visibility=sec_vis,
        section_order=sec_order,
    )
    preview_body = (
        preview_html.split("<body>", 1)[-1].split("</body>", 1)[0]
        if "<body>" in preview_html
        else preview_html
    )
    preview_styles = ""
    style_start = preview_html.find("<style>")
    if style_start != -1:
        style_end = preview_html.find("</style>", style_start + 7)
        if style_end != -1:
            preview_styles = preview_html[style_start + 7 : style_end]
    scale = zoom / 100.0
    bg = "#0b1220" if is_dark else "#f4f7fb"
    paper_bg = "#0f172a" if is_dark else "#ffffff"
    preview_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset='UTF-8' />
<style>
* {{ box-sizing: border-box; }}
html, body {{ margin:0; background:{bg}; }}
body {{ padding:0; }}
.preview-wrap {{ display:flex; justify-content:center; padding:8px; }}
.resume-shell {{
  width: {A4_WIDTH_PX}px;
  min-height: {A4_HEIGHT_PX}px;
  background: {paper_bg};
  box-shadow: none;
  zoom: {scale};
}}
.resume-shell > .paper {{
  width: {A4_WIDTH_PX}px;
  min-height: {A4_HEIGHT_PX}px;
  background: {paper_bg};
}}
{preview_styles}
</style>
</head>
<body>
  <div class='preview-wrap'><div class='resume-shell'>{preview_body}</div></div>
</body>
</html>"""

    frame_height = max(900, int(A4_HEIGHT_PX * scale) + 80)
    components.html(preview_doc, height=frame_height, scrolling=False)


def render_cv_builder_page() -> None:
    _init_builder()
    _load_cv_for_builder_if_requested()

    is_dark = st.session_state.get("theme", "light") == "dark"
    _inject_builder_css_native(is_dark)
    _inject_middle_section_exact_css(is_dark)

    ss = st.session_state
    cv_data_snapshot = collect_cv_data()
    template = _normalize_template(ss.get("cvb_template", "classic"))
    accent = ss.get("cvb_accent_color") or None
    font = FONT_OPTIONS.get(ss.get("cvb_font", "System Sans"))
    font_size = _safe_int(ss.get("cvb_font_size", 11), 11)
    lh = _safe_float(ss.get("cvb_line_height", 1.4), 1.4)
    spacing = _safe_int(ss.get("cvb_entry_spacing", 8), 8)
    show_icons = _coerce_bool(ss.get("cvb_show_icons", True), True)
    sec_vis = _normalize_section_visibility(ss.get("cvb_section_visibility"))
    sec_order = _normalize_section_order(ss.get("cvb_section_order"))
    ss["cvb_section_visibility"] = sec_vis
    ss["cvb_section_order"] = sec_order
    pdf_hash, pdf_args = _pdf_request_payload(
        cv_data_snapshot,
        template,
        accent,
        font,
        font_size,
        lh,
        spacing,
        show_icons,
        is_dark,
        sec_vis,
        sec_order,
    )

    if ss.get("cvb_pdf_hash", "") != pdf_hash:
        ss["cvb_pdf_bytes"] = None
        ss["cvb_pdf_error"] = ""
        ss["cvb_pdf_hash"] = pdf_hash

    pdf_bytes = ss.get("cvb_pdf_bytes")
    pdf_error = str(ss.get("cvb_pdf_error", "") or "")

    with st.container(key="cvb-page-native"):
        with st.container(key="cvb-toolbar-native"):
            col_meta, col_actions = st.columns([1.0, 1.0], vertical_alignment="center")
            with col_meta:
                with st.container(key="cvb-toolbar-meta-native"):
                    last_saved = ss.get("cvb_last_saved")
                    saved_txt = f"Saved {last_saved}" if last_saved else "Saved --:--:--"
                    st.markdown(
                        f"<span class='cvb-saved-ts-native'>{saved_txt}</span>",
                        unsafe_allow_html=True,
                    )
                    current_title = (ss.get("cvb_cv_title", "My Resume") or "My Resume").strip()
                    if ss.get("cvb_toolbar_title_native", "") != current_title:
                        ss["cvb_toolbar_title_native"] = current_title
                    st.text_input(
                        "Resume title",
                        key="cvb_toolbar_title_native",
                        label_visibility="collapsed",
                        placeholder="My Resume",
                    )
                    title_from_toolbar = st.session_state.get(
                        "cvb_toolbar_title_native", ""
                    ).strip()
                    if title_from_toolbar and title_from_toolbar != ss.get("cvb_cv_title", ""):
                        ss["cvb_cv_title"] = title_from_toolbar
            with col_actions:
                with st.container(key="cvb-toolbar-actions-native"):
                    a1, a2, a3, a4, a5 = st.columns([0.95, 0.95, 0.85, 1.45, 0.85], gap="small")
                    with a1:
                        if st.button("Import", key="cvb_toolbar_import"):
                            ss["cvb_show_import"] = not ss.get("cvb_show_import", False)
                    with a2:
                        _render_backup_button_fragment(_get_backup_json())
                    with a3:
                        _render_save_button_fragment(template)
                    with a4:
                        pdf_filename = _build_resume_pdf_filename(ss)
                        if pdf_bytes:
                            st.download_button(
                                "Download PDF",
                                data=pdf_bytes,
                                file_name=pdf_filename,
                                mime="application/pdf",
                                key="cvb_toolbar_download",
                                type="primary",
                                on_click="ignore",
                            )
                        else:
                            if st.button(
                                "Download PDF", key="cvb_toolbar_download_prepare", type="primary"
                            ):
                                try:
                                    charge_pdf_export()
                                    with st.spinner("Preparing PDF..."):
                                        bytes_out, err_out = _cached_generate_cv_pdf(*pdf_args)
                                except RateLimitExceeded as exc:
                                    bytes_out, err_out = None, str(exc)
                                ss["cvb_pdf_hash"] = pdf_hash
                                ss["cvb_pdf_bytes"] = bytes_out
                                ss["cvb_pdf_error"] = err_out
                                _rerun_resume_builder()
                    with a5:
                        st.markdown(
                            "<div role='button' tabindex='0' class='cvb-reset-open-native'>Reset</div>",
                            unsafe_allow_html=True,
                        )

        with st.container(key="cvb-reset-float-native"):
            st.markdown(
                "<div class='cvb-reset-float-title'>Reset CV Data?</div>"
                "<div class='cvb-reset-float-msg'>This will clear all your CV data. This cannot be undone.</div>",
                unsafe_allow_html=True,
            )
            with st.container(key="cvb-reset-float-actions"):
                _, rc1, rc2, _ = st.columns([0.16, 1, 1, 0.16], gap="small")
                with rc1:
                    if st.button("Yes, Reset", key="btn_confirm_reset_native", type="primary"):
                        _reset_all()
                with rc2:
                    st.markdown(
                        "<div role='button' tabindex='0' class='cvb-reset-cancel-native'>Cancel</div>",
                        unsafe_allow_html=True,
                    )

        if ss.get("cvb_show_import"):
            uploaded = st.file_uploader(
                "Upload JSON backup", type=["json"], key="cvb_import_file_native"
            )
            if uploaded:
                _import_from_json(uploaded)
        if pdf_error:
            st.warning(pdf_error)

        with st.container(key="cvb-main-native"):
            col_sidebar, col_editor, col_preview = st.columns(
                [1.2, 3.2, 2.5],
                gap="small",
            )
            with col_sidebar:
                with st.container(key="cvb-left-scroll-native"):
                    _render_left_panel_native()
            with col_editor:
                with st.container(key="cvb-middle-scroll-native"):
                    _render_middle_panel_native()
            with col_preview:
                # Re-collect after editor render so button-driven mutations
                # (date picker month/year, bullet add/remove, etc.) appear
                # in preview within the same rerun.
                cv_data_live = collect_cv_data()
                with st.container(key="cvb-right-scroll-native"):
                    with st.container(key="cvb-preview-tools-native"):
                        _render_zoom_toolbar_component(
                            _safe_int(
                                ss.get(
                                    "cvb_zoom",
                                    _default_zoom_for_template(ss.get("cvb_template", "classic")),
                                ),
                                100,
                            ),
                            is_dark=is_dark,
                        )
                    _render_right_panel_native(cv_data_live, is_dark)

    _inject_realtime_js()
    _inject_reset_popup_native_js()
    _inject_sections_relay_js()
    _inject_builder_final_alignment_overrides()
    return


def _render_template_component(current_tpl: str, is_dark: bool) -> None:
    """Render template-selection cards as a custom HTML component.

    Keep the left bar compact (same style as before), while preview shows the template demo.
    """
    bg = "#1e293b" if is_dark else "#ffffff"
    bg_hover = "#334155" if is_dark else "#f8fbff"
    bg_active = "#1e3a5f" if is_dark else "rgba(59,130,246,0.12)"
    border = "#334155" if is_dark else "#d3dce8"
    border_act = "rgba(96,165,250,0.6)" if is_dark else "rgba(59,130,246,0.55)"
    text_main = "#f1f5f9" if is_dark else "#0f172a"
    text_act = "#bfdbfe" if is_dark else "#2563eb"
    text_sub = "#94a3b8" if is_dark else "#64748b"
    text_sub_act = "#93c5fd" if is_dark else "#2563eb"

    cards_html = ""
    for tpl_key, tpl_label, tpl_desc in TEMPLATE_CHOICES:
        active = current_tpl == tpl_key
        act_cls = " tpl-active" if active else ""
        cards_html += (
            f"<div class='tpl-card{act_cls}' data-tpl='{tpl_key}'>"
            f"<div class='tpl-name'>{tpl_label}</div>"
            f"<div class='tpl-desc'>{tpl_desc}</div>"
            f"</div>"
        )

    html = f"""
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{background:transparent;padding:2px 0 0;margin:0;font-family:system-ui,sans-serif;}}
.tpl-card{{
  display:block;width:100%;text-align:left;cursor:pointer;
  background:{bg};border:1px solid {border};border-radius:8px;
  padding:12px 14px;margin-bottom:8px;transition:all 0.15s;
  position:relative;
}}
.tpl-card:last-child{{margin-bottom:0;}}
.tpl-card:hover{{background:{bg_hover};border-color:rgba(37,99,235,0.25);}}
.tpl-card.tpl-active{{
  background:{bg_active};
  border-color:{border_act};
  box-shadow:inset 0 0 0 1px {border_act};
}}
.tpl-name{{
  font-size:13px;font-weight:600;color:{text_main};
  line-height:1.2;margin-bottom:4px;letter-spacing:-0.01em;
}}
.tpl-active .tpl-name{{color:{text_act};}}
.tpl-desc{{font-size:11px;color:{text_sub};line-height:1.35;}}
.tpl-active .tpl-desc{{color:{text_sub_act};}}
</style>
<div id='tpl-wrap'>{cards_html}</div>
<script>
document.querySelectorAll('.tpl-card').forEach(function(card){{
  card.addEventListener('click',function(){{
    try{{window.parent.postMessage({{type:'cvb-tpl-select',tpl:this.dataset.tpl}},'*');}}catch(e){{}}
  }});
}});
</script>
"""
    card_count = max(1, len(TEMPLATE_CHOICES))
    comp_h = 10 + (card_count * 58) + ((card_count - 1) * 8)
    components.html(html, height=comp_h, scrolling=False)

# Resume Builder: Current Behavior Reference

Last verified against the repository on **2026-05-19**.

This document tracks the current behavior of the Resume Builder page implemented in `src/ui/cv_builder_page.py` and the modules split out of it in the same package (see *Related modules* below).

## Scope
- Route: `?page=resume-builder`
- Main module: `src/ui/cv_builder_page.py`
- Entry point: `render_cv_builder_page()`

### Related modules
The original monolith was split into focused modules (all in `src/ui/`):

| Module | Responsibility |
|---|---|
| `cv_builder_page.py` | Page composition: the three panels, toolbar, saving, JSON backup, PDF download |
| `cv_builder_state.py` | Session state: `_init_builder()`, `protect_builder_widget_state()`, `load_cv_into_builder()`, `collect_cv_data()` |
| `cv_builder_forms.py` | The editor's per-section forms (`_experience_section()` and the rest) and the month/year date picker |
| `cv_builder_html.py` | `generate_cv_html()`, the CV as HTML for the live preview and the PDF |
| `cv_builder_assets.py` | The CSS and JavaScript the page injects, including the live-preview bridge `_inject_realtime_js()` |
| `cv_builder_constants.py` | `TEMPLATE_CONFIGS` (`classic`, `creative`, `modern`), `TEMPLATE_CHOICES`, zoom levels, section order |
| `cv_builder_pdf.py` | PDF export pipeline |
| `cv_builder_preview_data.py` | Preview-data assembly |
| `cv_builder_value_utils.py` | Value normalization helpers |

## Runtime Sequence
1. Initialize state via `_init_builder()`.
2. Load requested CV via `_load_cv_for_builder_if_requested()`.
3. Inject page CSS and middle-panel CSS.
4. Collect data with `collect_cv_data()`.
5. Build a PDF request payload hash for the current state (no eager PDF render).
6. Render toolbar and 3-column workspace.
7. Re-collect live data after middle panel render (`cv_data_live`) so same-rerun section actions appear immediately in preview.
8. Inject JS bridges:
- `_inject_realtime_js()`
- `_inject_sections_relay_js()`
9. Apply final alignment overrides with `_inject_builder_final_alignment_overrides()`.

## State Persistence Guard
To prevent content loss during reruns caused by sidebar actions (reorder, visibility, template/style changes) and visits to other pages, which make Streamlit drop the keys of widgets a run does not render, the builder applies `protect_builder_widget_state()`:
- Mirrors key `cvb_*` values into `cvb_state_mirror_v1`.
- Restores missing keys when widgets are temporarily unmounted.
- Runs at the start of `_init_builder()`, before the defaults, so a field dropped while another page was showing comes back with its value instead of an empty default, and again at the end.
- Runs at the end of `load_cv_into_builder()`, so a CV opened from My CVs is mirrored at once and survives leaving the builder straight after opening it.
- Runs at the start of every run in [app.py](../app.py) once a session has used the builder (`BUILDER_MIRROR_KEY` is set), so an edit sent with the nav click that leaves the builder is mirrored before Streamlit drops the field. `tests/test_builder_leave_edit.py` covers this.
- Covers both fixed keys and dynamic row keys (`exp/edu/skill/project/lang/cert`).
- Preserves user-entered middle-panel data while allowing normal delete behavior.
- Does not cover an edit made in the same click as leaving the page: see [KNOWN_ISSUES.md §7](KNOWN_ISSUES.md#7-a-builder-edit-made-in-the-same-click-as-leaving-the-page-is-lost).

[tests/test_builder_state_navigation.py](../tests/test_builder_state_navigation.py) runs the real page under Streamlit's AppTest, switches to another page and back, and checks typed fields, an opened CV and a second opened CV. It also checks that Reset clears an opened CV and the mirror with it, so the restore cannot bring the cleared CV back.

## Page Layout
Three columns:
1. Left rail: sections, templates, style.
2. Middle panel: editable section cards.
3. Right panel: zoom controls and preview.

## Canonical Sections
- `personal`
- `summary`
- `experience`
- `education`
- `skills`
- `projects`
- `languages`
- `certifications`
- `interests`

Default order (`CVR_SECTION_ORDER`):
1. `personal`
2. `summary`
3. `experience`
4. `education`
5. `skills`
6. `projects`
7. `languages`
8. `certifications`
9. `interests`

## Visibility, Order and Collapse
Three independent controls:
1. Sidebar eye (`cvb_section_visibility`): hide/show the section in the preview and the PDF,
   and its editor card.
2. Sidebar drag handle (`cvb_section_order`): sets the order of the editor cards and of the
   sections in the preview and the PDF. In Modern and Creative the order applies within each
   column: the sidebar holds Skills, Languages and Interests, plus Certifications in Modern,
   and the main column holds the rest, Summary included.

Personal Information has neither control: its name and contact details are the resume's
header, so its row is pinned first in the section list with no drag handle or eye, and nothing
can be dropped above it. `_normalize_section_order()` and `_normalize_section_visibility()`
keep it first and shown even for a CV saved when the row could still be dragged and hidden.
3. Section chevron (`cvb_section_open_<section_id>`): collapse/expand editor body only.

## Seeded Rows
Initial rows are seeded:
- Experience: 1 row + 1 bullet
- Education: 1 row
- Skills: 3 rows
- Projects: 1 row
- Languages: 1 row
- Certifications: 1 row
- Interests: empty until added

## Row-Level Visibility
Row eye toggles keep data but exclude hidden rows from preview/save/PDF:
- Experience: `cvb_exp_visible_<id>`
- Education: `cvb_edu_visible_<id>`
- Skills: `cvb_skill_visible_<id>`
- Projects: `cvb_proj_visible_<id>`
- Languages: `cvb_lang_visible_<id>`
- Certifications: `cvb_cert_visible_<id>`

## Personal Information
Visible fields:
- Full Name
- Professional Title
- Email
- Phone
- Location
- LinkedIn (display text)
- Website (display text)
- GitHub (display text)

Hidden URL storage fields:
- `cvb_linkedin_url`
- `cvb_website_url`
- `cvb_github_url`

Form layout:
- Row 1: Email + Phone
- Row 2: Location + LinkedIn
- Row 3: Website + GitHub

### Link Editing Flow (LinkedIn, Website, GitHub)
- Each display-text input has an inline link icon button inside the textbox.
- Clicking the icon opens a custom link URL popover.
- User enters the real URL in the popover.
- Clicking the checkmark saves URL, closes popover, updates preview link target, and commits URL back to Streamlit state.
- Stale `cvb_lurl_*` URL query params are cleared during builder bootstrap, CV load, import, and reset, so links from a previous CV/session do not leak into the current one.

Important behavior:
- Display text field is plain text only.
- No automatic slug-to-URL conversion for display text.
- Hyperlink exists only when explicit URL is saved via the link popover.

## Professional Summary
- Text area without a hard max-character cap.
- Live character counter (`N`).

## Work Experience
Per row:
- Header actions: Duplicate, Eye, Delete
- Fields: Job Title, Company, Start Date, End Date (with Present), Location
- Description
- Bullet list with add/remove and stable reindexing

## Education
Per row:
- Eye, Delete
- Degree
- Institution, Location
- Start Date, End Date (with Present)
- Description/details field

## Skills
Per row:
- Skill text
- Eye
- Delete

## Projects
Per row:
- Eye, Delete
- Project Name, Role
- Date
- Description
- Technologies (comma-separated)
- Project Link

## Languages
Per row:
- Language
- Proficiency (`Basic`, `Intermediate`, `Advanced`, `Fluent`, `Native`)
- Eye
- Delete

Only rows with non-empty language name are included in output.

## Certifications
Per row:
- Eye, Delete
- Title
- Issuer
- Date
- Credential URL

## Interests
- Add on demand
- Read-only rendered rows with delete action

## Date Picker
Date fields use month/year style picker:
- Empty display: `MM/YYYY`
- End fields can be marked Present where configured
- Clear resets value

## Realtime Preview Behavior
Preview sync is powered by JS message bridge and rerun-backed data refresh.

What updates immediately:
- Personal fields and contact lines.
- Non-personal input changes via widget-key updates.
- Add/remove/toggle actions reflected on rerun using `cv_data_live`.
- A debounced full-field sync (`broadcastAllMiddleFields`) is scheduled after middle-panel input/button events to keep first-paint placement and ordering stable.

User-mode transition:
- On first resolvable edit interaction in middle panel, preview switches from demo composition to user-only composition immediately.
- Only that keystroke enters user mode. The bootstrap replay when the builder mounts and the full-field sync after button clicks still update the name, title and contact details, but the preview ignores their other fields until a keystroke, so opening a saved CV or clicking a section chevron leaves the formatted sections in place.

Section placement stability:
- Live section insertion in preview uses deterministic rank ordering derived from normalized `section_order`.
- This prevents transient wrong ordering/placement on first update for non-personal sections (Experience/Education/Skills/Projects/Languages/Certifications/Interests).

Theme-switch resilience:
- Toggling light/dark reruns the page and rebuilds the preview from the builder's state, so toggling during edits does not leave the preview blank.

## Preview Source Rules
Function: `_build_preview_source(cv_data)`.

- If builder is effectively empty, demo preview is shown.
- Once user data is meaningful, preview switches to user-only mode (`_user_only_preview=True`).

Effective-empty check includes personal, list sections, skills, and interests.

## Contact Rendering in Preview
Classic template contact is rendered in 2 centered rows:
1. Email, Phone, Location, LinkedIn
2. Website, GitHub

Link rendering rule:
- LinkedIn/Website/GitHub are clickable only when explicit URL fields are present.
- If only display text exists and no explicit URL, text is shown without hyperlink.

## Toolbar

Two-zone horizontal area at the top of the workspace (route container `cvb-toolbar-native`).
Visual style follows CVReviewer's pattern: metadata clustered on the left, action buttons
clustered on the right, with deliberate breathing room in the middle. The container is
**transparent with no borders** — chip and actions appear to float on the page background
rather than sit inside a distinct toolbar bar. This matches CVReviewer's placement, where
the toolbar reads as two floating zones, not a unified strip.

### Layout

Top-level columns: `[col_meta, col_actions]` (ratio `[1.0, 1.0]`, vertical-center aligned).

```
[Saved chip] [My Resume input]                   [Import][Backup][Save][Download PDF][Reset]
       └────── col_meta ──────┘                  └─────────────── col_actions ──────────────┘
```

- `col_meta` contains a single inner container (`cvb-toolbar-meta-native`) whose direct
  children are rendered **inline on one row** via CSS (`display: flex; flex-direction: row`),
  overriding Streamlit's default vertical stacking.
- `col_actions` is right-aligned (`justify-content: flex-end`) and pulled inward from
  the toolbar's right edge by `padding-right: 120px` so the middle gap doesn't read as
  empty wasted space on wide displays.

### Meta group (left)

| Element | Source | Notes |
|---|---|---|
| Saved chip | `<span class='cvb-saved-ts-native'>` | Pill with live-state dot; reads `Saved <last_saved>` or `Saved --:--:--`. |
| Title input | `st.text_input(key='cvb_toolbar_title_native')` | Pinned to `280px` wide. Two-way bound to `ss['cvb_cv_title']`. |

### Action cluster (right)

| Button | Key | Style |
|---|---|---|
| Import | `cvb_toolbar_import` | Flat text+icon, transparent bg, blue-tinted hover pill. Toggles `cvb_show_import`. |
| Backup | `cvb_toolbar_backup` | Flat text+icon, blue-tinted hover. Downloads current builder state as JSON. |
| Save | `cvb_toolbar_save` | Flat text+icon, **green**-tinted hover (success affordance). Persists to DB. |
| Download PDF | `cvb_toolbar_download` / `cvb_toolbar_download_prepare` | **Primary CTA** — solid `#2563eb` background, white text + Lucide `download` icon. Two variants share identical styling (see note below). |
| Reset | `cvb-reset-open-native` (HTML `<div>`, not `st.button`) | Flat text+icon, **red**-tinted hover. Opens floating confirm popover. |

### Visual contract

- Flat buttons share: `40px` height, `14px` horizontal padding, `8px` icon-text gap,
  `18px` Lucide-style mask-image icons, slate-500 (`#6b7280`) text/icon color, transparent
  background by default, soft pill background on hover.
- Download PDF is the only colored button (CTA), styled distinctly to draw the eye.
- All button styling lives in the nuclear-final-override CSS block at the end of
  `_inject_builder_css_native(...)`. Selectors are prefixed with
  `[data-testid="stAppViewContainer"]` so they beat the global button rules from
  `base_theme.css.tpl` on specificity, not just declaration order.

### ⚠️ Gotcha: `column` vs `stColumn` testid

Streamlit renamed `data-testid="column"` → `data-testid="stColumn"` in a recent
release. The codebase still uses the legacy `column` testid in many older selectors,
but the **current rendered DOM uses `stColumn`**. Any new selector that targets
column children **must list both** with comma-separation, e.g.:

```css
[data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child,
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child {
  ...
}
```

A single-selector rule using only `column` will silently fail to apply on current
Streamlit — looking like a CSS-specificity issue when really it's a selector miss.
This was the blocker behind multiple toolbar-layout regressions; see the toolbar's
column-padding rules in `_inject_builder_css_native(...)` for the dual-selector
pattern. `base_theme.css.tpl` already follows this convention (e.g. hero-visual
column rules) — match that pattern in any new toolbar/column CSS.

### Functional behavior

- **Import** — toggles a JSON file uploader below the toolbar (`cvb_show_import`).
  Selected file is parsed by `_import_from_json(...)`, which keeps only the keys
  `_builder_backup_data(...)` allows and rehydrates builder state from them. Backups
  made before Backup was filtered carry every widget key; they import too. An imported
  backup is an unsaved copy: it is not linked to any saved CV, so the first Save adds it
  to My CVs as a new CV and never overwrites the CV it was made from.
- **Backup** — writes the builder's data to JSON and offers it via the backup fragment
  (`_render_backup_button_fragment`). `_builder_backup_data(...)` picks the keys: the
  CV's content and settings (the keys the state mirror protects), the one-time setup
  flags (`CVB_INIT_FLAG_KEYS`, so an import does not re-run that setup and reset the
  section order). It leaves out the session's button, uploader and date-picker keys,
  which Streamlit refuses to restore, the mirror, and the link to the saved CV
  (`cvb_loaded_cv_id`) with its save time.
  [tests/test_builder_backup.py](../tests/test_builder_backup.py) round-trips a backup
  through the real page, including one made before the filter.
- **Save** — persists current CV to the `cvs` table (creates new on first save,
  updates same row thereafter). Renders inline success/error notice (`cvb_toolbar_save_notice`).
- **Download PDF** — lazy-generated. When cached `pdf_bytes` exist for the current
  state hash, renders an `st.download_button` (key `cvb_toolbar_download`) that
  serves the bytes immediately. Otherwise renders an `st.button` (key
  `cvb_toolbar_download_prepare`) that runs `_cached_generate_cv_pdf(...)` on
  click, stores the result under `cvb_pdf_bytes` / `cvb_pdf_hash`, then reruns.
  **Both keys must be styled together** — the CSS selector list explicitly
  covers both so the button looks identical regardless of cache state. Forgetting
  to add the `_prepare` variant to any styling rule will cause the button to fall
  through to `base_theme.css.tpl`'s global button rules (resulting in a faded/white
  appearance instead of the blue CTA).
- **Reset** — opens the floating popover (`cvb-reset-float-native`, toggled by
  `body.cvb-reset-open`). "Yes, Reset" calls `_reset_all()`; "Cancel" closes it.

## Data Contract (`collect_cv_data()`)
Returns:
- `personal`
- `experience`
- `education`
- `skills`
- `projects`
- `certifications`
- `languages`
- `interests`
- `customization`

`customization` currently includes:
- `accent_color`
- `font`
- `font_size`
- `line_height`
- `entry_spacing`
- `show_icons`
- `section_order`
- `section_visibility`

Filtering:
- Hidden rows excluded
- Empty skill items excluded
- Empty language-name rows excluded
- Empty bullet items excluded

## PDF Export
Pipeline:
1. Build preview-source payload.
2. Generate template HTML (`generate_cv_html(...)`).
3. Wrap print CSS (`_build_pdf_ready_html(...)`).
4. Render with Playwright (`_render_html_to_pdf_bytes(...)`).

Execution behavior:
- PDF rendering is on-demand from the toolbar `Download PDF` action.
- Generated bytes are cached in session state by a payload hash.
- If resume content/style changes, cached PDF bytes are invalidated and regenerated on the next download request.

Sizing behavior:
- Preview uses default HTML sizing (`typography_scale=1.0`) for stable in-app composition.
- PDF export uses mapped sizing via `CVB_PDF_TYPOGRAPHY_SCALE` (passed into `generate_cv_html(...)`) to improve readability.
- This keeps preview visually stable while producing larger FlowCV-like text density in downloaded PDF.

Inner whitespace behavior:
- Classic template now uses wider side padding (`.classic { padding: 18px 38px; }`) so preview and PDF both show larger left/right blank space similar to FlowCV.

Link behavior in exported PDF:
- Exported link target uses explicit URL fields (`*_url`).
- Display text remains independent and can be different from underlying URL.

## Theming Notes
- Dark mode caret color is explicitly styled for visibility.
- Eye button hover/focus styling is aligned across light and dark contexts.
- Middle controls and preview container are styled for dark compatibility.
- Modern sidebar links are explicitly styled for contrast (`.modern-left .ci-val/.ci-link`) so LinkedIn/GitHub/Website text remains visible in both preview and PDF.

## QA Checklist
1. Personal layout is `Email/Phone`, `Location/LinkedIn`, `Website/GitHub`.
2. LinkedIn/Website/GitHub display fields behave as plain text fields.
3. Inline link icon opens popover and saves explicit URL with checkmark; Escape and a click outside close it. All of this also after a theme toggle and after leaving the builder and coming back.
4. Preview links open the explicit saved URLs.
5. Downloaded PDF links open the same explicit saved URLs.
6. Row eye toggles hide/show output without deleting row data.
7. Middle-panel edits update preview immediately.
8. Theme switch during editing preserves preview content.
9. Empty builder shows demo preview; first user edit switches to user-only preview.
10. Save, Load, Backup, Import and Reset work, including Import of a backup made before Backup was filtered, and Reset after leaving the builder and coming back.
11. Reordering sections does not clear previously entered personal/summary/content data.
12. Preview and PDF sizing behavior matches intended split: stable preview + larger PDF typography.
13. Modern template sidebar shows visible LinkedIn/GitHub/Website text (not icons-only).
14. First realtime non-personal updates are placed in correct section order immediately (no delayed reflow).
15. Long Professional Summary paste appears consistently in field, preview, and PDF.
16. Opening a saved CV, returning to the builder and clicking a section chevron keep the preview's formatted sections; only typing switches them to plain lines.
17. Leaving the builder for another page and coming back keeps every field edited before the click that left, for a CV opened from My CVs and for unsaved typing, and Save afterwards writes them all, including an edit made in that same click (KNOWN_ISSUES.md §7).
18. In all three templates, the preview shows the CV's own location after opening a CV and while typing in an experience or education Location; typing in the CV's Location still updates it live.
19. Personal Information stays first in the section list with no drag handle or eye; a section dragged to the very top lands just below it.

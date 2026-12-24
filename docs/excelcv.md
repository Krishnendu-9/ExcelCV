# ExcelCV Project Guide

A snapshot of the repository after commit `257d1e2` and the hardening work that follows it,
checked against the code on **2026-12-23**. It is not updated automatically. Statements marked
*not re-checked* were carried over without verification.

[tests/test_project_guide.py](../tests/test_project_guide.py) re-checks part of this file on
every test run: every path it names exists, the layout in section 7 lists every directory and
the files it says it lists in full, the route map and protected pages match the code, the
final-score weights match `calculate_final_score_breakdown()`, the database models match
`src/database.py`, the required settings match `docs/SETUP.md`, and every function and
constant it names exists. The feature descriptions in section 4 and the gaps in section 8 are
prose and nothing checks them.

---

## 1) What This Project Is

ExcelCV is a Streamlit application for:

1. Resume analysis against a job description. Every score is computed in code; Google Gemini
   adds three AI subscores (skills, experience, ATS readiness) to the downloadable reports,
   labelled as the model's assessment, and sets no score on the report page.
2. Multi-resume comparison (2 to 5 files) with a dedicated ranked-results page and per-user history.
3. Cover-letter generation tailored to a resume and a target role.
4. An account system (email/password, plus optional Google OAuth).
5. A resume builder with live preview, PDF export and saved CVs.
6. Saved analysis and comparison history, and a benchmark/evaluation toolkit.

---

## 2) Runtime Entry and Architecture

- App entry point: `app.py`
- Main package: `src/`
- UI rendering modules: `src/ui/`
- Cover-letter feature package: `src/cover_letter/`
- Core services and business logic: `src/services/`
- Database layer: `src/database.py` (SQLAlchemy; SQLite locally, Postgres when deployed),
  with Alembic migrations in `migrations/`
- Local database file: `data/excelcv.db`
- The only Gemini caller: `src/llm.py`
- Deployment: `Dockerfile`, `docker-compose.yml` and `deploy/haproxy.cfg`

`app.py` is a routing and session orchestration layer. Most UI and feature logic lives in
`src/ui/`, `src/services/` and `src/cover_letter/`.

```
browser ──► HAProxy (sticky cookie, per-IP limits, security headers)
               ├──► app1 ┐
               ├──► app2 ├── Streamlit: UI → services → llm.py ──► Gemini
               └──► app3 ┘                     │
                                               ▼
                         Postgres: users, CVs, analyses, sessions, rate-limit counters
```

No state that matters lives in one process: sessions, rate-limit counters and one-time OAuth
state are database rows, so any replica can serve a request. The exception is Streamlit's
own per-tab state, which is why the load balancer is sticky
([KNOWN_ISSUES.md §11](KNOWN_ISSUES.md#11-a-replica-restart-drops-the-browser-sessions-it-held)).

---

## 3) Route Map

Every page key is registered in `APP_PAGES` in `src/ui/app_utils.py`. `app.py` dispatches the
main flows and the guide articles itself and hands every other key to `render_static_page()`
in `src/ui/static_pages.py`.

### Main user flows
- `home` / `upload` / `upload-cv` → Analyze CV landing and upload page.
- `report` → single-resume analysis result page.
- `compare-cv` → redirects to `home` and scrolls to the comparison form on that page.
- `compare-report` → dedicated ranked-comparison results page.
- `cover-letter` → cover-letter generator. Routed through `src/ui/static_pages.py`, which
  calls `render_cover_letter_page()` in `src/cover_letter/page.py`.
- `resume-builder` → resume builder.
- `my-cvs` → saved resumes.
- `my-analyses` → saved analysis history.
- `my-comparisons` → saved comparison history.
- `settings` → account settings.
- `auth` → sign in / register / forgot password / reset.

### Informational pages (`src/ui/static_pages.py`)
- `explainable-scoring` (footer: "How Scoring Works")
- `how-it-works`
- `contact`
- `resume-tips`, `cover-letter-guide`, `privacy-policy`, `terms-of-service`: the same module
  passes these to `render_resume_tips_pillar()`, `render_cover_letter_guide()`,
  `render_privacy_policy()` and `render_terms_of_service()` in `src/ui/guides.py`.

### Guide articles (`src/ui/guides.py`)
Each key of `GUIDES_META` is a page, rendered by `render_guide_article()` from the Markdown
file of the same name in `docs/guides/`.
- `why-75-rejected`
- `pass-ats-scanner-2026`
- `pdf-vs-docx`
- `ats-friendly-templates`
- `keywords-software-engineers`
- `resume-no-experience`
- `ai-hiring-tools-2026`

### Protected pages
Guests who open one of these are sent to sign in. The set is `PROTECTED_PAGES`, defined near
the top of `app.py` (search for `PROTECTED_PAGES =`):
- `resume-builder`, `my-cvs`, `my-analyses`, `my-comparisons`, `compare-report`, `settings`

Analyze CV, Compare Resumes and Cover Letter are not in that set. Each of those pages shows
guests a sign-in prompt in place of its form instead; see
[KNOWN_ISSUES.md §4](KNOWN_ISSUES.md#4-sign-in-checks-for-ai-features-live-in-the-ui-layer).

---

## 4) Feature Status

## 4.1 Single Resume Analysis
- Requires sign-in. Input: a job description (required) and one `.pdf` or `.docx` file.
- File size limit: 2 MB (`MAX_FILE_MB` in `src/config.py`, and `maxUploadSize` in
  `.streamlit/config.toml`).
- Flow: size and archive checks → text extraction → every score computed in code
  (`analyze_cv()` in `src/services/analysis.py`) → one Gemini call for the three AI subscores,
  constrained by a JSON schema and validated with pydantic (untrusted CV and job-description
  text is fenced by `src/prompt_fence.py`) → report page. The AI subscores appear only in the
  downloaded PDF and Markdown reports; if the AI call fails, those say why the AI assessment
  is unavailable, and the report page is unchanged.
- Limits: `charge_analysis()` caps analyses per user and per client; `charge_ai_call()` in
  `src/llm.py` caps API calls per user, per client and per day.
- Auto-saved per user to the `analyses` table; reviewable from **My Analyses**.

Core files:
- `src/ui/upload.py`
- `src/ui/analysis_runner.py`
- `src/pdf_utils.py`
- `src/services/analysis.py`
- `src/llm.py`
- `src/services/scoring.py`

## 4.2 Multi-Resume Comparison
- Requires sign-in. Compares 2 to 5 resumes against one job description.
- On-page results table: Rank, Resume, Final, JD Align, Text Extraction, Sections, Issues. Top
  Missing Skills is left out of the table on purpose (it truncated mid-word); it appears in
  the Top Match card, the drill-downs and the CSV export.
- Dedicated `compare-report` page (not rendered inline below the form). Page features:
  - 8 sort options: Final Score high→low and low→high, JD Alignment / Text Extraction / Sections
    high→low, Issues low→high and high→low, Resume name A→Z. The rank column re-numbers on sort.
  - Two-column outer card: Comparison Results table (left) and Top Match card (right).
  - Per-resume drill-down expanders with metric tiles, hidden text, suggestions, missing
    skills and keywords, and an
    **Open as full report** button that snapshots into the single-CV report flow.
  - CSV and ReportLab PDF export of the ranked results.
  - A ★ winner marker that stays on the true top match across re-sorts.
- Auto-saved per user to the `comparisons` table after a successful run; reviewable from
  **My Comparisons**.
- Comparisons use the computed scores only (no AI call per resume). If the analysis rate
  limit is reached part-way, the remaining files are skipped with a message.

Core files:
- `src/ui/upload.py` (form and autosave hook)
- `src/ui/compare_report.py` (dedicated results page)
- `src/ui/my_comparisons_page.py` (history list)
- `src/ui/analysis_runner.py` (`run_multi_resume_comparison()`)
- `src/services/comparison_pdf.py` (ReportLab comparison PDF)

See [docs/compareCV.md](compareCV.md) for the full compare-flow reference.

## 4.3 Cover Letter Generator
- Requires sign-in. Required: a resume (upload a PDF/DOCX under the same 2 MB cap, or pick a
  saved CV), the job title and the company name.
- Optional: the job description, how the opening was found, and free-text additional
  information (achievements, projects or tone notes). There is no separate tone control.
- Calls Gemini to draft the letter; shows it as a read-only plain-text preview with a
  Word/DOCX download.

Core files:
- `src/cover_letter/page.py` — Streamlit page renderer.
- `src/cover_letter/service.py` — orchestration (resume parse → prompt build → Gemini → result).
- `src/cover_letter/generator.py` — prompt construction and the call through `src/llm.py`,
  with the reply validated against a pydantic model.
- `src/cover_letter/models.py` — `CoverLetterResult` dataclass.
- `src/cover_letter/validators.py` — input validation (required fields, file type, length caps).
- `src/cover_letter/docx_builder.py` — DOCX export.

## 4.4 Report Page
- Two-column report UI: sticky score sidebar on the left, detail groups on the right.
- Categories: Content, Sections, ATS Essentials, Insights.
- Score display: horizontal animated bar; colour tier green ≥ 80, amber ≥ 60, red < 60. The
  animation (`@keyframes hv-sweep` and `@property --hv-p`) is shared with the homepage hero panel.
- Includes a "How this score is calculated" breakdown card and a collapsed
  "Benchmark against human reviewers" expander (MAE / RMSE / correlation between the
  computed score and human reviewer scores; records last for the session, with a JSON
  download and no import).
- Download options: PDF, Markdown and JSON.

Core file: `src/ui/report.py`. See [docs/report_page.md](report_page.md) for the full reference.

## 4.5 Resume Builder
- Page entry: `render_cv_builder_page()` in `src/ui/cv_builder_page.py`.
- 3-panel workspace: sections, templates and style controls on the left, editor cards in the
  middle, preview with zoom on the right.
- Save/load CVs to the database, import/export JSON, PDF download (headless Chromium via
  Playwright).
- Templates shipped (`TEMPLATE_CONFIGS` in `src/ui/cv_builder_constants.py`): `classic`,
  `modern`, `creative`.
- Real-time preview via a postMessage JS bridge: the name, title and contact details update
  in the template as you type. Every other field, the summary included, shows as a plain
  "Label: value" line while you type, and the formatted sections return on Streamlit's
  normal rerun.
- Split across focused modules:
  - `src/ui/cv_builder_page.py` — page composition: the three panels, toolbar, saving,
    JSON backup and the PDF download.
  - `src/ui/cv_builder_state.py` — session state: defaults, the mirror that keeps fields
    across pages, loading a saved CV and collecting the form into CV data.
  - `src/ui/cv_builder_forms.py` — the editor's per-section forms and the date picker.
  - `src/ui/cv_builder_html.py` — `generate_cv_html()`, the CV as HTML for the preview
    and the PDF.
  - `src/ui/cv_builder_assets.py` — the CSS and JavaScript the page injects.
  - `src/ui/cv_builder_constants.py` — template configs, zoom levels, section ordering.
  - `src/ui/cv_builder_pdf.py` — PDF export pipeline.
  - `src/ui/cv_builder_preview_data.py` — preview-data assembly.
  - `src/ui/cv_builder_value_utils.py` — value normalisation helpers.

See [docs/resume_builder.md](resume_builder.md) for the full reference.

## 4.6 Auth and Accounts
- Email/password auth with bcrypt, cost 12. The password is SHA-256 hashed and
  base64-encoded first (stored with a `bcrypt-sha256$` prefix), because bcrypt reads only
  72 bytes; older hashes without the prefix still verify and are re-hashed at the next
  sign-in. Unknown emails still pay for a bcrypt check, so response time does not reveal
  which accounts exist.
- Server-side sessions: the remember-me cookie (`excelcv_session`, opt-in via
  `ENABLE_PERSISTENT_LOGIN`, which `docker-compose.yml` turns on) is a random token whose
  hash is a `UserSession` row. Sign-out deletes it; a password change, reset or account
  deletion raises `User.session_version`, which `revalidate_session_user()` checks on
  every run.
- Throttling of login, password reset and sign-up through `src/rate_limit.py`, keyed by the
  client address from `src/client_identity.py`.
- Optional Google OAuth, with one-time state recorded in the database; it refuses to link a
  Google login to an existing password account.
- Forgot/reset password token flow (requires the SMTP settings).
- Settings page supports email and password changes and account deletion; deleting an account also
  removes the rate-limit counters keyed on its email address.

Core files:
- `src/auth_utils.py`
- `src/rate_limit.py`
- `src/client_identity.py`
- `src/oauth_utils.py`
- `src/email_utils.py`
- `src/ui/auth_page.py`
- `src/ui/settings_page.py`

---

## 5) Scoring Model

Eleven metrics, each computed in `src/services/scoring.py`:
- Text Extraction (formerly "ATS Parse Rate") — `calculate_ats_parse_rate()`
- Quantifying Impact — `calculate_quantifying_impact()`
- Repetition — `calculate_repetition()`
- Formatting & Punctuation (formerly "Spelling & Grammar") — `calculate_spelling_grammar()`
- Bullets Consistency — `calculate_bullets_consistency()`
- Sections completeness — `calculate_sections()`
- Sections order — `calculate_sections_order()`
- Contact completeness — `calculate_contact_info()`
- ATS Essentials checks — `calculate_ats_essentials()`
- File-name quality — `calculate_file_name_quality()`
- Tailoring / JD alignment — `calculate_tailoring()`

Final weighted score (`calculate_final_score_breakdown()` in `src/services/scoring.py`):

With a job description (`mode="jd_aligned"`):
- Content Quality: 0.30
- JD Alignment: 0.25
- Sections: 0.15
- ATS Essentials: 0.15
- Contact Completeness: 0.15

Without a job description (`mode="no_jd"`), reachable only by calling the scoring functions
directly, since every page that runs an analysis requires a job description:
- Content Quality: 0.35
- Sections: 0.25
- ATS Essentials: 0.25
- Contact Completeness: 0.15

Content Quality is the unweighted mean of Text Extraction, Quantifying Impact, Repetition and
Formatting & Punctuation, plus Bullets Consistency when present (a 4- or 5-way average). See
[docs/METRICS_DOCUMENTATION.md](METRICS_DOCUMENTATION.md) for every metric's rules.

---

## 6) Database Models

Defined in `src/database.py`:
- `User`
- `PasswordResetToken`
- `CV`
- `Analysis`
- `Comparison` — a persisted multi-resume comparison run: the full `rows` list, including each
  row's stashed `_analysis` dict, plus its errors and warnings.
- `UserSession` — one row per remember-me cookie, keyed by the SHA-256 of its token.
- `RateLimitCounter` — fixed-window counters for every rate limit, updated atomically.

Engine: `DATABASE_URL`, or SQLite at `data/excelcv.db` (gitignored) when it is unset.
`init_db()` runs the Alembic migrations in `migrations/versions/` to the latest version at
startup; a database created before migrations existed is stamped at the baseline first. In
Docker the `migrate` service runs them once before the replicas start.

---

## 7) Repository Layout

An orientation, not a file listing: run `git ls-files` for every file. Each line names a
directory and what lives there. Where a line says it lists a directory's files in full, it
does, and the guard test fails when a file is added there without a line here. Elsewhere only
the main files are named.

### Root (all files)
- `app.py` — entry point: page routing, session handling, the sign-in gate, theme.
- `README.md` — project overview.
- `requirements.txt` / `requirements-dev.txt` — runtime and development dependencies.
- `pyproject.toml` — ruff, mypy, pytest and coverage configuration.
- `alembic.ini` — Alembic configuration; the database URL comes from `DATABASE_URL`.
- `Dockerfile` — the app image: non-root, Chromium for PDF export, a health check.
- `docker-compose.yml` — HAProxy, three app replicas, a one-off migration job and Postgres.
- `.dockerignore` — keeps `.env`, data, tests and docs out of the image.
- `.env.example` — documents the settings; the app never reads it (see `docs/SETUP.md`).
- `.pre-commit-config.yaml` — pre-commit hooks (whitespace fixers, ruff, ruff-format).
- `.gitattributes`, `.gitignore`.

### Directories
- `.github/` — `.github/workflows/ci.yml` (ruff, mypy, pip-audit, tests with coverage, Docker build)
  and `.github/pip-audit-ignore.txt` (reviewed advisory ignores, read in CI by
  `scripts/pip_audit_ignores.py`). The `.github/workflows/` directory holds only that workflow.
- `.streamlit/` — `.streamlit/config.toml` (upload cap, theme, server settings).
- `assets/` — `assets/images/` holds the logo PNGs used by the header and sign-in page.
- `deploy/` — `deploy/haproxy.cfg`, the load balancer configuration.
- `migrations/` — Alembic: `migrations/env.py`, `migrations/script.py.mako` and one file per
  schema version in `migrations/versions/`.
- `data/` — the SQLite database `data/excelcv.db` (created on first run, gitignored) and
  `data/.gitkeep`.
- `docs/` — this guide, `docs/SETUP.md`, `docs/KNOWN_ISSUES.md`,
  `docs/METRICS_DOCUMENTATION.md`, the feature references (`docs/report_page.md`,
  `docs/compareCV.md`, `docs/resume_builder.md`), the README demo GIFs in
  `docs/images/`, and `docs/guides/`, which holds one Markdown file per guide article
  (section 3).
- `scripts/` (all files) — `scripts/pip_audit_ignores.py` parses the pip-audit ignore list
  for CI; `scripts/ui_check.py` screenshots the main pages at three widths in both themes
  against a running app and fails on broken layout (docs/SETUP.md section 8).
- `src/` (all top-level modules):
  - `src/config.py` — `.env` loading, settings, the `SESSION_SECRET` guard, `MAX_FILE_MB`.
  - `src/auth_utils.py` — password hashing, sessions, login/reset/sign-up throttling.
  - `src/rate_limit.py` — database-backed rate limits and one-time claims.
  - `src/client_identity.py` — the client address, trusting only configured proxies.
  - `src/llm.py` — the only Gemini caller: retries, fallback model, cost limits, logging.
  - `src/input_limits.py` — CV, job-description and file-size caps.
  - `src/oauth_utils.py` — Google OAuth state and token exchange.
  - `src/email_utils.py` — password-reset and contact-form email (SMTP).
  - `src/database.py` — SQLAlchemy engine and models.
  - `src/prompt_fence.py` — fences untrusted CV and job-description text inside prompts.
  - `src/pdf_utils.py` — PDF (pypdf) and DOCX text extraction.
  - `src/hidden_text.py` — finds text a reader cannot see in a PDF or DOCX, so it is
    flagged and kept out of scoring.
  - `src/colour.py` — colour parsing and WCAG contrast, shared by the hidden-text check
    and the builder's templates.
- `src/services/` (all files) — business logic:
  - `src/services/analysis.py` — `analyze_cv()`: assembles the `analysis` dict from the
    computed metrics, the AI subscores and the Insights lists.
  - `src/services/scoring.py` and `src/services/scoring_constants.py` — every metric and the
    final score.
  - `src/services/reporting.py` — the downloadable PDF and Markdown analysis reports.
  - `src/services/comparison_pdf.py` — the comparison PDF.
  - `src/services/pdf_generator.py` — saved-CV PDF export (ReportLab).
  - `src/services/evaluation.py` — MAE / RMSE / correlation for the evaluation toolkit.
  - `src/services/records.py` — saved CVs, analyses and comparisons, every query scoped to
    the owner. Pages call it instead of opening database sessions; a test enforces that.
  - `src/services/accounts.py` — the Settings page's account changes: email, password,
    Google unlink and account deletion.
- `src/cover_letter/` (all files) — the cover-letter feature; section 4.3 describes each module.
- `src/ui/` — every page renderer and its styling. Main modules: `src/ui/upload.py`,
  `src/ui/report.py`, `src/ui/compare_report.py`, `src/ui/cv_builder_page.py`,
  `src/ui/guides.py`, `src/ui/static_pages.py`, `src/ui/auth_page.py`,
  `src/ui/settings_page.py`, `src/ui/analysis_runner.py` and `src/ui/app_utils.py`. The
  My CVs / My Analyses / My Comparisons pages share `src/ui/list_pages.py`; theming is in
  `src/ui/theme.py`, `src/ui/css_injection.py` and `src/ui/css_generators.py`.
- `src/assets/` — `src/assets/ui/base_theme.css.tpl` (the theme stylesheet template)
  and `src/assets/images/` (the cover-letter page image).
- `tests/` — the suite (written with `unittest`, run with pytest), plus
  `tests/conftest.py`, which points every test at a throwaway database, `tests/temp_db.py`
  for tests that need their own, and `tests/repo_files.py`, a helper for tests that check
  committed files. Several tests guard documentation against the code, this file included.

---

## 8) Known Gaps and Cleanup Candidates

Tracked defects and dormant features are recorded in [docs/KNOWN_ISSUES.md](KNOWN_ISSUES.md),
and test-coverage gaps in [docs/SETUP.md §8](SETUP.md#8-tests-and-checks). Not recorded
elsewhere:

1. The largest modules, `src/ui/cv_builder_assets.py` and `src/ui/css_injection.py`, are
   mostly CSS and JavaScript held in Python strings. Moving them into static files under
   `src/assets/` would let a linter check them; the Python around them is small.
2. Report-page snapshots live in memory (`_report_snapshot_store()` in `src/ui/app_utils.py`, an
   `@st.cache_resource` dict). Shareable `?rid=` links survive Streamlit reruns but not a server
   restart, and behind the load balancer they open only on the replica that made them.
   Production would want database-backed snapshots.
3. Saved comparisons are listed per user on **My Comparisons**, but opening one loads it into
   the session; there is no shareable permalink.
4. The privacy policy (`_PRIVACY_POLICY_BODY_MD` in `src/ui/guides.py`) was checked against
   what the app stores on December 23, 2026. It has to change with the data model, and its
   paragraph on Google's Gemini API tiers has to match the tier and terms the deployment uses.

---

## 9) Run and Setup

```bash
py -3 -m pip install -r requirements.txt
py -3 -m playwright install chromium
py -3 -m streamlit run app.py

# or the load-balanced stack: HAProxy + 3 replicas + Postgres on http://localhost:8080
docker compose up --build
```

Required settings (in `.env`):
- `GOOGLE_API_KEY`
- `SESSION_SECRET`

The app refuses to start without a valid `SESSION_SECRET`. Every optional setting (OAuth,
SMTP, persistent login, Gemini limits, login throttling) is documented in
[docs/SETUP.md](SETUP.md), which is the reference for setup.

---

## 10) Key File Pointers

- Routing and session orchestration: `app.py`
- Widget-callback guard: `src/ui/callbacks.py` (`safe_callback`, on every on_click and
  on_change callback)
- Page list and URL helpers: `src/ui/app_utils.py` (`APP_PAGES`, `_build_page_href()`, the
  report snapshot store)
- Upload and compare form: `src/ui/upload.py`
- Comparison results page: `src/ui/compare_report.py`
- Saved comparisons list: `src/ui/my_comparisons_page.py`
- Single and multi analysis runners: `src/ui/analysis_runner.py`
- Analysis assembly: `src/services/analysis.py`
- Gemini calls, retries and cost limits: `src/llm.py`
- Rate limits and client address: `src/rate_limit.py`, `src/client_identity.py`
- Load balancer: `deploy/haproxy.cfg`
- Prompt-injection fencing: `src/prompt_fence.py`
- Scoring engine: `src/services/scoring.py`
- Report rendering: `src/ui/report.py`
- Resume builder (entry): `src/ui/cv_builder_page.py`
- Guide articles, Resume Tips, privacy and terms pages: `src/ui/guides.py`
- Cover-letter page: `src/cover_letter/page.py`
- Cover-letter pipeline: `src/cover_letter/service.py`, `src/cover_letter/generator.py`,
  `src/cover_letter/docx_builder.py`
- Auth, sessions and cookies: `src/auth_utils.py`
- ORM models and database init: `src/database.py`, migrations in `migrations/versions/`
- Theme and style injection: `src/ui/theme.py`, `src/ui/css_injection.py`,
  `src/assets/ui/base_theme.css.tpl`

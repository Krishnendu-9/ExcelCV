<p align="center">
  <img src="assets/images/ExcelCV.png" alt="ExcelCV" width="420">
</p>

<p align="center">
  <b>Scores a resume against a job description with explainable, rule-based metrics,<br>
  ranks multiple candidates side by side, and generates tailored cover letters.</b>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="Streamlit" src="https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white">
  <img alt="Gemini" src="https://img.shields.io/badge/Google%20Gemini-3.8%20Flash-4285F4?logo=google&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white">
  <img alt="HAProxy" src="https://img.shields.io/badge/HAProxy-3.2-106DA9">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white">
</p>

---

ExcelCV is a career tool built on Streamlit and Google Gemini. Every score it reports
is computed in code from the CV and the job description, so the same inputs always give
the same number and each number can be traced to the rule that produced it. Gemini
writes the cover letters and supplies three subscores (skills alignment, experience
alignment, ATS readiness) for the downloadable PDF and Markdown reports, labelled as the
model's assessment; it sets no score on the report page, and a failed AI call never
blocks a report. ExcelCV also ranks a shortlist of candidates against one job
description, and includes a resume builder with live preview and PDF export.

It runs as one process on a laptop, or as three replicas behind an HAProxy load balancer
with Postgres, with every limit and session shared through the database.

ExcelCV began as a college group project.

## Demo

**Analyze a resume.** Paste a job description, upload a resume, and read the scored report.

![Pasting a job description, uploading a resume and opening the report](docs/images/analyze.gif)

**Rank a shortlist.** Compare two to five resumes against one job description.

![Comparing two resumes and opening one resume's details](docs/images/compare.gif)

**Build a resume.** Open a saved CV and switch templates in the live preview.

![Opening a saved CV in the builder and switching between the three templates](docs/images/builder.gif)

The resumes and the CV in these recordings are made up.

## Features

### CV analyzer

- Upload a resume (PDF or DOCX, max 2 MB) and paste a job description
- **Explainable weighted score (0–100)** across five components: content quality, JD
  alignment, section structure, ATS essentials, contact completeness
- Download the report as PDF, Markdown or JSON; every analysis is saved to **My Analyses**

### Multi-resume comparison

- Compare 2–5 resumes against one job description
- Ranked table with inline meter bars: final score, JD alignment, text extraction, sections, issues
- Eight sort options that renumber the rank column and carry through to CSV and PDF exports
- Top match card with an identity-based winner pill that tracks the true top match across sorts
- Per-resume drill-down with metric tiles, any hidden text found, missing skills, suggestions,
  missing keywords, and a jump to the full report
- CSV and ReportLab PDF export of the shortlist
- Uses the computed scores only, so a comparison costs no AI quota; if the analysis rate
  limit is reached part-way, the remaining files are marked `skipped (rate limit)`
- Saved per user; revisit from **My Comparisons**

### Cover letter generator

Give it a resume (upload a PDF or DOCX, or pick a CV saved in the resume builder), the job
title and the company name; all three are required. The job description, where you found
the role and any extra notes are optional. Gemini drafts the letter, which you can preview
as plain text on the page and download as DOCX.

### Resume builder

- Three-panel workspace: sections and style controls, editable cards, zoomable preview
- Live preview through a postMessage JS bridge: name, title and contact details update in
  the template as you type; other sections show your text as plain lines while you type and
  are redrawn in the template when you leave the field and Streamlit reruns
- Three templates — Classic, Creative, Modern — each with a distinct layout in both the
  preview and the exported PDF
- Nine section types, all collapsible. Every section but Personal Information, which is
  always the resume's header, can be reordered and hidden; in Modern and Creative, Skills,
  Languages and Interests (and Certifications in Modern) sit in the sidebar, so sections
  reorder within their column
- Accent colour, font, font size, line height and spacing, persisted per saved CV
- One-click PDF download; manage saved CVs from **My CVs**

### Evaluation toolkit

A calculator, not a published evaluation: you enter a human reviewer's score for each
resume you analyse, and it computes the MAE, RMSE and Pearson correlation between those
scores and ExcelCV's computed score (never Gemini's). No dataset or result ships with the
project. Records last for the current session; they can be downloaded as JSON but not
loaded back in.

### How far to trust the score

The score is explainable, not validated. Its five components and their weights
([docs/METRICS_DOCUMENTATION.md](docs/METRICS_DOCUMENTATION.md#final-score-your-score-0-100)) are design
choices, fixed in code rather than learned, and they have never been checked against hiring
outcomes or recruiters' decisions. Applicant tracking systems don't publish how they rank,
so ATS Essentials checks what such systems are known to need (standard section headings,
text that can be extracted, a sensible file format, contact details) and not how any one
of them scores. What the score does guarantee: the same resume and job description always
give the same number, and every point traces to the rule that produced it. The evaluation
toolkit above is how it could be checked against human reviewers; no such study has been
done.

### Accounts

Email and password registration with bcrypt (the password is SHA-256 hashed first, so
characters past bcrypt's 72-byte limit still count), Google OAuth 2.0, and optional persistent
login through a server-side session that sign-out and password changes revoke on every
device. Password reset by email. Account settings for changing email or password and
deleting the account.

## Security and abuse protection

Written for a public deployment. What an attacker can and can't do:

| Threat | Defence |
|---|---|
| Password guessing | Failed logins are limited per account per client (5 / 15 min) and per client (30); bcrypt runs even for unknown emails, so timing doesn't reveal which accounts exist |
| Locking someone out | Failures from many clients against one account only add a 2 s delay; accounts are never locked |
| Spoofing a client address to dodge limits | `X-Forwarded-For` is ignored unless `TRUSTED_PROXY_HOPS` says a proxy is in front, and then only the entry that proxy wrote is used; HAProxy strips client-sent forwarding headers |
| Running up the Gemini bill | Every API call, retries included, is counted per user, per client and against a daily budget for the whole app; SDK-level retries and auto-continuation are off so nothing goes uncounted |
| Spam sign-ups, reset-email bombing | Sign-ups limited per client per hour; reset requests limited per account per client and per client, and each account receives at most 10 reset emails per 30 minutes |
| Stolen session cookie | Sessions are random tokens stored as SHA-256 hashes; sign-out deletes the row, and a password change, reset or account deletion revokes every session |
| Google account claiming a password account | Refused: a Google login never links to an existing password account |
| OAuth replay | One-time state, HMAC-signed, bound to the browser, and claimed once in the database so a replay fails on every replica |
| Prompt injection in a resume | Untrusted text is fenced with a random delimiter; replies must match a JSON schema and are validated with pydantic, so injected text can't change the output's shape |
| Keyword stuffing with hidden text | Text a reader cannot see (white on white, under 3 pt, invisible, transparent or off the page, or a hidden DOCX run) is dropped before scoring and before any prompt, and the report and comparison flag it. Colour is judged against what is actually behind the text, so white on a dark sidebar stays visible |
| Malicious uploads | 2 MB cap at the server and again in code, 10-page PDF limit, DOCX zip-bomb checks (entry count and uncompressed size) before parsing |
| Floods | HAProxy drops an address with more than 40 open or 60 new connections per 10 s, answers 429 past 300 requests per 10 s, and rejects bodies over 5 MB; slow-header clients time out after 10 s |
| Clickjacking, XSS reach, info leaks | CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, HSTS behind TLS; tracebacks go to the log, never to the browser; the one CDN script is pinned with Subresource Integrity |
| Container escape impact | App containers run as a non-root user with a read-only filesystem, no Linux capabilities and memory/CPU limits |

What is not defended is listed in [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md): a replica
restart drops the browser sessions it held, sign-in checks for AI features live in the UI
layer, Pillow is held below 13, and the hidden-text check does not judge colour over images
or look inside PDF form objects and DOCX text boxes.

## Architecture

```text
                 ┌────────────────────────────────────────────────────────┐
 browser ──────► │ HAProxy: sticky cookie · per-IP limits · CSP/headers   │
                 └───────┬──────────────────┬──────────────────┬──────────┘
                         ▼                  ▼                  ▼
                   ┌──────────┐       ┌──────────┐       ┌──────────┐
                   │   app1   │       │   app2   │       │   app3   │   Streamlit
                   └────┬─────┘       └────┬─────┘       └────┬─────┘
                        │   UI → services/analysis → scoring (all scores)
                        │                        └─► llm.py ──► Gemini (3 subscores,
                        ▼                                       cover letters)
            ┌──────────────────────────────────────────────────────────┐
            │ Postgres: users · CVs · analyses · comparisons ·         │
            │ sessions · rate-limit counters · one-time OAuth state    │
            └──────────────────────────────────────────────────────────┘
```

- **Stateless replicas.** Nothing that matters lives in one process. Rate limits are
  counters updated with a single atomic `INSERT … ON CONFLICT DO UPDATE`, so two replicas
  can't both let the 6th login attempt through. The load balancer is sticky only because
  Streamlit keeps each tab's UI state in memory and talks to it over a websocket.
- **One door to the model.** `src/llm.py` is the only module that imports the Gemini SDK
  (a test enforces it). It owns retries (main model twice, then a fallback model), timeouts,
  error classification by HTTP status, cost accounting and per-call logging.
- **Schema migrations.** Alembic, run automatically on start-up locally and by a one-off
  `migrate` job before the replicas start in Docker. CI fails if a model changes without a
  migration.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend and server | Streamlit 1.54 (pinned; see docs/SETUP.md §8) |
| AI | Google Gemini 3.8 Flash, 3.7 Flash fallback (`google-genai`), pydantic-validated JSON |
| Database | SQLAlchemy 2.0 on Postgres 17 (deployed) or SQLite (local), Alembic migrations |
| Load balancing | HAProxy 3.2, three app replicas, Docker Compose |
| Auth | bcrypt, server-side sessions, Google OAuth 2.0 |
| Document parsing | pypdf, python-docx |
| PDF export | ReportLab (reports), headless Chromium via Playwright (resume builder) |
| DOCX export | python-docx |
| Email | SMTP, optional, for password reset |

## Getting started

**1. Install dependencies.**

```bash
pip install -r requirements.txt
```

**2. Install the Chromium browser used by the resume builder's PDF export.**

```bash
python -m playwright install chromium
```

The rest of the app works without this, but the resume builder's **Download PDF** button
will not.

**3. Create a `.env`.** Copy `.env.example` and fill in the two required values:

```env
GOOGLE_API_KEY=your-gemini-api-key
SESSION_SECRET=a-64-character-random-hex-string
```

`SESSION_SECRET` is **required** — the app refuses to start without one, and rejects
placeholder or short values. Generate one with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Everything else is optional and documented inline in `.env.example`: auth throttling,
Gemini cost limits and input caps, proxy trust, Google OAuth credentials, and SMTP for
password reset.

**4. Run it.**

```bash
streamlit run app.py
```

The SQLite database is created at `data/excelcv.db` and migrated on first run.

**Or run the production layout** (HAProxy, three replicas, Postgres) with Docker. Also set
`POSTGRES_PASSWORD` and `STREAMLIT_COOKIE_SECRET` in `.env`, then:

```bash
docker compose up --build      # http://localhost:8080
```

See [docs/SETUP.md](docs/SETUP.md) for the full walkthrough, including OAuth, SMTP, TLS and
scaling.

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest --cov
```

The suite runs against a throwaway database and never calls Gemini. It covers the rate
limiter (including concurrent hits on one key), client-address resolution behind proxies,
sessions and their revocation, login/reset/sign-up throttling, OAuth state and account
linking, the Gemini client's retry, fallback and cost accounting with a fake SDK, prompt
fencing, upload limits, scoring, the analysis and comparison runners, the cover-letter
pipeline, the exports, and the documentation itself: docs that name a function, file or
setting fail the build when it no longer exists.

CI runs ruff, mypy on every module, a pip-audit dependency audit that fails on any advisory,
the suite with coverage (failing below 74%, pages included), an Alembic check that the migrations match the models, an HAProxy config check
and a Docker build on every push and pull request.

## Project structure

```text
excelcv/
├── app.py                      # Entry point: routing, auth gating, theme
├── src/
│   ├── config.py               # Environment loading and file-size limits
│   ├── database.py             # SQLAlchemy models and engine (SQLite or Postgres)
│   ├── auth_utils.py           # Sessions, bcrypt, login/reset/sign-up throttling
│   ├── rate_limit.py           # Database-backed rate limits shared by all replicas
│   ├── client_identity.py      # Client address, trusting only configured proxies
│   ├── oauth_utils.py          # Google OAuth state and token exchange
│   ├── llm.py                  # The only Gemini caller: retries, fallback, cost limits
│   ├── input_limits.py         # CV, job-description and file-size caps
│   ├── prompt_fence.py         # Delimiter fencing for untrusted prompt input
│   ├── pdf_utils.py            # PDF and DOCX text extraction with upload checks
│   ├── email_utils.py          # SMTP password-reset email
│   ├── cover_letter/           # Prompt, pipeline, validation, DOCX export
│   ├── services/               # Analysis, scoring, reports, PDFs, saved records, accounts
│   ├── ui/                     # Streamlit pages, layout, theming, resume builder
│   └── assets/                 # Global CSS template and the cover-letter image
├── migrations/                 # Alembic schema migrations
├── deploy/haproxy.cfg          # Load balancer configuration
├── Dockerfile                  # App image (non-root, Chromium for PDF export)
├── docker-compose.yml          # HAProxy + 3 replicas + migrate job + Postgres
├── tests/                      # pytest suite
├── docs/                       # Setup, known issues, feature references, metrics
├── scripts/                    # pip-audit helper for CI, and the screenshot UI check
├── assets/images/              # Logos
├── data/                       # SQLite database for local runs, gitignored
└── .github/workflows/          # CI
```

## Database schema

```text
users
  id (UUID PK) | email | hashed_password | full_name | google_id | created_at

password_reset_tokens
  id (UUID PK) | user_id (FK) | token_hash | expires_at | created_at

cvs                 resume builder saves
  id (UUID PK) | user_id (FK) | title | template | data (JSON) | created_at | updated_at

analyses            saved on every single-resume upload
  id (UUID PK) | user_id (FK) | cv_name | job_description | result (JSON)
              | match_score | created_at

comparisons         saved on every successful multi-resume run
  id (UUID PK) | user_id (FK) | job_description | rows (JSON) | errors (JSON)
              | warnings (JSON) | resume_count | top_score | top_resume_name | created_at

user_sessions       one row per remember-me cookie
  token_hash (PK) | user_id (FK) | session_version | created_at | expires_at

rate_limit_counters every rate limit, and one-time OAuth state
  key + window_start (PK) | count | expires_at
```

`users` also carries `session_version`, raised to revoke every session at once.

## Troubleshooting

| Problem | Fix |
|---|---|
| App refuses to start, complaining about `SESSION_SECRET` | Generate one as shown above. Placeholder and short values are rejected on purpose. |
| Resume builder PDF download fails | Run `python -m playwright install chromium`. |
| DOCX contained no extractable text | The file holds image-based text. Open it in Word and check the text is selectable. |
| Google OAuth not working | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_REDIRECT_URI` must match the Google Cloud Console configuration exactly. |
| Google sign-in reports a missing cookie | Click Continue with Google again. If it repeats, the browser is blocking cookies for this site. |
| Downloaded reports say "AI assessment unavailable" | The computed scores are complete; the message says why the AI call failed (no key, the app's limit, Google's quota). Without `GOOGLE_API_KEY`, Analyze and Compare still work; only the cover letter and the AI subscores need it. |
| Password-reset email link opens the wrong address | Set `APP_URL` to the address users open (Docker sets `http://localhost:8080`). |
| Comparison marks files `skipped (rate limit)` | The analysis rate limit was reached; retry those files in a minute. |

## Reference documentation

- [docs/SETUP.md](docs/SETUP.md) — full setup walkthrough, settings and Docker
- [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) — what is open, what was fixed and how
- [docs/excelcv.md](docs/excelcv.md) — repository snapshot
- [docs/compareCV.md](docs/compareCV.md) — multi-resume comparison
- [docs/report_page.md](docs/report_page.md) — analysis report
- [docs/resume_builder.md](docs/resume_builder.md) — resume builder
- [docs/METRICS_DOCUMENTATION.md](docs/METRICS_DOCUMENTATION.md) — how each metric is calculated

# ExcelCV — Setup Guide

ExcelCV is a Streamlit application: an AI-powered CV reviewer + multi-resume comparator + resume builder + cover-letter generator, backed by SQLite on one machine or Postgres behind a load balancer.

> **Deploying anywhere other than your own machine? Read [KNOWN_ISSUES.md](KNOWN_ISSUES.md) first.** It records what is still open (sessions lost when a replica restarts, sign-in checks that live in the UI layer, Pillow held below 13, hidden-text cases the detector does not judge) and how the earlier problems (hidden-text keyword stuffing, a builder edit lost on navigation) and abuse problems (spoofable client addresses, account lock-out, uncounted AI calls, unlimited sign-ups) were fixed. To run the load-balanced stack, see [§9](#9-running-the-load-balanced-stack-docker).

---

## 1) Prerequisites

- **Python 3.13** — the version CI tests and `pyproject.toml` targets.
- A **Google Gemini API key** — sign up at [aistudio.google.com](https://aistudio.google.com/app/apikey). Free tier is sufficient for development.

OS notes:
- **Windows**: use `py -3` (the launcher) in the commands below.
- **macOS / Linux**: replace `py -3` with `python3`.

---

## 2) Install Dependencies

```bash
# Windows
py -3 -m pip install -r requirements.txt

# macOS / Linux
python3 -m pip install -r requirements.txt
```

If you prefer a virtual environment (recommended):

```bash
# Windows
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then install the headless Chromium browser that the **resume builder's PDF export** launches at runtime (through Playwright, which `requirements.txt` already installs):

```bash
# Windows
py -3 -m playwright install chromium

# macOS / Linux
python3 -m playwright install chromium
```

Everything else works without it, but the resume builder's **Download PDF** button will fail until Chromium is installed.

---

## 3) Configure Environment

Copy `.env.example` to `.env` in the repo root and fill in the keys:

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

### Required

| Variable | Purpose |
|---|---|
| `GOOGLE_API_KEY` | Gemini API key. Without it the Cover Letter generator doesn't work and downloaded reports mark the AI subscores unavailable; Analyze CV and Compare Resumes still compute every score. |
| `SESSION_SECRET` | Signs session cookies and Google OAuth state. **The app refuses to start without it.** It must be at least 32 characters and must not be a published placeholder: the value in `.env.example`, `changeme`, `change-this` and similar are all rejected. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"`. |

`.env.example` is documentation only; the app never reads it. Copying it unchanged leaves `SESSION_SECRET` at its placeholder, which is rejected on purpose.

### Optional

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_MODEL` | Main Gemini model. | `gemini-3.8-flash` |
| `GEMINI_FALLBACK_MODEL` | Tried once when the main model is overloaded or out of quota. | `gemini-3.7-flash` |
| `GEMINI_MAX_ATTEMPTS` | Calls per AI request, retries and fallback included (1–5). | `3` |
| `GEMINI_TIMEOUT_SECONDS` | Timeout of each call. | `60` |
| `ENABLE_PERSISTENT_LOGIN` | `1` keeps users signed in across reloads for 3 days with a cookie that is revoked server-side on sign-out or password change. | `0`; `1` in `docker-compose.yml` |
| `DATABASE_URL` | SQLAlchemy URL. Use Postgres (`postgresql+psycopg://…`) when more than one process serves the app. | `sqlite:///data/excelcv.db` |
| `TRUSTED_PROXY_HOPS` | Proxies you control in front of the app. `0` ignores `X-Forwarded-For` entirely; behind the bundled HAProxy, `1`. | `0` |
| `TRUSTED_PROXY_CIDRS` | Optional comma-separated proxy address ranges; `X-Forwarded-For` is then read only from them. | *(empty)* |

### Optional - Production Safety Guardrails

These env vars are optional. If unset, the app uses safe defaults.

#### Auth throttling (login, forgot password, sign-up)

Counters are rows in the database, shared by every replica. A *client* is the address from
`TRUSTED_PROXY_HOPS` above.

| Variable | Purpose | Default |
|---|---|---|
| `AUTH_LOGIN_WINDOW_SECONDS` | Window for counting failed logins. | `900` |
| `AUTH_LOGIN_MAX_ATTEMPTS` | Failed logins per account from one client before that client must wait. | `5` |
| `AUTH_LOGIN_CLIENT_MAX_ATTEMPTS` | Failed logins per client, any account. | `30` |
| `AUTH_LOGIN_ACCOUNT_SLOWDOWN_AFTER` | Failures on one account from all clients after which each attempt waits 2 s. Accounts are never locked. | `20` |
| `AUTH_RESET_WINDOW_SECONDS` | Window for counting reset requests. | `1800` |
| `AUTH_RESET_MAX_ATTEMPTS` | Reset requests per account from one client. | `3` |
| `AUTH_RESET_CLIENT_MAX_ATTEMPTS` | Reset requests per client, any account. | `10` |
| `AUTH_RESET_ACCOUNT_MAX_EMAILS` | Reset emails one account can receive in the window. | `10` |
| `AUTH_SIGNUP_MAX_PER_HOUR` | New accounts per client per hour. | `5` |

#### Gemini API usage guardrails

Every API call is counted, retries included.

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_RATE_WINDOW_SECONDS` | Window for the two limits below. | `60` |
| `GEMINI_MAX_REQUESTS_PER_WINDOW` | API calls per signed-in user or guest session. | `20` |
| `GEMINI_MAX_REQUESTS_PER_CLIENT_WINDOW` | API calls per client address, all sessions together. | `40` |
| `GEMINI_DAILY_BUDGET` | API calls per day for the whole app: a ceiling on the bill. | `2000` |
| `ANALYSIS_MAX_PER_MINUTE` | Analyses per user or guest session per minute, with or without AI. | `30` |
| `ANALYSIS_MAX_PER_MINUTE_PER_CLIENT` | Analyses per client address per minute. | `60` |

Input caps, checked before any parsing or API call:

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_MAX_CV_CHARS` | Longest CV text accepted. Longer CVs are rejected with a message; anything accepted is sent to the model whole. The default is four A4 pages of text packed edge to edge at 10 pt, beyond any real resume (derivation in `src/input_limits.py`). | `26624` |
| `GEMINI_MAX_JD_CHARS` | Longest job description accepted, for both analysis and cover letters. Same rule: rejected if longer, never silently cut. | `40000` |
| `GEMINI_MAX_FILE_SIZE_BYTES` | File-size guardrail for analysis. Can only **lower** the 2 MB upload cap; a larger value has no effect. | `2097152` |
| `GEMINI_ANALYSIS_MAX_OUTPUT_TOKENS` | Most output tokens the AI-subscore call may return. | `1024` |

### Optional — Google OAuth ("Continue with Google" button)

Skip this entire group if you only want email/password sign-in.

| Variable | Purpose |
|---|---|
| `GOOGLE_CLIENT_ID` | OAuth 2.0 Client ID from Google Cloud Console |
| `GOOGLE_CLIENT_SECRET` | OAuth 2.0 Client Secret |
| `GOOGLE_REDIRECT_URI` | Must match a URI authorized in the Console. Default: `http://localhost:8501` |

To set up OAuth:
1. Go to [console.cloud.google.com/apis/credentials](https://console.cloud.google.com/apis/credentials).
2. Create an **OAuth 2.0 Client ID** (Application type: **Web application**).
3. Add `http://localhost:8501` (and any other host you'll run from) under **Authorized redirect URIs**.
4. Paste the generated Client ID / Secret into `.env`.

### Optional — SMTP (password reset emails)

Skip if you don't need the "Forgot password?" flow.

| Variable | Purpose | Default |
|---|---|---|
| `SMTP_HOST` | SMTP server hostname | `smtp.gmail.com` |
| `SMTP_PORT` | SMTP port | `587` |
| `SMTP_USER` | SMTP username (often the sender email) | *(empty — disabled)* |
| `SMTP_PASSWORD` | SMTP password. For Gmail, use an **[App Password](https://myaccount.google.com/apppasswords)**, not your account password. | *(empty)* |
| `SMTP_FROM` | "From" address. Falls back to `SMTP_USER` if blank. | *(empty)* |
| `SMTP_ENCRYPTION` | `tls`, `ssl`, or empty for plain. | `tls` |
| `APP_URL` | The address users open the app at; password-reset links point here. Set it to the real domain when deployed. | `GOOGLE_REDIRECT_URI`, else `http://localhost:8501`; `http://localhost:8080` under docker compose |
| `SUPPORT_EMAIL` | The support inbox. Users see it in the Support dialog and page, the privacy policy and the terms; contact and feedback messages are delivered to it, and replies to acknowledgement emails go to it. | `excelcv.support@gmail.com` |

If `SMTP_USER` or `SMTP_PASSWORD` is empty, "Forgot password?" tells the user that reset by email isn't available and to contact the support address; the reason goes to the server log, not the page. With email configured, the page always says "if that email is registered, a link has been sent", so users don't learn which addresses exist.

---

## 4) Run the App

```bash
# Windows
py -3 -m streamlit run app.py

# macOS / Linux
python3 -m streamlit run app.py
```

The console will print:

```
Local URL:    http://localhost:8501
Network URL:  http://<your-LAN-ip>:8501
```

Open the Local URL in your browser. On first run the SQLite database is created at `data/excelcv.db` and brought to the latest schema by the Alembic migrations in [`migrations/`](../migrations/): `users`, `cvs`, `analyses`, `comparisons`, `password_reset_tokens`, `user_sessions` and `rate_limit_counters`.

### Useful runtime knobs

These live in [`.streamlit/config.toml`](../.streamlit/config.toml) — don't delete the file:

- **Upload cap = 2 MB per file** (`maxUploadSize = 2`). Enforced at the network layer before the Python validation in [src/ui/upload.py](../src/ui/upload.py) runs. It must match `MAX_FILE_MB` in [src/config.py](../src/config.py); a test checks that they agree.
- **Hot-reload via polling** (`fileWatcherType = "poll"`) — reliable on Windows where the default inotify-style watcher is flaky.
- **Folder watch blacklist** prevents spurious reruns when the SQLite DB or git refs are written.

Auto-rerun on save is a development setting and is not committed. Turn it on for a local session with `streamlit run app.py --server.runOnSave true`.

---

## 5) Data & Storage

- **Database**: a single SQLite file at `data/excelcv.db` unless `DATABASE_URL` says otherwise. [`src/database.py`](../src/database.py) `init_db()` runs the Alembic migrations to the latest version at startup; a database created before migrations existed is recognised and stamped first. Per-user data (saved resumes, analyses, comparisons) survives logout.
- **Migrations**: after changing a model in `src/database.py`, run `py -3 -m alembic revision --autogenerate -m "what changed"`, review the file it writes under `migrations/versions/`, and check with `py -3 -m alembic check`.
- **WAL mode**: connections use SQLite's write-ahead log (`journal_mode=WAL`, `busy_timeout` 15 s), so concurrent sessions do not block each other on reads. This creates `excelcv.db-wal` and `excelcv.db-shm` next to the database while the app runs.
- **Gitignored**: `data/*.db` and the `-wal` / `-shm` / `-journal` side files are in `.gitignore`, so your local data is never committed.
- **Backup**: the file isn't in version control. **Stop the app first**: while it runs, recent writes may still sit in `excelcv.db-wal`, and copying only `excelcv.db` would miss them. Then copy it:
  ```bash
  # Windows
  copy data\excelcv.db data\excelcv.db.bak

  # macOS / Linux
  cp data/excelcv.db data/excelcv.db.bak
  ```
- **Reset to a clean DB**: stop the app, delete `data/excelcv.db`, restart. `init_db()` will recreate the empty schema. (Warning: this wipes all accounts + saved data.)

---

## 6) Project Layout

```
app.py                        — Main router, page dispatch, auth gating, theme
src/
  auth_utils.py               — Sessions, password hashing, login/reset/sign-up throttling
  database.py                 — SQLAlchemy models and engine (SQLite or Postgres)
  llm.py                      — The only Gemini caller: retries, fallback, cost limits
  rate_limit.py               — Database-backed rate limits shared by every replica
  client_identity.py          — Client address, trusting only configured proxies
  input_limits.py             — CV / job-description / file-size caps
  prompt_fence.py             — Delimiter fencing for untrusted prompt input
  pdf_utils.py                — PDF (pypdf) and DOCX text extraction
  oauth_utils.py              — Google OAuth state and token exchange
  email_utils.py              — Password reset email (SMTP)
  config.py                   — .env loading, SESSION_SECRET guard, MAX_FILE_MB
  cover_letter/               — Cover letter page + service
  services/
    analysis.py               — analyze_cv(): computed scores, AI subscores, insights
    scoring.py                — The rule-based metrics
    pdf_generator.py          — Saved-CV PDF export (ReportLab)
    comparison_pdf.py         — Compare-resumes PDF export
    reporting.py              — Analysis report PDF / Markdown
  ui/
    cv_builder_pdf.py         — Resume builder PDF export (headless Chromium via Playwright)
    upload.py                 — Analyze CV / Compare form (home page)
    report.py                 — Single-CV analysis report view
    compare_report.py         — Ranked comparison results page
    cv_builder_page.py        — Resume Builder workspace
    cv_builder_state.py       — Builder session state, load and collect
    cv_builder_forms.py       — Builder per-section forms
    cv_builder_html.py        — CV HTML for the builder preview and PDF
    cv_builder_assets.py      — Builder CSS and JavaScript
    my_cvs_page.py            — Saved resumes list
    my_analyses_page.py       — Saved analyses list
    my_comparisons_page.py    — Saved comparisons list
    settings_page.py          — Email / password / delete account
    auth_page.py              — Sign in / sign up / forgot password
    layout.py                 — Top nav, footer, theme toggle
    theme.py, css_injection.py, css_generators.py
                              — Theme + CSS injection helpers
migrations/                   — Alembic schema migrations
deploy/haproxy.cfg            — Load balancer: sticky sessions, rate limits, headers
Dockerfile, docker-compose.yml — App image; HAProxy + 3 replicas + Postgres
docs/
  excelcv.md                  — Architecture overview
  compareCV.md                — Compare Resumes feature reference
  resume_builder.md           — Resume Builder behavior reference
  SETUP.md                    — (this file)
```

---

## 7) Troubleshooting

**"Python was not found"** on Windows — install Python from [python.org](https://www.python.org/downloads/) (don't use the Microsoft Store stub), or replace `py -3` with the full path to `python.exe`.

**Streamlit hot-reload not picking up edits** — make sure the file watcher type is set to polling in `.streamlit/config.toml`. This is already set; don't change it.

**`ImportError: No module named ...`** — re-run `pip install -r requirements.txt`. If you used a venv, make sure it's activated.

**AI subscores say "unavailable"** — the computed scores are still shown; only the AI assessment failed. The message says why: no API key, the app's own rate limit, or Google's quota (429). A 429 moves straight to `GEMINI_FALLBACK_MODEL`. The server log has one line per call with the model, attempt and error code.

**Google OAuth redirect mismatch** — `GOOGLE_REDIRECT_URI` must exactly match a value registered in Google Cloud Console **including trailing slash, port, and scheme**. The default `http://localhost:8501` (no trailing slash) is what Streamlit serves locally.

**Upload says "could not read these files (try re-selecting)" on the first try** — known Streamlit hydration race. The app retries up to 2 times silently before surfacing the warning. If you still see it after retries, the file is genuinely unreadable.

**App refuses to start, complaining about `SESSION_SECRET`** — it is missing, shorter than 32 characters, or a placeholder. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"` and put it in `.env`.

**Resume builder "Download PDF" fails with "PDF engine unavailable"** — run `py -3 -m playwright install chromium` (see step 2).

**Google sign-in says the browser did not send back the sign-in cookie** — click Continue with Google again. If it keeps happening, the browser is blocking cookies for this site.

**SQLite "database is locked"** — WAL mode lets reads and writes overlap, and writers wait up to 15 s for each other. A lock error now usually means another program (a DB browser, a second app instance) is holding a write transaction open. Close it.

---

## 8) Tests and checks

```bash
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest                       # every test, against a throwaway database
py -3 -m pytest --cov --cov-report=term-missing
ruff check app.py src tests
ruff format --check .
mypy app.py src
pip-audit --strict --desc on $(python scripts/pip_audit_ignores.py .github/pip-audit-ignore.txt)
```

The `pip-audit` line is what CI runs: `--strict` fails on any advisory, and the script turns
the dated exceptions in `.github/pip-audit-ignore.txt` into `--ignore-vuln` arguments (in
PowerShell, `pip-audit --strict --desc on @(python scripts/pip_audit_ignores.py .github/pip-audit-ignore.txt -split ' ')`).

`tests/conftest.py` points `DATABASE_URL` at a temporary directory and blanks
`GOOGLE_API_KEY` before anything is imported, so the suite never touches `data/excelcv.db`
or calls Gemini. CI runs all of the above, `alembic upgrade head` and `alembic check` on a
fresh database, `haproxy -c` on the load-balancer config, `docker compose config`, and a
Docker build.

Coverage counts all of `src`, pages included, and fails below 74% (`fail_under` in
`pyproject.toml`; 74.6% when it was set, on 2026-12-25). Outside `src/ui` it is about 83%.
The pages average about 68%, and the gaps sit in the ones that are mostly layout around
saved records: My Analyses, My CVs, My Comparisons, the comparison report, sign-in and
Settings are each between 20% and 45%. Their logic has been moved into
`src/services/records.py` and `src/services/accounts.py`, which `tests/test_records.py`
covers; what is left in those pages is widgets. mypy checks every module with no
exceptions.

Streamlit's AppTest drives the pages in-process but runs no CSS or JavaScript, so it
cannot see layout. For that there is a browser check, run by hand against a running app
(best without a Gemini key, since it runs two analyses):

```bash
py -3 -m streamlit run app.py                       # in one terminal
py -3 scripts/ui_check.py --url http://localhost:8501  # in another
```

It signs up a throwaway account, analyses and compares two generated resumes, and visits
every page in the top nav at 390, 1024 and 1440px in light and dark. It saves a
screenshot of each under `ui-check/` (gitignored) and fails if a page shows an error, is
wider than the window, or has a header that overlaps or runs off screen, or if the
narrow-screen Menu is missing or does not work. Run it after any change to the CSS and
before upgrading Streamlit: the CSS targets Streamlit's own page structure, which is why
`requirements.txt` pins Streamlit to one minor version. It is not in CI, which has no
running app.

Not covered by either: the resume builder's drag-and-drop and the cookie JavaScript.

---

## 9) Running the load-balanced stack (Docker)

```bash
cp .env.example .env     # set GOOGLE_API_KEY, SESSION_SECRET, POSTGRES_PASSWORD
                         # and STREAMLIT_COOKIE_SECRET
docker compose up --build
```

Then open http://localhost:8080. What runs:

| Service | What it does |
|---|---|
| `lb` | HAProxy 3.2, the only published port. Balances by least connections with a sticky cookie (Streamlit keeps each tab's session in one process), health-checks `/_stcore/health`, drops floods per client address (connections, request rate, oversized bodies), replaces client-sent forwarding headers with its own, and adds security headers (CSP, `X-Frame-Options`, `nosniff`, HSTS once TLS is on). See [deploy/haproxy.cfg](../deploy/haproxy.cfg). |
| `app1`–`app3` | The app, non-root, read-only filesystem, no Linux capabilities, 1 GB / 1 CPU each, `TRUSTED_PROXY_HOPS=1`. |
| `migrate` | Runs `alembic upgrade head` once; the replicas start only after it succeeds. |
| `db` | Postgres 17 with a named volume. Sessions, rate-limit counters and one-time OAuth state live here, so the replicas share them. |

To add TLS, mount a certificate directory into the `lb` service and switch the commented
`bind` line in `deploy/haproxy.cfg`. Set `GOOGLE_REDIRECT_URI` to the public address. To
scale, add `app4` to `docker-compose.yml` and a matching `server` line to the config.

Limits that remain are in [KNOWN_ISSUES.md](KNOWN_ISSUES.md), §10 and §11 in particular.

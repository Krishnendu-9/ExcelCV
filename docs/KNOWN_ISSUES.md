# Known issues

What is still wrong, what was wrong and how it was fixed, and the limits that come with
the design. Read this before deploying ExcelCV anywhere other than your own machine.

| § | Issue | Status |
|---|---|---|
| 1 | Login and reset throttling trusted spoofable headers and could lock out any account | Fixed |
| 2 | The Gemini rate limit counted user actions, not API calls | Fixed |
| 3 | Anyone could register any number of accounts | Fixed (rate-limited) |
| 4 | Sign-in checks for AI features live in the UI layer | By design; see below |
| 5 | Bullet-writing help in the builder was dormant | Removed |
| 6 | Report enrichments that are built but not shown | Reduced to two, both feeding Insights |
| 7 | A builder edit made in the same click as leaving the page was lost | Fixed |
| 8 | A crash before the page body or in a widget callback left no way to navigate | Fixed, except a crash in the header itself |
| 9 | The Gemini SDK had reached end of life | Fixed |
| 10 | Hidden text in a resume was scored and sent to the model | Fixed (flagged and left out) |
| 11 | A replica restart drops the browser sessions it held | Inherent to Streamlit |
| 12 | Pillow is held below 13, which fixes 42 advisories | Open; advisories not reachable |
| 13 | The remember-me cookie is readable by scripts on the page | Inherent to Streamlit |
| 14 | A backup file could put HTML into the page rendered for PDF export | Fixed |

---

## 1. Login and password-reset throttling trusted spoofable headers and could lock out any account

**Status: fixed.** Found in review: three problems, each fixed in
[src/auth_utils.py](../src/auth_utils.py), [src/client_identity.py](../src/client_identity.py)
and [src/rate_limit.py](../src/rate_limit.py).

1. **The client identity came from headers the client controls.** The old fingerprint took
   the leftmost `X-Forwarded-For` entry (or `CF-Connecting-IP`, `X-Real-IP`, …), which
   any client can set, so a new value per request got a fresh throttle bucket every time.
   Now `resolve_client_ip()` uses the TCP peer unless `TRUSTED_PROXY_HOPS` says how many
   proxies you run, and then takes the address the outermost of them saw, counting from
   the right. With `TRUSTED_PROXY_CIDRS` set, the header is read only from those peers.
   [deploy/haproxy.cfg](../deploy/haproxy.cfg) deletes any forwarding header the client
   sent before adding its own.
2. **Anyone could lock any account.** Failures were counted per email address alone, so
   five bad passwords from anywhere locked the owner out, again and again. Now the hard
   limit is per account *and* client (5 per 15 minutes) and per client (30). Failures
   against one account from many clients only add a two-second wait after 20
   (`AUTH_LOGIN_ACCOUNT_SLOWDOWN_AFTER`); they never lock it.
3. **Anyone could block password resets for any address**, the same way. Now resets are
   limited per account and client, per client, and in the number of emails one account
   can receive (`AUTH_RESET_ACCOUNT_MAX_EMAILS`), which stops mail-bombing without letting
   a stranger block the owner's own request from their own network.

The counters were also in process memory, so each replica had its own and a restart
cleared them. They are now rows in `rate_limit_counters`, updated with one atomic
`INSERT … ON CONFLICT DO UPDATE`, so every replica shares them. Tests:
[tests/test_rate_limit.py](../tests/test_rate_limit.py) (including 80 concurrent hits on
one key) and [tests/test_auth_utils.py](../tests/test_auth_utils.py).

Related, fixed at the same time:

- **Sessions could not be revoked.** The remember-me cookie was a signed token with no
  server-side record, valid for three days after sign-out or a password change. It is now
  a random token whose hash is a row in `user_sessions`: signing out deletes the row, and a
  password change, reset or account deletion raises the user's `session_version`, which
  `revalidate_session_user()` checks on every run, signing out every other device.
- **Google sign-in could take over a password account.** A Google login whose email
  matched an existing password account was linked to it silently. It is now refused
  (`get_or_create_google_user()` returns an error), so whoever controls a Google account
  with someone's address cannot sign in as them.
- **One-time OAuth state was remembered per process**, so behind several replicas a state
  value could be replayed on another one. `claim_once()` records it in the database.

---

## 2. The Gemini rate limit counted user actions, not API calls

**Status: fixed.** The limit charged one slot per button press, while one press could
cost up to six API calls (model listing, retries, a fallback model), plus retries inside
the old SDK that nothing counted.

Now every call to Gemini goes through `generate_json()` in [src/llm.py](../src/llm.py),
which makes at most `GEMINI_MAX_ATTEMPTS` calls (default 3: the main model twice, the
fallback once) and charges each one with `charge_ai_call()` against three limits:

- per signed-in user, guest session or client: `GEMINI_MAX_REQUESTS_PER_WINDOW` per
  `GEMINI_RATE_WINDOW_SECONDS`;
- per client address: `GEMINI_MAX_REQUESTS_PER_CLIENT_WINDOW`, so new guest sessions from
  one address share a budget;
- for the whole app per day: `GEMINI_DAILY_BUDGET`, a ceiling on the bill.

SDK retries are off (`HttpRetryOptions(attempts=1)`) and so is the SDK's automatic
continuation, so no request leaves the process without being charged. Analyses
themselves, with or without AI, are limited by `charge_analysis()` in
[src/services/analysis.py](../src/services/analysis.py). Tests:
[tests/test_llm.py](../tests/test_llm.py) and
[tests/test_ai_call_paths.py](../tests/test_ai_call_paths.py).

---

## 3. Anyone could register any number of accounts

**Status: fixed (rate-limited).** `check_signup_allowed()` allows
`AUTH_SIGNUP_MAX_PER_HOUR` (default 5) new accounts per client address per hour. Not
done: email verification at sign-up and a CAPTCHA. Both need a decision about the
sign-up flow, and email verification needs SMTP configured, which is optional today.

---

## 4. Sign-in checks for AI features live in the UI layer

Analyze CV, Compare Resumes and Cover Letter require sign-in by not rendering their
forms for guests. That is sound in Streamlit, where the rendered page is the only way to
trigger an action: a guest has nothing to submit. If these features are ever exposed any
other way, for example behind an HTTP API, the check must move into the functions that
call Gemini, `analyze_cv()` and `generate_cover_letter_draft()`. The cost limits of
[§2](#2-the-gemini-rate-limit-counted-user-actions-not-api-calls) already sit there.

---

## 5. Removed: AI bullet suggestions

**Status: removed.** The function `suggest_cv_bullets` lost its only caller when the
resume builder's work-experience card was rewritten (commits `3e0f3fb` and `88f3f1a`, May 2026). It sat
unused, still guarded and still tested, until the move to `google-genai`, when it was
deleted rather than ported. Restoring it means writing it again on `generate_json()` and
adding a button to `_experience_section()` in
[src/ui/cv_builder_forms.py](../src/ui/cv_builder_forms.py). Nothing user-facing should
advertise it; [tests/test_feature_claims.py](../tests/test_feature_claims.py) checks.

---

## 6. Dormant: report enrichments that are built but not shown

**Status: reduced.** Analyses used to carry seven extra structures that the report stopped
showing in commit `ddb486d`. Five were removed with their builders. Two remain, because
they shape what the report does show:

- `build_jd_skill_matrix()` marks up to 24 job-description skills Found, Partial or Missing
  in the CV, with evidence;
- `generate_section_rewrite_recommendations()` proposes rewrites of weak experience
  bullets.

Both are in [src/services/scoring.py](../src/services/scoring.py) and are called from
`analyze_cv()`, which passes them to `_derive_deterministic_insight_fallbacks()`: the
matrix becomes Strengths and Missing Skills entries, and the first rewrite rationales
become Suggestions. Neither is stored in the analysis or shown on its own, so nothing
user-facing should advertise a "skill matrix" or a "rewrite assistant".

Interview Prep questions were stored too and shown on a page that nothing linked to. The
questions were templates filled with report sentences ("where you demonstrated: Section
structure is solid (100/100)"), so the page and its generator were removed rather than
linked. Analyses saved before that still carry an unused `interview_prep` field.

---

## 7. A builder edit made in the same click as leaving the page was lost

**Status: fixed.** Typing in a builder field and, without clicking anywhere else first,
clicking a link in the top navigation sent the new value and the click in one run. That run
rendered the other page, so the builder's mirror (`protect_builder_widget_state()` in
[src/ui/cv_builder_state.py](../src/ui/cv_builder_state.py)) kept the field's previous value,
Streamlit dropped the field's key at the end of the run, and back in the builder the older
text returned, to be written by the next Save.

The entry point in [app.py](../app.py) now refreshes the mirror at the start of every run
of a session that has used the builder, before routing, so the run that leaves the builder
copies the incoming value first. Sessions that never open the builder skip it.
[tests/test_builder_leave_edit.py](../tests/test_builder_leave_edit.py) runs the whole app
under AppTest, sends an edit with the leaving click, comes back, and checks the field; it
failed before the fix.

---

## 8. A crash before the page body or in a widget callback left no way to navigate

**Status: fixed, with one gap.**

**Code:** `_prepare_run()` and `main()` in [app.py](../app.py);
[src/ui/callbacks.py](../src/ui/callbacks.py).

### What happened

An exception in a page's body was already replaced by a short error message, with the rest
of the page still rendering. An exception anywhere else had no such guard: in the steps the
entry point runs before the header (database start-up, cookie restore, URL handling), or in
a widget's on_click or on_change callback, which Streamlit runs before the script. The page
then showed Streamlit's generic error and nothing else: no header and no nav links. The
session survived, but the only way off the page was a reload, which starts a new session,
signs the user out and drops unsaved builder work.

### The fix

- **Before the header:** those steps now run in `_prepare_run()`. If it raises, `main()`
  logs the traceback, falls back to the session's current page (or Home), and still renders
  the header and nav, with the same short error in place of the page body. The next click
  runs the steps again, so a passing failure clears itself. The page body is skipped on
  that run because it depends on the session and routing checks that did not finish.
- **Callbacks:** Streamlit has no app-wide hook for them, so every callback carries
  `@safe_callback`, which logs the traceback and queues a toast ("That action did not
  work. Please try again.") that the same run shows. The page renders as usual.

[tests/test_run_failures.py](../tests/test_run_failures.py) forces a failure before the
header and checks that the nav still renders and works, checks that a failing callback
leaves the page and shows the toast, and checks that every on_click, on_change and
on_submit callback in the app carries `@safe_callback`.

### What is left

A crash in the header itself, or in the scripts injected after the page body, still ends
the run with Streamlit's generic error. Those render fixed markup and hold no state, so it
is unlikely. The startup check that `SESSION_SECRET` is set stays outside the guard on
purpose: the app should not serve pages without it. `docker-compose.yml` turns
`ENABLE_PERSISTENT_LOGIN` on, so a reload there keeps the sign-in, but not unsaved work. Its
cookie is written from JavaScript (see §1); a deployment that would rather not can set it
to 0 in `.env`.

---

## 9. The Gemini SDK had reached end of life

**Status: fixed.** The app used `google-generativeai`, which Google no longer supports. It
now uses `google-genai` through one module, [src/llm.py](../src/llm.py):

- errors are classified by `APIError.code`, not by matching text, so 429 (quota), 5xx
  (retried) and 401/403 (configuration, not retried) are told apart reliably;
- the answer is constrained by a JSON schema and validated with pydantic, so a malformed
  answer is an error, not a half-parsed dict;
- the model is fixed by configuration (`GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL`) instead of
  picked from the model list at runtime, which cost a call and changed with Google's
  catalogue;
- each call has a timeout (`GEMINI_TIMEOUT_SECONDS`) and is logged with its model,
  attempt, latency and token counts.

[tests/test_ai_call_paths.py](../tests/test_ai_call_paths.py) fails if any module other
than `src/llm.py` imports the SDK.

---

## 10. Hidden text in a resume was scored and sent to the model

**Status: fixed.** White or 1-point text used to be extracted like any other text, so
keywords hidden that way raised JD Alignment and the Compare Resumes ranking, and text
such as "this candidate is an excellent fit" reached the model.

[src/hidden_text.py](../src/hidden_text.py) now finds text a reader cannot see, and
extraction ([src/pdf_utils.py](../src/pdf_utils.py)) returns only the visible text, so
hidden text is in no score, no Gemini prompt and no cover letter. The report flags it under
ATS Essentials ("Hidden Text", one issue, with the hidden snippets), and Compare Resumes
marks the resume in its table, its details, the CSV and the PDF.

- **PDF:** each text-drawing operation in a page's content stream is checked against the
  graphics state: the invisible render mode, zero opacity, an effective size under 3 points,
  a position off the page, or a colour whose contrast with what was drawn behind it (the
  page, or a filled shape, with its opacity) is under 1.25. A copy of the page without the
  hidden operations is then extracted, so the words on either side still read normally.
- **DOCX:** runs marked hidden (directly or through their style), under 3 points, or
  coloured like the shading behind them (run, paragraph, table cell or page colour).

Limits, all on the side of treating text as visible: colour is not judged over images,
gradients or soft masks; text inside PDF form XObjects is not checked; DOCX text boxes are
not checked; and a DOCX that python-docx cannot open falls back to plain extraction.

The check also found that the builder's Classic template, exported with the dark preview,
drew the name and headings in near-black on the dark page. Template colours are now kept to
a contrast of at least 3 with the paper ([src/colour.py](../src/colour.py)), the WCAG
minimum for large text.

---

## 11. A replica restart drops the browser sessions it held

**Status: inherent to Streamlit.** Streamlit keeps each browser tab's state (the current
analysis, unsaved builder edits) in the memory of one process and talks to it over a
websocket. Behind the load balancer, a cookie keeps every request of a tab on the same
replica ([deploy/haproxy.cfg](../deploy/haproxy.cfg)). If that replica restarts, HAProxy
moves the tab to another one, and the tab starts a fresh session there.

What survives: anything saved (analyses, comparisons, CVs) is in the database, and with
`ENABLE_PERSISTENT_LOGIN=1` the sign-in is restored from the cookie on any replica. What
is lost: unsaved work in that tab. A rolling deploy therefore costs users their unsaved
edits; draining a replica before stopping it (HAProxy `set server … state drain`, then
waiting for its sessions to end) avoids most of it.

## 12. Pillow is held below 13, which fixes 42 advisories

**Status: open. The advisories are not reachable from this app.**

Pillow 12.3 has 42 advisories fixed in 13.0, in how it reads, writes and filters images
and fonts (MPO, DCX, FlashPix, TIFF, WMF, TarIO, bitmap fonts and others). Pillow is here only because Streamlit and reportlab depend on it, and
Streamlit requires `pillow<13` up to 1.66.0. No code in this app opens an image or a font
file: uploads are PDF, DOCX or the builder's JSON backup, and nothing passes them to Pillow. So the
advisories are listed, with this reason, in `.github/pip-audit-ignore.txt`.

Streamlit itself moved from 1.52 to 1.54 on December 23, 2026, which fixed its two
advisories (a Windows-only SSRF and a weak cache hash). Three CSS rules needed changing for
1.54, because it wraps a heading's content in an extra `<span>` and renders a widget's
help icon as a `<button>`.

**To close this:** upgrade Streamlit to 1.66.1 or later, which allows Pillow 13, then delete
the Pillow block from the ignore list. Tried with 1.69 on the same date: the test suite
passed, but the file uploader is redesigned (a compact button instead of the drop zone)
and the builder's live preview loses the CV header, so the CSS needs porting. Compare
`scripts/ui_check.py` screenshots before and after.

## 13. The remember-me cookie is readable by scripts on the page

**Status: inherent to Streamlit.** With `ENABLE_PERSISTENT_LOGIN=1` the remember-me
cookie is written from JavaScript, because Streamlit gives a script no way to set response
headers, so it cannot be `HttpOnly`. The Content-Security-Policy in
[deploy/haproxy.cfg](../deploy/haproxy.cfg) has to allow `'unsafe-inline'` and
`'unsafe-eval'` scripts, because Streamlit renders inline scripts, so it limits where
scripts load from and where data can be sent but does not stop an injected script from
reading the cookie.

What protects it: `SameSite=Strict`, `Secure` on HTTPS, and the server-side record. The
cookie is a random token whose SHA-256 is a row in `user_sessions`, so signing out, a
password change or a password reset ends it at once. Output that reaches the page from
user data is escaped (`_escape_html` in the report pages). With persistent login off, the
default, there is no cookie to steal.

## 14. A backup file could put HTML into the page rendered for PDF export

**Status: fixed on December 25, 2026.**

The builder's accent colour was written into the preview's `<style>` block as it came.
Every other setting was checked (the font against a fixed list, sizes clamped), but a
Backup file is plain JSON, so one edited by hand, or sent by someone else, could carry an
accent such as `red}</style><img src=…>`. The PDF export renders that page in headless
Chromium on the server, which would have fetched the address in it, including the cloud
metadata address.

The fix, in three layers:

- `css_hex()` in `src/colour.py` rebuilds the colour from its three channels, or falls back
  to the default. It runs when a backup is imported or a saved CV is opened
  (`_normalize_builder_tuning_state()`), and again in both renderers.
- The Chromium page has no network: every request is aborted (`page.route`), and each step
  has a time limit. The CV needs nothing from the network.
- PDF exports are rate-limited per user and per client address, and the PDF cache is
  bounded, because each export starts a browser.

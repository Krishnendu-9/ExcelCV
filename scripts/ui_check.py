"""Screenshot the app's main pages at three widths in both themes, and check the layout.

Run it against an app that is already running, ideally without a Gemini key so the two
analyses it runs cost nothing:

    py -3 scripts/ui_check.py --url http://localhost:8501

It signs up a throwaway account (``ui-check-<time>@example.com``), analyses and compares
two generated resumes, and visits every page in the top nav. For each page, width and
theme it saves a screenshot of the top of the page under ``--out`` and checks that:

- the page shows no error (Streamlit's exception box or the app's own error message);
- nothing makes the page wider than the window;
- the header fits: its controls stay inside the window, the nav links do not run into
  the user menu, and below 820px the nav row is replaced by the Menu button.

At the narrowest width it also opens the Menu and follows a link from it. It exits with
status 1 if any check failed. The screenshots are for looking at; the checks only catch
breakage, not ugliness. Uses Playwright's Chromium (``playwright install chromium``).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from playwright.sync_api import Page, sync_playwright

WIDTHS = (390, 1024, 1440)
NAV_PAGES = (
    "resume-builder",
    "cover-letter",
    "my-cvs",
    "my-analyses",
    "my-comparisons",
    "settings",
    "resume-tips",
)
JOB_DESCRIPTION = (
    "Senior Backend Engineer. Must have: Python, FastAPI, PostgreSQL, Docker, Kubernetes, "
    "AWS. Nice to have: Airflow, Terraform. 5+ years building APIs and data pipelines."
)
PAGE_ERROR = "Something went wrong while loading this page."

# Measured in the page. Each entry is a problem, or the list is empty.
LAYOUT_JS = (
    """(narrow) => {
  const problems = [];
  const box = e => e.getBoundingClientRect();
  const shown = e => { const r = box(e); return r.width > 0 && r.height > 0; };
  const vw = window.innerWidth;
  for (const el of [document.documentElement, document.querySelector('[data-testid="stMain"]')]) {
    if (el && el.scrollWidth - el.clientWidth > 2) {
      problems.push(`the page is ${el.scrollWidth - el.clientWidth}px wider than the window`);
    }
  }
  if (document.querySelector('[data-testid="stException"]')) problems.push('an exception box');
  if (document.body.innerText.includes(%r)) problems.push('the page error message');
  const right = [...document.querySelectorAll(
    '.site-user-trigger, .site-nav-item-signin, .st-key-theme_toggle_header button, .site-nav-menu-btn'
  )].filter(shown);
  for (const el of right) {
    const r = box(el);
    if (r.left < 0 || r.right > vw + 1) problems.push(`header control off screen: ${el.className}`);
  }
  const links = [...document.querySelectorAll('.site-nav-left .site-nav-item')].filter(shown);
  const menu = [...document.querySelectorAll('.site-nav-menu-btn')].filter(shown);
  if (narrow) {
    if (links.length) problems.push('the nav row shows below 820px');
    if (!menu.length) problems.push('no Menu button below 820px');
  } else {
    if (!links.length) problems.push('no nav links');
    if (menu.length) problems.push('the Menu button shows above 820px');
    const users = [...document.querySelectorAll('.site-user-trigger, .site-nav-item-signin')]
      .filter(shown);
    if (links.length && users.length) {
      const gap = box(users[0]).left - box(links[links.length - 1]).right;
      if (gap < 8) problems.push(`the nav runs into the user menu (gap ${Math.round(gap)}px)`);
    }
    if (new Set(links.map(l => Math.round(box(l).top))).size > 1) {
      problems.push('the nav links wrap onto two rows');
    }
  }
  return problems;
}"""
    % PAGE_ERROR
)


@dataclass
class Report:
    out: Path
    failures: list[str] = field(default_factory=list)
    shots: int = 0

    def check(self, page: Page, name: str, theme: str) -> None:
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(900)
            page.evaluate("() => window.scrollTo(0, 0)")
            shot = self.out / f"{name}_{theme}_{width}.png"
            page.screenshot(path=str(shot))
            self.shots += 1
            for problem in page.evaluate(LAYOUT_JS, width <= 820):
                self.failures.append(f"{shot.name}: {problem}")
        page.set_viewport_size({"width": WIDTHS[-1], "height": 900})
        page.wait_for_timeout(600)


def make_resume(path: Path, name: str, strong: bool) -> None:
    doc = Document()
    doc.add_heading(name, 0)
    doc.add_paragraph(f"{name.lower().replace(' ', '.')}@example.com | +1 555 010 0199")
    doc.add_heading("Summary", 1)
    doc.add_paragraph("Backend engineer building Python APIs." if strong else "Hard worker.")
    doc.add_heading("Experience", 1)
    doc.add_paragraph("Backend Engineer, Example Corp, 2019 - Present")
    bullets = (
        [
            "Built FastAPI services on PostgreSQL serving 40k requests per minute.",
            "Moved 30 services to Docker and Kubernetes on AWS, cutting cost by 35%.",
        ]
        if strong
        else ["Responsible for backend work.", "Helped the team with tasks."]
    )
    for text in bullets:
        doc.add_paragraph(text, style="List Bullet")
    doc.add_heading("Skills", 1)
    doc.add_paragraph("Python, FastAPI, PostgreSQL, Docker, AWS" if strong else "Computers")
    doc.add_heading("Education", 1)
    doc.add_paragraph("B.Sc. Computer Science, Example University, 2016")
    doc.save(str(path))


def nav(page: Page, action: str) -> None:
    page.locator(f"a[data-nav-action='{action}']").first.evaluate("a => a.click()")
    page.wait_for_timeout(3500)


def sign_up(page: Page, url: str) -> None:
    page.goto(f"{url}/?page=auth", wait_until="networkidle")
    page.get_by_role("tab", name="Create Account").click()
    page.get_by_label("Full Name").fill("UI Check")
    page.locator("input[aria-label='Email']").nth(1).fill(
        f"ui-check-{int(time.time())}@example.com"
    )
    page.get_by_label("Password (min. 8 chars)").fill("ui-check-password-42")
    page.get_by_role("button", name="Create Account").click()
    page.get_by_text("Upload resume (PDF or DOCX)").wait_for(timeout=60_000)
    page.wait_for_timeout(5000)  # the sign-up toast


def check_menu(page: Page, report: Report) -> None:
    """At phone width, the Menu opens, lists every nav link, and a link from it works."""
    page.set_viewport_size({"width": WIDTHS[0], "height": 900})
    page.wait_for_timeout(900)
    page.locator(".site-nav-menu-btn").click()
    page.wait_for_timeout(400)
    panel = page.locator(".site-nav-menu-panel")
    count = panel.locator("a[data-nav-action]").count()
    box = panel.bounding_box()
    page.screenshot(path=str(report.out / "menu_open_390.png"))
    report.shots += 1
    if count < 7:
        report.failures.append(f"menu_open_390.png: the Menu lists {count} links, not 7")
    if not box or box["x"] < 0 or box["x"] + box["width"] > WIDTHS[0] + 1:
        report.failures.append("menu_open_390.png: the Menu panel runs off screen")
    panel.get_by_text("Resume Builder", exact=True).click()
    page.wait_for_timeout(4000)
    if page.locator(".site-nav-menu[open]").count():
        report.failures.append("menu: the Menu stayed open after following a link")
    if not page.get_by_label("Full Name").count():
        report.failures.append("menu: its Resume Builder link did not open the builder")
    page.set_viewport_size({"width": WIDTHS[-1], "height": 900})
    page.wait_for_timeout(600)


def run_pass(page: Page, theme: str, files: tuple[Path, Path], report: Report) -> None:
    nav(page, "upload-cv")
    report.check(page, "home", theme)

    page.get_by_label("Job description", exact=True).fill(JOB_DESCRIPTION)
    page.get_by_test_id("stForm").locator("input[type=file]").set_input_files(str(files[0]))
    page.wait_for_timeout(1500)
    page.get_by_role("button", name="Upload & analyze").click()
    page.get_by_text("How this score is calculated").first.wait_for(timeout=300_000)
    page.wait_for_timeout(2500)
    report.check(page, "report", theme)

    nav(page, "compare-anchor")
    page.get_by_label("Job description for comparison").fill(JOB_DESCRIPTION)
    page.locator("input[type=file][multiple]").first.set_input_files([str(f) for f in files])
    page.wait_for_timeout(3000)
    page.get_by_role("button", name="Run comparison").click()
    page.get_by_role("button", name="Download CSV").wait_for(timeout=300_000)
    page.wait_for_timeout(2000)
    report.check(page, "compare", theme)

    for action in NAV_PAGES:
        nav(page, action)
        report.check(page, action, theme)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8501", help="the running app")
    parser.add_argument("--out", default="ui-check", help="folder for the screenshots")
    args = parser.parse_args()
    url = args.url.rstrip("/")
    report = Report(Path(args.out))
    report.out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        files = (Path(tmp) / "strong.docx", Path(tmp) / "weak.docx")
        make_resume(files[0], "Sample Strong", True)
        make_resume(files[1], "Sample Weak", False)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": WIDTHS[-1], "height": 900})
            sign_up(page, url)
            run_pass(page, "light", files, report)
            check_menu(page, report)
            page.locator(".st-key-theme_toggle_header button").click()
            page.wait_for_timeout(3000)
            run_pass(page, "dark", files, report)
            browser.close()

    print(f"{report.shots} screenshots in {report.out}")
    for failure in report.failures:
        print("FAIL", failure)
    print("UI check:", "failed" if report.failures else "passed")
    return 1 if report.failures else 0


if __name__ == "__main__":
    sys.exit(main())

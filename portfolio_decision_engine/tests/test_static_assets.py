"""BUILD_BACKLOG.md ticket 6.11 -- the hand-written stylesheet and its wiring.

Ticket text (`BUILD_BACKLOG.md`, read directly this session, quoted
verbatim): "CSS, ~200 lines. No emoji, no animation, no Bootstrap."
Acceptance criterion, verbatim: "Register is professional, not
consumer."

This file does not judge aesthetics -- that is the reviewer's job, and
ultimately the human's, per this ticket's own coordinator brief. It
proves the *wiring* is real:

1. `web/static/style.css` exists and is a genuine, structurally valid,
   non-trivial stylesheet -- not an empty file or a one-line stub.
2. `api/app.py`'s `StaticFiles` mount is real and actually serves that
   exact file's content over HTTP, at the path every full-page template
   links to.
3. All four full-page templates (`start_run.html`, `run_result.html`,
   `methodology.html`, `about.html`) genuinely link that mounted path in
   their own `<head>` -- the `_*.html` Jinja includes render inside
   `run_result.html` and so do not need, and do not have, their own
   `<link>`.
4. The stylesheet itself contains none of this ticket's named
   exclusions -- no `@keyframes`/`animation:` (decorative animation), no
   CDN/Bootstrap class-prefix reference, no emoji character.
5. None of the six template files this ticket's own diff touched --
   the four full-page templates' own `<head>` sections (each gained a
   `<link>`) plus the two partials that gained a `status--{{ ... }}`
   class hook on an existing status cell, `_failure_detail.html` and
   `_compliance_table.html` (checked full-file) -- gained an emoji
   character as part of that diff.

--- Why not `fastapi.testclient.TestClient` --------------------------------

Same environment gap `test_about_page.py`/`test_methodology_page.py`/
`test_start_run_page.py` already document (Known Item 25): the
installed `starlette.testclient` module cannot be imported in this
environment (`httpx`/`httpx2` are not installed and are not pinned
dependencies). This file reuses the identical raw-ASGI-3 GET helper
those files already established, driving the real, production
`api.app.app` object directly.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

from portfolio_decision_engine.api import app as app_module

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "web" / "templates"
STATIC_CSS_PATH = Path(__file__).resolve().parents[1] / "web" / "static" / "style.css"

# The four full-page templates -- each has its own <head> and must link
# the stylesheet directly (the `_*.html` partials render inside
# run_result.html's own <head> and do not need a second <link>).
FULL_PAGE_TEMPLATES = ("start_run.html", "run_result.html", "methodology.html", "about.html")

EXPECTED_STYLESHEET_HREF = "/static/style.css"


def _get(path: str) -> tuple[int, bytes, list[tuple[bytes, bytes]]]:
    """Send a GET request to `app_module.app` via raw ASGI 3.

    Mirrors `test_about_page.py`'s own `_get` helper, extended to return
    the raw response headers too (needed here to check `content-type`),
    and the raw bytes rather than a decoded/whitespace-normalized string
    (needed here to prove the served body is byte-identical to the real
    file on disk, not merely textually similar).
    """
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }

    request_sent = False

    async def receive() -> MutableMapping[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    messages: list[MutableMapping[str, Any]] = []

    async def send(message: MutableMapping[str, Any]) -> None:
        messages.append(message)

    asyncio.run(app_module.app(scope, receive, send))

    status_code = next(
        message["status"] for message in messages if message["type"] == "http.response.start"
    )
    headers = next(
        message["headers"] for message in messages if message["type"] == "http.response.start"
    )
    body = b"".join(
        message.get("body", b"") for message in messages if message["type"] == "http.response.body"
    )
    return status_code, body, headers


# Broad emoji/pictograph/symbol Unicode ranges -- the same class of
# character research/V1_AUDIT.md §5.7 (read directly this session) names
# as part of V1's consumer-app visual register. Deliberately broad
# (covers the full emoji supplement blocks plus the misc-symbols /
# dingbats / transport blocks V1's own flagged characters, e.g. checkmarks
# and warning signs, come from) so this is a genuine sweep, not a
# narrow list tuned to only the specific characters already checked
# elsewhere in this suite.
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001f300-\U0001faff"  # misc symbols & pictographs, emoticons, transport, supplemental
    "☀-➿"  # misc symbols, dingbats (includes checkmark/cross/star glyphs)
    "⬀-⯿"  # misc symbols and arrows
    "️"  # variation selector-16 (emoji presentation)
    "]"
)


def test_style_css_exists_and_is_a_genuine_structurally_valid_stylesheet() -> None:
    """`web/static/style.css` exists, is substantial, and is brace-balanced (not a stub)."""
    assert STATIC_CSS_PATH.is_file(), f"expected a real file at {STATIC_CSS_PATH}"

    text = STATIC_CSS_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    # "~200 lines" per the ticket's own effort sizing is a signal, not a
    # hard limit -- this asserts the file is a substantial, non-stub
    # stylesheet (at least 120 lines) without pinning an exact count a
    # future ticket could not legitimately adjust.
    assert len(lines) >= 120, f"expected a substantial stylesheet, found only {len(lines)} lines"

    # Strip /* ... */ comments before counting braces/rules, since this
    # file's own header comment prose could otherwise be miscounted.
    without_comments = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)

    assert without_comments.count("{") == without_comments.count("}"), (
        "unbalanced braces -- not syntactically plausible CSS"
    )
    # A genuine, non-trivial stylesheet declares more than a handful of
    # rule blocks.
    assert without_comments.count("{") >= 20

    # Every rule block should contain at least one `property: value;`
    # declaration somewhere in the file -- a crude but real signal this
    # is not merely empty selector blocks.
    assert without_comments.count(":") >= 40
    assert without_comments.count(";") >= 40


def _css_rules_only(text: str) -> str:
    """Strip `/* ... */` comments, returning only the file's actual CSS rules.

    This file's own header comment explains, in prose, exactly which
    V1 defects it avoids -- including the literal words "@keyframes" and
    "Bootstrap" -- so a check for those words must look only at the real
    rule bodies, not at explanatory prose that names the very thing it
    is deliberately avoiding. Mirrors
    `test_style_css_exists_and_is_a_genuine_structurally_valid_stylesheet`'s
    own comment-stripping approach above.
    """
    return re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)


def test_style_css_contains_no_decorative_animation() -> None:
    """No `@keyframes` and no `animation:` declaration in the stylesheet's actual rules.

    research/V1_AUDIT.md §5.7 (read directly this session) names "pulse
    and click animations" as part of the register this ticket must not
    reproduce. A restrained `:hover`/`:focus` state-change is present in
    this stylesheet and is explicitly not what this test forbids -- only
    genuine `@keyframes`/`animation:` usage is checked.
    """
    rules_only = _css_rules_only(STATIC_CSS_PATH.read_text(encoding="utf-8"))

    assert "@keyframes" not in rules_only
    assert "animation:" not in rules_only
    assert "animation-name" not in rules_only


def test_style_css_contains_no_cdn_or_bootstrap_reference() -> None:
    """No Bootstrap class-prefix and no CDN URL in the stylesheet's actual rules."""
    rules_only = _css_rules_only(STATIC_CSS_PATH.read_text(encoding="utf-8")).lower()

    assert "bootstrap" not in rules_only
    assert "cdn." not in rules_only
    assert "http://" not in rules_only
    assert "https://" not in rules_only


def test_style_css_contains_no_emoji_character() -> None:
    """No emoji/pictograph character appears anywhere in the stylesheet's own text."""
    text = STATIC_CSS_PATH.read_text(encoding="utf-8")

    matches = _EMOJI_PATTERN.findall(text)
    assert matches == [], f"unexpected emoji-range character(s) in style.css: {matches!r}"


def test_static_files_mount_serves_the_real_stylesheet_content_with_200() -> None:
    """`GET /static/style.css` returns HTTP 200 with the exact bytes of the real file on disk.

    Drives the real, production `api.app.app` ASGI application directly
    (per this module's own "Why not TestClient" docstring section) --
    proving the `StaticFiles` mount genuinely serves this file over
    HTTP, not merely that the file exists on disk.
    """
    status_code, body, headers = _get(EXPECTED_STYLESHEET_HREF)

    assert status_code == 200

    content_type_values = [value for key, value in headers if key == b"content-type"]
    assert any(b"css" in value for value in content_type_values), (
        f"expected a text/css content-type, got {content_type_values!r}"
    )

    real_bytes = STATIC_CSS_PATH.read_bytes()
    assert body == real_bytes, "served content differs from the real file on disk"


def test_static_files_mount_returns_404_for_an_unknown_static_path() -> None:
    """The mount does not silently serve or fabricate content for a path that does not exist."""
    status_code, _, _ = _get("/static/does-not-exist.css")

    assert status_code == 404


def test_all_four_full_page_templates_link_the_same_mounted_stylesheet_path() -> None:
    """Every full-page template's `<head>` links `/static/style.css` -- the same mounted path."""
    expected_link = f'<link rel="stylesheet" href="{EXPECTED_STYLESHEET_HREF}">'

    for template_name in FULL_PAGE_TEMPLATES:
        template_path = TEMPLATES_DIR / template_name
        assert template_path.is_file(), f"expected template file at {template_path}"

        html = template_path.read_text(encoding="utf-8")
        assert "<head>" in html, f"{template_name} has no <head> to link a stylesheet from"
        assert expected_link in html, (
            f"{template_name} does not contain the expected stylesheet link {expected_link!r}"
        )

        head_start = html.index("<head>")
        head_end = html.index("</head>")
        assert head_start < html.index(expected_link) < head_end, (
            f"{template_name}'s stylesheet link is not inside its own <head> section"
        )


def test_get_requests_to_each_full_page_route_render_the_link_tag_in_the_response_body() -> None:
    """The `<link>` tag is genuinely present in what each route actually returns over HTTP.

    `run_result.html` is rendered only by `POST /runs`/`GET /runs/{id}`
    (both require a real, already-executed run) -- this test therefore
    covers the two full-page GET routes that render standalone
    (`GET /`, `GET /methodology`, `GET /about`), which is sufficient to
    prove the mounted path is genuinely reachable from a real rendered
    response, not merely present in the template source file.
    """
    expected_link = f'<link rel="stylesheet" href="{EXPECTED_STYLESHEET_HREF}">'

    for route in ("/", "/methodology", "/about"):
        status_code, body, _ = _get(route)
        assert status_code == 200
        assert expected_link.encode("utf-8") in body, (
            f"{route} response body missing {expected_link!r}"
        )


def test_none_of_the_full_page_templates_head_sections_gained_an_emoji_character() -> None:
    """The `<head>` section of each full-page template -- the only part of these four files
    this ticket's own diff touched (adding one `<link>` element) -- contains no emoji.

    Scoped to `<head>` rather than the whole file deliberately:
    `about.html`'s `<body>` already, and legitimately, quotes V1's own
    literal "⭐⭐⭐⭐⭐ Expert" self-rating as evidence (ticket 6.10,
    `test_about_page.py`'s own established exemption for that exact
    citation) -- pre-existing content this ticket's diff never touched.
    Scoping this check to `<head>` proves this ticket's own actual
    change (the `<link>` line) introduced no emoji, without re-litigating
    a citation exemption a different, already-reviewed ticket owns.
    """
    for template_name in FULL_PAGE_TEMPLATES:
        template_path = TEMPLATES_DIR / template_name
        html = template_path.read_text(encoding="utf-8")
        head_section = html[html.index("<head>") : html.index("</head>")]

        matches = _EMOJI_PATTERN.findall(head_section)
        assert matches == [], (
            f"unexpected emoji-range character(s) in {template_name}'s <head>: {matches!r}"
        )


def test_neither_touched_partial_gained_an_emoji_character() -> None:
    """`_failure_detail.html`/`_compliance_table.html` -- the two partials this ticket's own
    diff touched (adding a `status--{{ ... }}` class hook to an existing status cell) --
    contain no emoji character anywhere, full file. Neither partial has any pre-existing
    citation-exemption precedent (unlike `about.html`), so a full-file sweep is the
    correct, precise regression check here.
    """
    for template_name in ("_failure_detail.html", "_compliance_table.html"):
        template_path = TEMPLATES_DIR / template_name
        text = template_path.read_text(encoding="utf-8")

        matches = _EMOJI_PATTERN.findall(text)
        assert matches == [], f"unexpected emoji-range character(s) in {template_name}: {matches!r}"


def test_static_dir_constant_points_at_the_real_directory_containing_style_css() -> None:
    """`api/app.py`'s own `STATIC_DIR` constant resolves to the real directory on disk."""
    assert app_module.STATIC_DIR.is_dir()
    assert (app_module.STATIC_DIR / "style.css").resolve() == STATIC_CSS_PATH.resolve()

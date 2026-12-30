"""The look of the Streamlit interface: the Hirelign colours, the brand mark and the step bar.

Pure functions that return HTML/CSS strings, so they can be tested without a browser. Nothing is
loaded from outside (no web font, no script): the page stays usable offline and sends nothing to a
third party. The colours of ``.streamlit/config.toml`` and of ``web/css/app.css`` are the same.
"""

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

LOGO_PATH = (
    "M0 18.5 A18.5 18.5 0 0 1 37 18.5 L37 52 L62 36 L87 52 L87 18.75 A18.75 18.75 0 0 "
    "1 124.5 18.75 L124.5 107.5 A18.5 18.5 0 0 1 106 126 L92.7 126 Q87.6 126 86.2 122 "
    "L73.25 86.07 A16.5 16.5 0 1 0 50.75 86.07 L37.8 122 Q36.4 126 31.3 126 L18.5 126 "
    "A18.5 18.5 0 0 1 0 107.5 Z"
)

STYLE = """
<style>
.block-container { max-width: 1180px; padding-top: 2.2rem; padding-bottom: 4rem; }
.hl-brand { display: flex; align-items: center; gap: .65rem; margin-bottom: .2rem; }
.hl-brand .hl-word { font-size: 1.35rem; font-weight: 300; letter-spacing: .04em; color: #e8eeff; }
.hl-brand .hl-word b { font-weight: 700; color: #6fa4ff; }
.hl-brand .hl-pill { margin-left: .4rem; padding: .15rem .6rem; border-radius: 999px;
  border: 1px solid #2a3170; color: #b3bdf0; font-size: .75rem; letter-spacing: .06em; }
.hl-tagline { color: #b3bdf0; margin: -.3rem 0 1.1rem; }
.hl-steps { display: flex; flex-wrap: wrap; gap: .45rem; margin: .2rem 0 1.2rem !important;
  padding: 0 !important; list-style: none; }
.hl-step { display: flex; align-items: center; gap: .45rem; padding: .35rem .9rem .35rem .4rem;
  border-radius: 999px; border: 1px solid #2a3170; color: #b3bdf0; font-size: .88rem; }
.hl-step .hl-n { display: inline-grid; place-items: center; width: 1.45rem; height: 1.45rem;
  border-radius: 50%; background: #1b2257; font-size: .78rem; font-weight: 700; }
.hl-step.done { border-color: rgba(61, 220, 151, .55); color: #c9f5e3; }
.hl-step.done .hl-n { background: #3ddc97; color: #06102e; }
.hl-step.now { border-color: transparent; color: #06102e; font-weight: 700;
  background: linear-gradient(90deg, #6fa4ff, #a794ff); }
.hl-step.now .hl-n { background: rgba(6, 16, 46, .18); }
.hl-features { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: .9rem; margin: 1rem 0 1.2rem; }
.hl-feature { border: 1px solid #2a3170; border-radius: 1rem; padding: 1rem 1.1rem;
  background: rgba(255, 255, 255, .03); }
.hl-feature h4 { margin: 0 0 .35rem; font-size: 1rem; color: #e8eeff; }
.hl-feature p { margin: 0; color: #b3bdf0; font-size: .9rem; line-height: 1.45; }
.hl-dot { display: inline-block; width: .6rem; height: .6rem; border-radius: 50%;
  margin-right: .35rem; vertical-align: middle; }
/* Main actions: the Hirelign gradient. Red and green stay reserved for the traffic light. */
button[data-testid^="stBaseButton-primary"] { background: linear-gradient(90deg, #6fa4ff, #a794ff);
  border: 0; color: #06102e; font-weight: 700; }
button[data-testid^="stBaseButton-primary"]:hover { filter: brightness(1.08); color: #06102e; }
button[data-testid^="stBaseButton-primary"]:disabled { background: #1b2257; color: #6c76b8; }
button[data-testid^="stBaseButton"] { min-height: 2.6rem; }
/* Destructive actions look destructive and nothing else does. */
.st-key-danger_arm button { border-color: rgba(255, 107, 139, .6); color: #ff8fb1; }
.st-key-danger_arm button:hover { border-color: #ff6b8b; color: #ffb3c6; }
.st-key-danger_confirm button { background: #d1456b; border-color: #d1456b; color: #ffffff;
  font-weight: 700; }
.st-key-danger_confirm button:hover { background: #e0587d; border-color: #e0587d; color: #fff; }
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] { height: 1rem; }
[data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
</style>
"""


def logo_svg(size: int = 30) -> str:
    """The Hirelign mark (the same path as the web app's), as inline SVG markup."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-6 -6 137 138" width="{size}" '
        f'height="{size}"><defs><linearGradient id="g" x1="0" y1="0" x2="125" y2="126" '
        'gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#A8DCFF"/>'
        '<stop offset="0.5" stop-color="#6FA4FF"/><stop offset="1" stop-color="#A794FF"/>'
        f'</linearGradient></defs><path d="{LOGO_PATH}" fill="url(#g)"/></svg>'
    )


def logo_img(size: int = 30) -> str:
    """The mark as an ``<img>`` with a data URL: Streamlit's HTML sanitizer drops inline SVG."""
    data = base64.b64encode(logo_svg(size).encode("utf-8")).decode("ascii")
    return (
        f'<img src="data:image/svg+xml;base64,{data}" width="{size}" height="{size}" '
        'alt="" aria-hidden="true">'
    )


def brand(pill: str | None = None, *, size: int = 30) -> str:
    """The brand line: mark, word mark and an optional small label."""
    label = f'<span class="hl-pill">{escape(pill)}</span>' if pill else ""
    return (
        f'<div class="hl-brand">{logo_img(size)}'
        f'<span class="hl-word">hire<b>lign</b></span>{label}</div>'
    )


@dataclass(frozen=True, slots=True)
class Step:
    """One step of the work, as the step bar shows it."""

    label: str
    done: bool


def steps(items: Sequence[Step]) -> str:
    """The step bar: done steps are ticked, the first open one is the current one."""
    current = next((index for index, item in enumerate(items) if not item.done), None)
    parts = []
    for index, item in enumerate(items):
        state = "done" if item.done else ("now" if index == current else "todo")
        mark = "&#10003;" if item.done else str(index + 1)
        aria = ' aria-current="step"' if state == "now" else ""
        parts.append(
            f'<li class="hl-step {state}"{aria}><span class="hl-n">{mark}</span>'
            f"{escape(item.label)}</li>"
        )
    return f'<ol class="hl-steps" aria-label="Progress">{"".join(parts)}</ol>'


FEATURES = (
    (
        "#6fa4ff",
        "Honest match score",
        "A 0-100 score from your skills and experience, and a "
        "traffic light that tells you whether applying is worth it.",
    ),
    (
        "#a794ff",
        "Tailored, never invented",
        "Your CV is rewritten for the job with your own "
        "facts only. Nothing you did not do is ever added.",
    ),
    (
        "#3ddc97",
        "Your data stays yours",
        "Your CV is read in memory and never stored. You can "
        "delete your account and its logs with two clicks.",
    ),
)


def features() -> str:
    """Three short cards for the sign-in screen."""
    cards = "".join(
        f'<div class="hl-feature"><h4><span class="hl-dot" style="background:{color}"></span>'
        f"{escape(title)}</h4><p>{escape(text)}</p></div>"
        for color, title, text in FEATURES
    )
    return f'<div class="hl-features">{cards}</div>'

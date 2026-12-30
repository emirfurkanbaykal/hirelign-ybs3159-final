"""The page: layout and widgets. What happens on a click is in ``frontend.flow``."""

import logging
import re
from collections.abc import Callable
from typing import Any, TypeVar, cast

import streamlit as st

from frontend import editor, flow, languages, markdown, theme
from frontend.client import BackendClient, BackendError
from frontend.config import FrontendSettings, get_frontend_settings
from frontend.match import Breakdown, MatchResult
from frontend.optimize import OptimizeResult, PositionDiff, compare_cvs
from frontend.traffic import band_for

logger = logging.getLogger("frontend")

PAGE_TITLE = "Hirelign · CV Analyzer"
TAGLINE = "Know before you apply: an honest match score, a tailored CV and a cover letter."
LANGUAGE_NAMES = {
    "auto": "Automatic (the language of the job posting)",
    "tr": "Türkçe",
    "en": "English",
}
TABS_KEY = "main_tabs"
T = TypeVar("T")


def _state() -> flow.State:
    """Streamlit's session state, as the plain mapping ``frontend.flow`` works on."""
    return cast(flow.State, st.session_state)


def _client(settings: FrontendSettings) -> BackendClient:
    return BackendClient(
        settings.backend_url,
        timeout=settings.backend_timeout_seconds,
        optimize_timeout=settings.backend_optimize_timeout_seconds,
    )


def _show_errors(action: Callable[[], T]) -> T | None:
    """Run a backend step. A failure becomes a friendly message, never a stack trace."""
    try:
        return action()
    except BackendError as error:
        st.error(error.user_message)
    except Exception as error:  # the page must never crash on a surprise
        logger.warning("unexpected failure: %s", type(error).__name__)  # the type only
        st.error("Something went wrong. Please try again.")
    return None


def _attempt(action: Callable[[], object]) -> bool:
    """Like ``_show_errors`` for a step whose result is not needed: did it work?"""
    worked = False

    def run() -> None:
        nonlocal worked
        action()
        worked = True

    _show_errors(run)
    return worked


# === sidebar ==========================================================================


def render_sidebar(settings: FrontendSettings, client: BackendClient) -> None:
    state = _state()
    with st.sidebar:
        if settings.sends_over_plain_http_to_a_remote_host:
            st.warning(
                "The backend address uses plain http: your password and CV would travel "
                "unencrypted. Use https."
            )

        if not flow.is_signed_in(state):
            _sign_in_form(client)
        else:
            _account_panel(client)

        st.divider()
        st.subheader("Settings")
        st.selectbox(
            "Language of the results",
            flow.LANGUAGE_CHOICES,
            key=flow.RESULT_LANGUAGE,
            format_func=lambda code: LANGUAGE_NAMES[code],
            help=(
                "The language of the messages, the cover letter and the PDF headings (not of "
                "this page). Automatic follows the language of the job posting."
            ),
        )
        with st.expander("Connection"):
            st.caption(f"Backend: `{settings.backend_url}`")
            st.caption(f"PDF only, up to {settings.frontend_max_upload_mb:g} MB.")

        st.divider()
        st.caption(
            "Your CV is read in memory and passed on to the analysis service. It is never "
            "written to disk, and it is dropped when you sign out."
        )


def _sign_in_form(client: BackendClient) -> None:
    st.subheader("Sign in")
    # No widget keys: the password must not sit in the session state under a name.
    with st.form("sign_in", clear_on_submit=True):
        username = st.text_input("Username", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        submitted = st.form_submit_button(
            "Sign in", type="primary", icon=":material/login:", use_container_width=True
        )
    if submitted and _attempt(lambda: flow.sign_in(_state(), client, username, password)):
        st.rerun()


def _account_panel(client: BackendClient) -> None:
    state = _state()
    st.success("Signed in")
    if flow.consent(state) is None:
        _show_errors(lambda: flow.refresh_consent(state, client))
    info = flow.consent(state)
    if info is None:
        st.warning("Could not check the privacy policy. Press Try again on the main screen.")
    elif info.consent_required:
        st.caption(f"Privacy policy {info.active_policy_version}: not accepted yet.")
    else:
        st.caption(f"Privacy policy {info.active_policy_version} accepted.")
    if st.button("Sign out and clear my data", icon=":material/logout:", use_container_width=True):
        flow.sign_out(state)
        st.rerun()
    _privacy_panel(client)


def _privacy_panel(client: BackendClient) -> None:
    """Privacy & Data: what is kept, and the deletion, which takes two separate clicks.

    It is there for any signed-in account, also one that has not accepted the policy yet: the
    right to be forgotten does not wait for a consent.
    """
    state = _state()
    st.divider()
    st.subheader("Privacy & Data")
    with st.expander("What happens to my data"):
        st.markdown(markdown_points(DATA_POINTS))
    if not flow.delete_armed(state):
        with st.container(key="danger_arm"):
            if st.button(
                "Delete My Account & Data", icon=":material/delete:", use_container_width=True
            ):
                flow.arm_delete(state)
                st.rerun()
        return
    st.error(
        "**Are you sure?** Your account, your API keys and your usage logs will be permanently "
        "deleted. This cannot be undone.",
        icon=":material/warning:",
    )
    # Red and filled: the one button on the page that destroys something looks like it.
    with st.container(key="danger_confirm"):
        confirmed = st.button(
            "Yes, permanently delete everything",
            icon=":material/delete_forever:",
            use_container_width=True,
        )
    # A failure disarms too (``delete_account`` does it before it asks): a new attempt needs both
    # clicks again.
    if confirmed and _attempt(lambda: flow.delete_account(state, client)):
        st.rerun()  # the session is empty now: back to the sign-in screen
    if st.button("Cancel", use_container_width=True):
        flow.cancel_delete(state)
        st.rerun()


# === the gate: sign in, then agree ===================================================

DATA_POINTS = (
    "Your CV is read **in memory**. It is never written to a disk, here or on the server.",
    "The text of your CV and of the job posting is sent to the AI service that analyses it, "
    "for that analysis only. Nothing of it is kept by this application.",
    "That AI service is OpenAI, in the **United States**: this is a transfer of your data "
    "abroad, and it needs your separate consent below.",
    "The server keeps only what an analysis cost (the time, the amount of text processed, "
    "whether it worked) for your account: never the text of a CV, a posting or an answer.",
    "You can delete your account and its logs at any time, in the sidebar (Privacy & Data).",
    "This follows the KVKK and the GDPR: you decide, and you can take it back.",
)


def markdown_points(points: tuple[str, ...]) -> str:
    return "\n".join(f"- {point}" for point in points)


def _closed_gate(closed: str, client: BackendClient) -> None:
    state = _state()
    if closed == flow.GATE_SIGN_IN:
        if flow.take_deleted_notice(state):
            st.success("Your account and its data were deleted. Nothing of yours is kept.")
        if flow.parsed_cv(state) is not None:
            st.warning(
                "Your session has ended. Sign in again from the sidebar to carry on: the CV you "
                "were working on is kept until you sign out."
            )
        st.html(theme.features())
        st.info(
            "Sign in from the sidebar to start. Before you can upload a CV you will be asked to "
            "accept the privacy policy.",
            icon=":material/login:",
        )
        with st.expander("How your data is handled"):
            st.markdown(markdown_points(DATA_POINTS))
    elif closed == flow.GATE_UNKNOWN:
        st.warning(
            "We could not check where your account stands on the privacy policy, so nothing is "
            "unlocked."
        )
        if st.button("Try again", icon=":material/refresh:"):
            _show_errors(lambda: flow.refresh_consent(state, client))
            st.rerun()
    else:
        _consent_screen(client)


def _consent_screen(client: BackendClient) -> None:
    state = _state()
    info = flow.consent(state)
    if info is None:  # not reachable through the gate; fail closed all the same
        return
    with st.container(border=True):
        st.subheader("Before you start: privacy and your data")
        st.write(
            f"Version **{info.active_policy_version}** of the Privacy Policy and Terms of Service "
            "is in force. Please read how your data is handled, then agree to continue."
        )
        st.markdown(markdown_points(DATA_POINTS))
        agreed = st.checkbox(
            f"I agree to version {info.active_policy_version} of the Privacy Policy and Terms",
            key=f"accept_policy_box_{state[flow.UPLOADER_GENERATION]}",
        )
        abroad = st.checkbox(
            "I agree that my CV and the job posting are sent to OpenAI in the United States "
            "for the analysis (transfer abroad)",
            key=f"accept_abroad_box_{state[flow.UPLOADER_GENERATION]}",
        )
        accepted = st.button(
            "Accept and continue",
            type="primary",
            icon=":material/check_circle:",
            disabled=not (agreed and abroad),
        )
    if accepted and _attempt(
        lambda: flow.accept_policy(
            state, client, explicit_consent=agreed, abroad_transfer=abroad
        )
    ):
        st.rerun()


# === main area ========================================================================


def render_main(settings: FrontendSettings, client: BackendClient) -> None:
    state = _state()
    closed = flow.gate(state)
    st.html(theme.brand("MVP", size=34))
    st.title("CV Analyzer")
    st.html(f'<p class="hl-tagline">{TAGLINE}</p>')
    st.html(theme.steps(progress(state, signed_in=closed == flow.GATE_OPEN)))
    if closed != flow.GATE_OPEN:
        _closed_gate(closed, client)
        st.stop()  # nothing below is drawn: no file chooser, no tab, no call to the API
    labels = [flow.TAB_UPLOAD, flow.TAB_REVIEW, flow.TAB_MATCH, flow.TAB_RESULTS]
    destination = state.get(flow.GOTO_TAB)
    state[flow.GOTO_TAB] = None
    if destination in labels:  # "Confirm & Continue": the tab is chosen before the tabs are drawn
        st.session_state[TABS_KEY] = destination
    upload_tab, review_tab, match_tab, results_tab = st.tabs(
        labels, key=TABS_KEY, on_change="rerun"
    )
    with upload_tab:
        _upload_tab(settings, client)
    with review_tab:
        editor.render_editor()
    with match_tab:
        _match_tab(settings, client)
    with results_tab:
        _results_tab(client)


def progress(state: flow.State, *, signed_in: bool) -> list[theme.Step]:
    """The steps of the work and which of them are done, for the step bar."""
    cv = flow.parsed_cv(state)
    return [
        theme.Step("Sign in", signed_in),
        theme.Step("Upload your CV", signed_in and cv is not None),
        theme.Step("Review it", signed_in and cv is not None and flow.cv_reviewed(state)),
        theme.Step("Match a job", signed_in and flow.match_results(state) is not None),
        theme.Step("Tailor and download", signed_in and flow.optimized(state) is not None),
    ]


def _upload_tab(settings: FrontendSettings, client: BackendClient) -> None:
    state = _state()
    chosen = st.file_uploader(
        "Drag and drop your CV here",
        type=["pdf"],
        accept_multiple_files=False,
        key=f"cv_uploader_{state[flow.UPLOADER_GENERATION]}",
        help=f"PDF, up to {settings.frontend_max_upload_mb:g} MB.",
    )
    if chosen is None:
        flow.drop_upload(state)
    else:
        try:
            flow.store_upload(state, chosen.name, chosen.getvalue(), settings.max_upload_bytes)
        except flow.UploadRejected as rejected:
            flow.drop_upload(state)
            st.error(str(rejected))

    upload = flow.current_upload(state)
    if upload is not None:
        st.caption(f"Ready: **{upload.name}** ({upload.size / 1024:.0f} KB)")

    if st.button(
        "Parse CV",
        type="primary",
        icon=":material/document_scanner:",
        disabled=not flow.can_parse(state),
    ):
        with st.spinner("Reading your CV. This can take a minute..."):
            cv = _show_errors(lambda: flow.parse_upload(state, client))
        if cv is not None:
            st.success("Your CV was parsed. Check it in the Review and edit tab.")

    _result_preview()


# === job match ========================================================================


def _match_tab(settings: FrontendSettings, client: BackendClient) -> None:
    state = _state()
    has_cv = flow.parsed_cv(state) is not None
    pending = flow.analysis_pending(state)

    if not has_cv:
        st.info("Parse your CV first (Upload and parse tab). Then paste the job description here.")
    elif not flow.cv_reviewed(state):
        st.info(
            "You have not confirmed your CV yet. Check it in the Review and edit tab: a mistake "
            "in it becomes a mistake in the result."
        )
    text = st.text_area(
        "Paste the job description",
        key=f"job_text_{state[flow.UPLOADER_GENERATION]}",
        height=260,
        max_chars=settings.frontend_max_job_text_chars,
        placeholder="Paste the whole job posting here: the title, the duties and the requirements.",
        disabled=not has_cv or pending,
    )
    st.caption(f"{len(text):,} / {settings.frontend_max_job_text_chars:,} characters")
    flow.note_job_language(state, text)
    language = flow.result_language(state)

    ready = flow.can_analyze(
        state,
        text,
        min_chars=settings.frontend_min_job_text_chars,
        max_chars=settings.frontend_max_job_text_chars,
    )
    # While an analysis runs the button is disabled: a second click cannot start a second call.
    if st.button("Analyze Match", type="primary", icon=":material/insights:", disabled=not ready):
        flow.request_analysis(state)
        st.rerun()
    if pending:
        with st.spinner("Comparing your CV with the job. This can take a minute..."):
            flow.run_analysis(
                state,
                client,
                text,
                language=language,
                min_chars=settings.frontend_min_job_text_chars,
                max_chars=settings.frontend_max_job_text_chars,
            )
        st.rerun()  # shows the outcome and enables the button again

    error = flow.match_error(state)
    if error:
        st.error(error)
    result = flow.match_results(state)
    if result is not None:
        if not flow.match_is_current(state, text, language):
            st.info(
                "This result is for an earlier CV, job text or language. "
                "Press Analyze Match to update it."
            )
        _render_match(result)
        _render_confirmed_note()
        if flow.match_is_current(state, text, language):
            _render_other_requirements()
            _render_missing_skills()
        if result.optimization_allowed:
            st.divider()
            if st.button("Continue to Results", type="primary", icon=":material/arrow_forward:"):
                state[flow.GOTO_TAB] = flow.TAB_RESULTS
                st.rerun()


def _render_match(result: MatchResult) -> None:
    band = band_for(result.color_code, result.score)
    st.divider()
    score_col, facts_col = st.columns([1, 3])
    with score_col:
        st.metric("Match score", f"{result.score} / 100")
        st.badge(band.label, icon=band.icon, color=band.badge_color)
    with facts_col:
        _facts(result.breakdown)

    message = markdown.escape(result.user_message, limit=500)
    if band.code == "GREEN":
        st.success(message, icon=band.icon)
    elif band.code == "YELLOW":
        st.warning(message, icon=band.icon)
    else:
        st.error(message, icon=band.icon)
    st.caption(band.next_step)
    st.write(markdown.escape(result.rationale, limit=1000))

    st.subheader("What is missing")
    missing, improvable = st.columns(2)
    with missing:
        if result.missing_critical_skills:
            st.error(
                "**Missing critical skills**\n\n"
                + markdown.bullets(list(result.missing_critical_skills)),
                icon=":material/priority_high:",
            )
        else:
            st.success("No critical skill is missing.")
    with improvable:
        if result.improvable_points:
            st.warning(
                "**Points to improve**\n\n" + markdown.bullets(list(result.improvable_points)),
                icon=":material/trending_up:",
            )
        else:
            st.success("Nothing to improve among the preferred skills.")

    if result.breakdown is not None and result.breakdown.gaps:
        with st.expander("Closest things in your CV"):
            for gap in result.breakdown.gaps:
                kind = "Required" if gap.kind == "mandatory" else "Preferred"
                if gap.type == "language":
                    kind += " language"
                near = (
                    f"closest: {markdown.escape(gap.closest)} ({gap.similarity:.0%} similar)"
                    if gap.closest
                    else "nothing comparable in your CV"
                )
                st.markdown(f"- **{kind}:** {markdown.escape(gap.requirement)}: {near}")


def _render_other_requirements() -> None:
    """Requirements that are not skills, shown as information: they are not part of the score."""
    names = flow.other_requirements(_state())
    if not names:
        return
    st.subheader("Also in the posting (not scored)")
    st.caption("These are not skills, so they are not counted in the score. Check them yourself.")
    st.markdown(markdown.bullets(list(names)))


MAX_OFFERED_SKILLS = 30
MAX_OFFERED_LANGUAGES = 10
CONFIRM_LABEL = "I have this skill"
CONFIRM_LANGUAGE_LABEL = "I have this language"


def _skill_list(names: tuple[str, ...]) -> str:
    return ", ".join(markdown.escape(name, limit=80) for name in names)


def _render_confirmed_note() -> None:
    """Say how many items of the score the person confirmed themselves."""
    cv = flow.parsed_cv(_state())
    skills, spoken = flow.confirmed_skills(cv), flow.confirmed_languages(cv)
    if skills or spoken:
        count = len(skills) + len(spoken)
        noun = "item" if count == 1 else "items"
        st.caption(
            f"This score was calculated with {count} {noun} confirmed by you: "
            f"{_skill_list((*skills, *spoken))}."
        )


LEVEL_PLACEHOLDER = "Choose your level"


def _level_label(level: str) -> str:
    return f"{level} ({languages.LEVEL_HINTS[level]})"


def _render_missing_skills() -> None:
    """What the posting asks for that the CV lacks: skills and spoken languages, to confirm.

    Each skill has a box (``I have this skill``). Each language has a box (``I have this
    language``) and a level picker, A1 to C2, that starts at the level the posting asks for
    (empty if it names none). Nothing is added unless the person ticks a box and presses the
    button; a ticked language needs a level. Skills go into the skills list and languages into the
    Languages section, marked as confirmed by the person, and the job is analyzed again. Nothing
    is written about them in the summary, the experience or the projects. Other requirements
    (a degree, a portfolio) have no box.
    """
    state = _state()
    offered = flow.missing_skills(state)[:MAX_OFFERED_SKILLS]
    offered_languages = flow.missing_languages(state)[:MAX_OFFERED_LANGUAGES]
    if not offered and not offered_languages:
        return
    st.subheader("Skills and languages the posting asks for that are not in your CV")
    st.caption(
        "Tick only what you really have. A ticked skill is added to your skills list and a "
        "ticked language, with the level you choose, to your languages. Both are marked as "
        "confirmed by you, and the score is calculated again. Nothing is written about them in "
        "your summary, your experience or your projects."
    )
    generation = flow.edit_generation(state)
    ticked: list[str] = []
    ticked_languages: dict[str, str | None] = {}
    with st.form(f"confirm_skills_{generation}", border=False):
        for position, gap in enumerate(offered):
            name_col, box_col = st.columns([3, 1], vertical_alignment="center")
            kind = "Required" if gap.kind == "mandatory" else "Preferred"
            near = f" (closest in your CV: {markdown.escape(gap.closest)})" if gap.closest else ""
            name_col.markdown(f"**{kind}:** {markdown.escape(gap.requirement)}{near}")
            if box_col.checkbox(CONFIRM_LABEL, key=f"confirm_skill_{generation}_{position}"):
                ticked.append(gap.requirement)
        for position, offer in enumerate(offered_languages):
            name_col, level_col, box_col = st.columns([3, 2, 1], vertical_alignment="center")
            kind = "Required" if offer.kind == "mandatory" else "Preferred"
            near = f" (in your CV: {markdown.escape(offer.closest)})" if offer.closest else ""
            name_col.markdown(f"**{kind} language:** {markdown.escape(offer.name)}{near}")
            level = level_col.selectbox(
                f"Your level in {offer.name}",
                list(languages.LEVELS),
                index=languages.LEVELS.index(offer.level) if offer.level else None,
                format_func=_level_label,
                placeholder=LEVEL_PLACEHOLDER,
                key=f"language_level_{generation}_{position}",
                label_visibility="collapsed",
            )
            if box_col.checkbox(
                CONFIRM_LANGUAGE_LABEL, key=f"confirm_language_{generation}_{position}"
            ):
                ticked_languages[offer.name] = level
        pressed = st.form_submit_button(
            "Add the ticked items and update the score", icon=":material/add_task:"
        )
    if not pressed:
        return
    if not ticked and not ticked_languages:
        st.warning("Tick at least one item you really have.")
        return
    without_level = [name for name, level in ticked_languages.items() if level is None]
    if without_level:
        st.warning(
            "Choose your level for "
            + ", ".join(markdown.escape(name, limit=60) for name in without_level)
            + ": a language is only added with the level you choose."
        )
        return
    added = flow.confirm_skills(state, ticked) if ticked else 0
    added += flow.confirm_languages(state, ticked_languages) if ticked_languages else 0
    if added:
        flow.request_analysis(state)
        st.rerun()  # the analysis runs again with the confirmed items in the CV


def _facts(breakdown: Breakdown | None) -> None:
    if breakdown is None:
        return
    first, second, third = st.columns(3)
    first.metric("Required skills met", f"{breakdown.mandatory_met} of {breakdown.mandatory_total}")
    second.metric(
        "Preferred skills met", f"{breakdown.preferred_met} of {breakdown.preferred_total}"
    )
    experience = breakdown.experience
    if experience is None or experience.required_years is None:
        third.metric("Experience", "no minimum")
    elif not experience.verified or experience.found_years is None:
        third.metric(
            "Experience",
            f"{experience.required_years}+ years",
            "not checked",
            delta_color="off",
            delta_arrow="off",
        )
    else:
        third.metric(
            "Experience",
            f"{experience.found_years:.1f} of {experience.required_years} years",
        )


# === results ==========================================================================

SPINNER_TEXT = "Optimizing CV & Generating Cover Letter... This may take a minute."


def _results_tab(client: BackendClient) -> None:
    state = _state()
    match = flow.match_results(state)
    if flow.parsed_cv(state) is None or match is None:
        st.info("Analyze a job first (Job match tab). Then you can optimize your CV here.")
        return
    if not match.optimization_allowed:
        st.error(
            "Your CV is too far from this job to be optimized: a rewrite cannot honestly close "
            "the gap. " + markdown.escape(match.user_message, limit=500)
        )
        return

    pending = flow.optimizing(state)
    name_col, button_col = st.columns([3, 1], vertical_alignment="bottom")
    name_col.text_input(
        "Company name (optional, used in the cover letter)",
        key=flow.COMPANY_NAME,
        max_chars=120,
    )
    # While it runs the button is disabled: a second click cannot start a second (costly) call.
    if button_col.button(
        "Optimize My CV",
        type="primary",
        icon=":material/auto_awesome:",
        disabled=not flow.can_optimize(state),
        use_container_width=True,
    ):
        flow.request_optimization(state)
        st.rerun()
    if pending:
        with st.spinner(SPINNER_TEXT):
            flow.run_optimization(state, client)
        st.rerun()  # shows the outcome and enables the button again

    error = flow.optimize_error(state)
    if error:
        st.error(error)
    result = flow.optimized(state)
    if result is not None:
        if not flow.optimization_is_current(state):
            st.info(
                "This result is for an earlier CV, job or company name. "
                "Press Optimize My CV to update it."
            )
        _render_results(result, client)


def _render_results(result: OptimizeResult, client: BackendClient) -> None:
    state = _state()
    st.divider()
    _render_uplift(result)
    _render_confirmed(result)
    original = flow.parsed_cv(state)
    _render_fallback_note(result)
    if result.status == "optimized" and original is not None:
        _render_comparison(original, result.cv)
    _render_letter(result)
    _render_pdf(result, client)


def _render_uplift(result: OptimizeResult) -> None:
    uplift = result.uplift
    if result.status == "fallback":
        st.warning(
            markdown.escape(
                result.warning or "The CV could not be rewritten safely: your original is kept.",
                limit=500,
            )
        )
    elif result.status == "unchanged":
        st.info("Nothing needed rewriting: your CV already says what this job asks for.")
    if uplift is None:
        return
    before, after = st.columns(2)
    before.metric("Score before", f"{uplift.original_score} / 100")
    after.metric("Score after", f"{uplift.optimized_score} / 100", f"{uplift.delta:+d} points")
    st.write(markdown.escape(uplift.message, limit=500))
    if uplift.surfaced_skills:
        st.caption(
            "Skills your own experience already shows, now also in your skills list: "
            + ", ".join(markdown.escape(skill, limit=80) for skill in uplift.surfaced_skills)
        )
    if uplift.stuffing_detected:
        st.warning("Some keywords appear more often than a natural CV would: check the wording.")


def _render_confirmed(result: OptimizeResult) -> None:
    skills, spoken = flow.confirmed_skills(result.cv), flow.confirmed_languages(result.cv)
    if skills or spoken:
        count = len(skills) + len(spoken)
        noun = "item" if count == 1 else "items"
        st.info(
            f"**Confirmed by you:** {_skill_list((*skills, *spoken))}. They are in your skills "
            "list or your languages and in the PDF; no sentence of your CV was written about "
            f"them. The score was calculated with {count} {noun} confirmed by you.",
            icon=":material/verified:",
        )


def _place_label(place: str) -> str:
    """``work_experience[1].bullet_points[0]`` as words: ``Experience 2, bullet 1``."""
    if place == "summary":
        return "Summary"
    numbers = [int(number) + 1 for number in re.findall(r"\[(\d+)\]", place)]
    if place.startswith("work_experience") and len(numbers) == 2:
        return f"Experience {numbers[0]}, bullet {numbers[1]}"
    if place.startswith("work_experience") and len(numbers) == 1:
        return f"Experience {numbers[0]}"
    return place.replace("_", " ").capitalize()


def _render_fallback_note(result: OptimizeResult) -> None:
    if result.fallback_items:
        noun = "item" if result.fallback_items == 1 else "items"
        st.caption(
            f"{result.fallback_items} {noun} could not be rewritten safely and "
            "stayed exactly as in your original."
        )
        if result.fallback_where:
            st.caption(
                "Back to the original: " + "; ".join(_place_label(p) for p in result.fallback_where)
            )


def _text_or_points(text: str | None) -> str:
    """A text for one column: one line as it is, several lines as a list, nothing as (none)."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if len(lines) > 1:
        return markdown.bullets(lines)
    return markdown.escape(lines[0], limit=1000) if lines else "(none)"


def _side_by_side(entry: PositionDiff, *, expanded: bool) -> None:
    title = markdown.escape(entry.title, limit=100)
    with st.expander(title, expanded=expanded):
        if entry.detail:
            st.caption(markdown.escape(entry.detail, limit=150))
        if not entry.changed:
            st.caption("No change here.")
            return
        left, right = st.columns(2)
        left.markdown("**Before**")
        left.markdown(markdown.bullets(list(entry.before)) if entry.before else "(none)")
        right.markdown("**After**")
        right.markdown(markdown.bullets(list(entry.after)) if entry.after else "(none)")


def _entries_block(heading: str, entries: tuple[PositionDiff, ...]) -> None:
    if not entries:
        return
    st.markdown(f"**{heading}**")
    for number, entry in enumerate(entries, start=1):
        numbered = PositionDiff(f"{number}. {entry.title}", entry.before, entry.after, entry.detail)
        _side_by_side(numbered, expanded=entry.changed and number <= 2)


def _render_comparison(original: dict[str, Any], optimized: dict[str, Any]) -> None:
    comparison = compare_cvs(original, optimized)
    st.subheader("Before and after")
    st.caption(
        "Left: your CV as you confirmed it. Right: the tailored version. Facts are not added."
    )
    if comparison.summary_changed:
        with st.expander("Professional summary", expanded=True):
            left, right = st.columns(2)
            left.markdown("**Before**")
            left.markdown(_text_or_points(comparison.summary_before))
            right.markdown("**After**")
            right.markdown(_text_or_points(comparison.summary_after))
    _entries_block("Experience", comparison.positions)
    _entries_block("Projects", comparison.projects)
    _entries_block("Leadership and volunteering", comparison.leadership)
    if comparison.skills_changed:
        with st.expander("Skills", expanded=True):
            left, right = st.columns(2)
            left.markdown("**Before**")
            left.markdown(markdown.bullets(list(comparison.skills_before)) or "(none)")
            right.markdown("**After**")
            right.markdown(markdown.bullets(list(comparison.skills_after)) or "(none)")
    if comparison.references:
        st.caption(
            f"References ({comparison.references}): printed exactly as you wrote them, "
            "never rewritten."
        )
    if not comparison.anything_changed:
        st.caption("The wording of your CV is unchanged.")


def _render_letter(result: OptimizeResult) -> None:
    st.subheader("Cover letter")
    letter = result.letter
    if letter is None or letter.text is None:
        st.info("No cover letter was written this time.")
        if letter is not None and letter.warning:
            st.warning(markdown.escape(letter.warning, limit=500))
        return
    if letter.warning:
        st.warning(markdown.escape(letter.warning, limit=500))
    text = st.text_area(
        "Edit the letter before you use it",
        value=letter.text,
        height=380,
        key=f"letter_{flow.optimize_generation(_state())}",
    )
    st.download_button(
        "Download cover letter (.txt)",
        data=text.encode("utf-8"),
        file_name="cover_letter.txt",
        mime="text/plain",
        icon=":material/download:",
        on_click="ignore",
    )


def _render_pdf(result: OptimizeResult, client: BackendClient) -> None:
    state = _state()
    st.subheader("ATS-friendly PDF")
    if flow.has_references(result.cv):
        st.caption(
            "References: "
            + ("included in" if flow.include_references(state) else "left out of")
            + " the PDF. You can change this in Review and edit."
        )
    if flow.pdf_is_stale(state):
        st.info("Your choices changed since the PDF was prepared. Prepare it again.")
    data = flow.pdf_bytes(state)
    if data is None:
        if st.button("Prepare ATS PDF", type="primary", icon=":material/picture_as_pdf:"):
            with st.spinner("Preparing your PDF..."):
                flow.make_pdf(state, client)
            st.rerun()
        error = flow.pdf_error(state)
        if error:
            st.error(error)
        return
    st.download_button(
        "Download ATS PDF",
        data=data,
        file_name="cv_ats.pdf",
        mime="application/pdf",
        type="primary",
        icon=":material/download:",
        on_click="ignore",
    )


def _result_preview() -> None:
    cv = flow.parsed_cv(_state())
    if cv is not None:
        source = _state().get(flow.PARSED_FROM) or "your CV"
        with st.expander(f"Parsed data from {source}", expanded=False):
            st.json(cv, expanded=2)


def main() -> None:
    st.set_page_config(
        page_title=PAGE_TITLE,
        page_icon=":material/work:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.html(theme.STYLE)
    flow.init_state(_state())
    try:
        settings = get_frontend_settings()
    except ValueError:
        st.error("The web interface is not configured correctly. Check BACKEND_URL in .env.")
        st.stop()
    client = _client(settings)
    render_sidebar(settings, client)
    render_main(settings, client)

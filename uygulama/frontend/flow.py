"""What the page does, apart from how it looks: the session state and the steps that change it.

Streamlit runs the whole script again on every click, so everything that must survive a rerun
lives in ``st.session_state``. This module is the only place that knows its keys. It works on any
mutable mapping, which is what makes it testable without a browser.

Nothing here touches a disk: the uploaded CV is bytes in the state, the parsed CV is a ``dict``.
Both are dropped by ``clear_session``.
"""

import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from frontend import languages as spoken
from frontend.client import BackendClient, BackendError, ConsentInfo
from frontend.cv_edit import ATTESTED, ATTESTED_LANGUAGES, MAX_ENTRIES, MAX_SKILL_CHARS, MAX_SKILLS
from frontend.match import Gap, MatchResult
from frontend.optimize import OptimizeResult

logger = logging.getLogger("frontend")

State = MutableMapping[str, Any]
T = TypeVar("T")

PDF_SIGNATURE = b"%PDF-"

ACCOUNT = "account"
TOKEN = "access_token"
TOKEN_EXPIRES_AT = "access_token_expires_at"
CONSENT = "consent"
UPLOAD = "uploaded_cv"
PARSED_CV = "parsed_cv"
PARSED_FROM = "parsed_cv_source"
UPLOADER_GENERATION = "uploader_generation"
MATCH_RESULTS = "match_results"
MATCH_FOR = "match_for"
MATCH_ERROR = "match_error"
ANALYZING = "analyzing"
RESULT_LANGUAGE = "result_language"
JOB_LANGUAGE = "job_language"  # "tr" or "en": the language the pasted posting is written in
CV_REVIEWED = "cv_reviewed"
EDIT_GENERATION = "cv_edit_generation"
EDIT_FEEDBACK = "cv_edit_feedback"
GOTO_TAB = "goto_tab"
OPTIMIZED = "optimize_result"
OPTIMIZE_FOR = "optimize_for"
OPTIMIZE_ERROR = "optimize_error"
OPTIMIZING = "optimizing"
OPTIMIZE_GENERATION = "optimize_generation"
COMPANY_NAME = "company_name"
PDF_BYTES = "ats_pdf"
PDF_FOR = "ats_pdf_for"
PDF_ERROR = "ats_pdf_error"
INCLUDE_REFERENCES = "include_references"
REFERENCES_BOX = "include_references_box"  # the checkbox itself (see ``ui``)
DELETE_ARMED = "delete_armed"
DELETED_NOTICE = "deleted_notice"
TAB_UPLOAD = "Upload and parse"
TAB_REVIEW = "Review and edit"
TAB_MATCH = "Job match"
TAB_RESULTS = "Results"
DEFAULT_LANGUAGE = "tr"
LANGUAGE_AUTO = "auto"  # the results follow the language of the job posting
LANGUAGES = ("tr", "en")
LANGUAGE_CHOICES = (LANGUAGE_AUTO, *LANGUAGES)

_DEFAULTS: dict[str, Any] = {
    ACCOUNT: None,
    TOKEN: None,
    TOKEN_EXPIRES_AT: 0.0,
    CONSENT: None,
    UPLOAD: None,
    PARSED_CV: None,
    PARSED_FROM: None,
    UPLOADER_GENERATION: 0,
    EDIT_GENERATION: 0,
    MATCH_RESULTS: None,
    MATCH_FOR: None,
    MATCH_ERROR: None,
    JOB_LANGUAGE: None,
    ANALYZING: False,
    CV_REVIEWED: False,
    EDIT_FEEDBACK: None,
    GOTO_TAB: None,
    OPTIMIZED: None,
    OPTIMIZE_FOR: None,
    OPTIMIZE_ERROR: None,
    OPTIMIZING: False,
    OPTIMIZE_GENERATION: 0,
    COMPANY_NAME: "",
    PDF_BYTES: None,
    PDF_FOR: None,
    PDF_ERROR: None,
    INCLUDE_REFERENCES: True,
    REFERENCES_BOX: True,
    DELETE_ARMED: False,
    DELETED_NOTICE: False,
}


class UploadRejected(Exception):
    """The chosen file is not acceptable. The message is safe to show."""


class JobTextRejected(Exception):
    """The pasted job description is not acceptable. The message is safe to show."""


@dataclass(frozen=True)
class UploadedCv:
    """The chosen file, as bytes in memory."""

    name: str
    data: bytes
    fingerprint: str

    @property
    def size(self) -> int:
        return len(self.data)


def init_state(state: State) -> None:
    """Give every key its starting value, once. A rerun never resets what is already there."""
    for key, value in _DEFAULTS.items():
        if key not in state:
            state[key] = value


def validate_upload(name: str, data: bytes, max_bytes: int) -> None:
    """Refuse anything but a non-empty PDF within the size limit. Raises ``UploadRejected``."""
    if not name.lower().endswith(".pdf"):
        raise UploadRejected("Only PDF files are accepted (the name must end in .pdf).")
    if not data:
        raise UploadRejected("The file is empty.")
    if len(data) > max_bytes:
        limit = max_bytes / (1024 * 1024)
        size = len(data) / (1024 * 1024)
        raise UploadRejected(f"The file is {size:.1f} MB; the limit is {limit:g} MB.")
    if not data.startswith(PDF_SIGNATURE):
        raise UploadRejected("This file does not look like a real PDF.")


def store_upload(state: State, name: str, data: bytes, max_bytes: int) -> UploadedCv:
    """Validate the chosen file and keep it in the session. Raises ``UploadRejected``."""
    validate_upload(name, data, max_bytes)
    current = state.get(UPLOAD)
    fingerprint = hashlib.sha256(data).hexdigest()
    if isinstance(current, UploadedCv) and current.fingerprint == fingerprint:
        return current
    upload = UploadedCv(name=name, data=data, fingerprint=fingerprint)
    state[UPLOAD] = upload
    return upload


def drop_upload(state: State) -> None:
    state[UPLOAD] = None


def current_upload(state: State) -> UploadedCv | None:
    value = state.get(UPLOAD)
    return value if isinstance(value, UploadedCv) else None


def parsed_cv(state: State) -> dict[str, Any] | None:
    value = state.get(PARSED_CV)
    return value if isinstance(value, dict) else None


def consent(state: State) -> ConsentInfo | None:
    value = state.get(CONSENT)
    return value if isinstance(value, ConsentInfo) else None


def match_results(state: State) -> MatchResult | None:
    value = state.get(MATCH_RESULTS)
    return value if isinstance(value, MatchResult) else None


def match_error(state: State) -> str | None:
    value = state.get(MATCH_ERROR)
    return value if isinstance(value, str) else None


def edit_generation(state: State) -> int:
    value = state.get(EDIT_GENERATION)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def cv_reviewed(state: State) -> bool:
    """Did the person confirm the CV that is in the session now?"""
    return state.get(CV_REVIEWED) is True


def result_language(state: State) -> str:
    """The language of the messages, the cover letter and the PDF headings: ``tr`` or ``en``.

    A language chosen in the sidebar wins. With *automatic* (the default) it is the language the
    job posting is written in, so an English posting gets an English cover letter; a posting whose
    language cannot be told (too short, mixed) gets the default.
    """
    value = state.get(RESULT_LANGUAGE)
    if value in LANGUAGES:
        return str(value)
    detected = state.get(JOB_LANGUAGE)
    return detected if detected in LANGUAGES else DEFAULT_LANGUAGE


def note_job_language(state: State, job_text: str) -> None:
    """Remember which language the pasted posting is written in (only ``tr``, ``en`` or nothing)."""
    state[JOB_LANGUAGE] = spoken.detect_language(job_text)


def is_signed_in(state: State, *, clock: Callable[[], float] = time.time) -> bool:
    """Signed in with a token that has not run out (an expired one is dropped on the way)."""
    token = state.get(TOKEN)
    if not isinstance(token, str) or not token:
        return False
    if clock() >= float(state.get(TOKEN_EXPIRES_AT) or 0.0):
        end_login(state)
        return False
    return True


def needs_consent(state: State) -> bool:
    """True until the account is known to have accepted the policy in force (fails closed)."""
    info = consent(state)
    return info is None or info.consent_required


GATE_SIGN_IN = "sign_in"
GATE_UNKNOWN = "unknown"
GATE_CONSENT = "consent"
GATE_OPEN = "open"


def gate(state: State, *, clock: Callable[[], float] = time.time) -> str:
    """What the main area may show: nothing but a sign-in, nothing but the consent screen, or all.

    ``GATE_UNKNOWN`` is a signed-in account whose standing on the policy could not be read: the
    gate stays shut (it fails closed), exactly as for an account that has not agreed.
    """
    if not is_signed_in(state, clock=clock):
        return GATE_SIGN_IN
    if consent(state) is None:
        return GATE_UNKNOWN
    return GATE_CONSENT if needs_consent(state) else GATE_OPEN


def can_parse(state: State, *, clock: Callable[[], float] = time.time) -> bool:
    return (
        is_signed_in(state, clock=clock)
        and not needs_consent(state)
        and current_upload(state) is not None
    )


def clear_session(state: State) -> None:
    """Forget everything: the token, the file, the parsed CV. The file chooser is emptied too."""
    generation = int(state.get(UPLOADER_GENERATION) or 0)
    edit_generation = int(state.get(EDIT_GENERATION) or 0)
    optimize_generation = int(state.get(OPTIMIZE_GENERATION) or 0)
    for key, value in _DEFAULTS.items():
        state[key] = value
    state[UPLOADER_GENERATION] = generation + 1
    state[OPTIMIZE_GENERATION] = optimize_generation + 1  # an edited letter never comes back
    state[EDIT_GENERATION] = edit_generation + 1  # the form never shows what was typed before


def sign_out(state: State) -> None:
    clear_session(state)


def end_login(state: State) -> None:
    """The token is no longer good (it ran out, or the backend refused it).

    The file and the parsed CV stay, so the person can sign in again and carry on.
    """
    state[TOKEN] = None
    state[TOKEN_EXPIRES_AT] = 0.0
    state[CONSENT] = None


def sign_in(
    state: State,
    client: BackendClient,
    username: str,
    password: str,
    *,
    clock: Callable[[], float] = time.time,
) -> None:
    """Log in, then look up where the account stands on the privacy policy.

    What another account left in the session (file, parsed CV) is dropped; the same account that
    signs in again after its token ran out keeps its work, and so does a file chosen before the
    first sign-in. Raises ``BackendError``.
    """
    name = username.strip()
    if not name or not password:
        raise BackendError("Enter your username and password.", kind="rejected")
    token = client.login(name, password)
    handle = name.lower()
    previous = state.get(ACCOUNT)
    if previous is not None and previous != handle:
        clear_session(state)  # another account was here: none of its work is shown to this one
    state[ACCOUNT] = handle
    state[TOKEN] = token.access_token
    state[TOKEN_EXPIRES_AT] = clock() + token.expires_in
    state[CONSENT] = None
    refresh_consent(state, client)


def _token(state: State) -> str:
    token = state.get(TOKEN)
    if not isinstance(token, str) or not token:
        raise BackendError("Please sign in first.", kind="unauthorized")
    return token


def refresh_consent(state: State, client: BackendClient) -> ConsentInfo:
    info = _guard_session(state, lambda: client.consent_status(_token(state)))
    state[CONSENT] = info
    return info


def accept_policy(
    state: State, client: BackendClient, *, explicit_consent: bool, abroad_transfer: bool
) -> ConsentInfo:
    """Accept the policy version the backend says is in force, with the boxes as ticked."""
    info = consent(state)
    if info is None:
        info = refresh_consent(state, client)
    version = info.active_policy_version
    updated = _guard_session(
        state,
        lambda: client.accept_policy(
            _token(state),
            version,
            explicit_consent=explicit_consent,
            abroad_transfer=abroad_transfer,
        ),
    )
    state[CONSENT] = updated
    return updated


def parse_upload(state: State, client: BackendClient) -> dict[str, Any]:
    """Send the kept file to the backend and keep the parsed CV. Raises ``BackendError``."""
    upload = current_upload(state)
    if upload is None:
        raise BackendError("Choose a PDF first.", kind="rejected")
    cv = _guard_session(state, lambda: client.parse_cv(_token(state), upload.data))
    state[PARSED_CV] = cv
    state[PARSED_FROM] = upload.name
    state[CV_REVIEWED] = False  # a new reading has not been looked at yet
    state[EDIT_FEEDBACK] = None
    state[EDIT_GENERATION] = edit_generation(state) + 1  # the form starts again from this CV
    forget_optimization(state)
    return cv


def _guard_session(state: State, call: Callable[[], T]) -> T:
    """Run a backend call; when it shows the login or the consent is no longer good, say so in
    the state (and still raise, so the page can tell the person)."""
    try:
        return call()
    except BackendError as error:
        if error.kind == "unauthorized":
            end_login(state)
        elif error.kind in {"consent_required", "policy_mismatch"}:
            state[CONSENT] = None  # unknown again: the page asks the backend and shows the policy
        raise


# === the job posting ==================================================================


def fingerprint(cv: dict[str, Any], job_text: str, language: str) -> str:
    """What an analysis was made from: the same three things give the same fingerprint."""
    canonical = json.dumps([cv, job_text.strip(), language], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_job_text(text: str, *, min_chars: int, max_chars: int) -> str:
    """The posting, trimmed. Raises ``JobTextRejected`` when it is too short or too long."""
    trimmed = text.strip()
    if len("".join(trimmed.split())) < min_chars:
        raise JobTextRejected(
            f"The text is too short to be a job posting (at least {min_chars} characters)."
        )
    if len(trimmed) > max_chars:
        raise JobTextRejected(
            f"The text is longer than the allowed {max_chars:,} characters "
            f"({len(trimmed):,} pasted)."
        )
    return trimmed


def analysis_pending(state: State) -> bool:
    return bool(state.get(ANALYZING))


def can_analyze(
    state: State,
    job_text: str,
    *,
    min_chars: int,
    max_chars: int,
    clock: Callable[[], float] = time.time,
) -> bool:
    """Signed in, policy accepted, a parsed CV, a usable posting, and no analysis running."""
    try:
        validate_job_text(job_text, min_chars=min_chars, max_chars=max_chars)
    except JobTextRejected:
        return False
    return (
        not analysis_pending(state)
        and is_signed_in(state, clock=clock)
        and not needs_consent(state)
        and parsed_cv(state) is not None
    )


def request_analysis(state: State) -> None:
    """The first step of a click: from now on the button is disabled (no second click)."""
    state[MATCH_ERROR] = None
    state[ANALYZING] = True


def run_analysis(
    state: State,
    client: BackendClient,
    job_text: str,
    *,
    language: str,
    min_chars: int,
    max_chars: int,
) -> None:
    """Do the analysis that was requested. It never raises: the outcome is in the state.

    On success the result replaces the earlier one; on failure the earlier result stays and
    ``match_error`` holds a message to show. The CV, the file and the parsed data are only read.
    """
    try:
        cv = parsed_cv(state)
        if cv is None:
            raise BackendError("Parse your CV first.", kind="rejected")
        text = validate_job_text(job_text, min_chars=min_chars, max_chars=max_chars)
        result = _guard_session(
            state, lambda: client.analyze_match(_token(state), cv, text, language)
        )
        state[MATCH_RESULTS] = result
        state[MATCH_FOR] = fingerprint(cv, text, language)
        state[MATCH_ERROR] = None
    except (BackendError, JobTextRejected) as error:
        state[MATCH_ERROR] = error.user_message if isinstance(error, BackendError) else str(error)
    except Exception as error:  # the page must not crash on a surprise
        logger.warning("unexpected failure: %s", type(error).__name__)  # the type only
        state[MATCH_ERROR] = "Something went wrong. Please try again."
    finally:
        state[ANALYZING] = False


def match_is_current(state: State, job_text: str, language: str) -> bool:
    """Is the shown result for the CV, the text and the language that are there now?"""
    cv = parsed_cv(state)
    if cv is None:
        return False
    return state.get(MATCH_FOR) == fingerprint(cv, job_text, language)


# === skills the person confirms ======================================================


def _listed(cv: dict[str, Any], key: str) -> list[str]:
    skills = cv.get("skills")
    items = skills.get(key) if isinstance(skills, dict) else None
    return [item for item in items if isinstance(item, str)] if isinstance(items, list) else []


def _one_line(text: str) -> str:
    return " ".join(text.split())


def missing_skills(state: State) -> tuple[Gap, ...]:
    """The skills the posting asks for that the CV does not have, to be offered for confirmation.

    They come from the analysis (the ``gaps`` of its breakdown, else the two lists of missing
    skills), each once, in the posting's words, required ones first. A skill the CV already lists,
    one that is too long to be a skill and one the analysis does not name are never offered.
    """
    result = match_results(state)
    cv = parsed_cv(state)
    if result is None or cv is None:
        return ()
    gaps: list[Gap] = list(result.breakdown.gaps) if result.breakdown is not None else []
    if not gaps:
        gaps = [Gap(name, "mandatory", None, 0.0) for name in result.missing_critical_skills]
        gaps += [Gap(name, "preferred", None, 0.0) for name in result.improvable_points]
    gaps.sort(key=lambda gap: gap.kind != "mandatory")  # stable: the posting's order otherwise
    have = {skill.casefold() for skill in _listed(cv, "technical_skills")}
    offered: list[Gap] = []
    for gap in gaps:
        name = _one_line(gap.requirement)
        if gap.type != "skill":  # a spoken language is checked against the Languages section
            continue
        if not name or len(name) > MAX_SKILL_CHARS or name.casefold() in have:
            continue
        have.add(name.casefold())
        offered.append(Gap(name, gap.kind, gap.closest, gap.similarity))
    return tuple(offered)


MAX_OTHER_REQUIREMENTS = 20


def other_requirements(state: State) -> tuple[str, ...]:
    """What the posting asks for that is not a skill (a degree, a portfolio): shown, never scored.

    They come from the job reading of the analysis, each once, as one line of text. The page has
    no box for them: they are information, not something the person can confirm as a skill.
    """
    result = match_results(state)
    job = result.job if result is not None else None
    raw = job.get("other_requirements") if isinstance(job, dict) else None
    items: list[str] = []
    for item in raw if isinstance(raw, list) else ():
        text = _one_line(item) if isinstance(item, str) else ""
        if text and text not in items:
            items.append(text)
    return tuple(items[:MAX_OTHER_REQUIREMENTS])


@dataclass(frozen=True)
class LanguageOffer:
    """A language the posting asks for that the CV does not show (or shows at a lower level).

    ``level`` is the level the posting asks for (``None`` if it names none): the picker starts
    there, and the person can change it. It is never a level the system guessed for the person.
    """

    name: str
    level: str | None
    kind: str  # "mandatory" or "preferred"
    closest: str | None


_LABEL = re.compile(r"^(?P<name>.*?)\s*\((?P<level>[ABC][12])\)\s*$")


def missing_languages(state: State) -> tuple[LanguageOffer, ...]:
    """The spoken languages to offer for confirmation, required ones first.

    They are the gaps of the analysis that are languages: the CV does not list the language, or
    lists it below the level the posting asks for. Each language once.
    """
    result = match_results(state)
    if result is None or result.breakdown is None:
        return ()
    gaps = [gap for gap in result.breakdown.gaps if gap.type == "language"]
    gaps.sort(key=lambda gap: gap.kind != "mandatory")
    offers: list[LanguageOffer] = []
    seen: set[str] = set()
    for gap in gaps:
        label = _one_line(gap.requirement)
        name, level = _parse_label(label)
        key = spoken.language_key(name) or name.casefold()
        if not name or len(name) > MAX_SKILL_CHARS or key in seen:
            continue
        seen.add(key)
        offers.append(LanguageOffer(name, level, gap.kind, gap.closest))
    return tuple(offers)


def _parse_label(label: str) -> tuple[str, str | None]:
    found = _LABEL.match(label)
    return (found.group("name"), found.group("level")) if found else (label, None)


def confirmed_languages(cv: dict[str, Any] | None) -> tuple[str, ...]:
    """The languages of a CV its owner added and confirmed (``skills.user_attested_languages``)."""
    return tuple(_listed(cv, ATTESTED_LANGUAGES)) if isinstance(cv, dict) else ()


def confirmed_count(cv: dict[str, Any] | None) -> int:
    """How many items (skills and languages) the person confirmed in this CV."""
    return len(confirmed_skills(cv)) + len(confirmed_languages(cv))


def confirm_languages(state: State, picks: Mapping[str, str | None]) -> int:
    """Add the languages the person ticked, each with the level they chose.

    ``picks`` maps an offered language to the level (A1 to C2) the person picked. A language with
    no level, or with a level that is not one of the six, is not added: the level is the person's
    word, never a guess. Only a language that was offered (``missing_languages``) can be added.
    It goes into the Languages section in the CV's own format (an entry the CV already has for the
    language gets the new level), and into ``skills.user_attested_languages``. Nothing else of the
    CV changes. Returns how many were added.
    """
    cv = parsed_cv(state)
    if cv is None:
        raise BackendError("Parse your CV first.", kind="rejected")
    offered = {offer.name.casefold(): offer for offer in missing_languages(state)}
    updated: dict[str, Any] = json.loads(json.dumps(cv))
    languages = updated.get("languages")
    languages = list(languages) if isinstance(languages, list) else []
    confirmed = _listed(updated, ATTESTED_LANGUAGES)
    added = 0
    for name, level in picks.items():
        offer = offered.get(_one_line(name).casefold()) if isinstance(name, str) else None
        if offer is None or level not in spoken.LEVELS:
            continue
        key = spoken.language_key(offer.name)
        text = spoken.level_text(str(level), languages)
        position = next(
            (
                index
                for index, item in enumerate(languages)
                if isinstance(item, dict)
                and isinstance(item.get("name"), str)
                and (spoken.language_key(item["name"]) or item["name"].casefold())
                == (key or offer.name.casefold())
            ),
            None,
        )
        if position is not None:
            entry = dict(languages[position])
            entry["proficiency"] = text
            languages[position] = entry
            written = str(entry["name"])
        elif len(languages) < MAX_ENTRIES:
            written = spoken.name_in_cv_style(offer.name, languages)
            languages.append({"name": written, "proficiency": text})
        else:
            continue
        if written.casefold() not in {item.casefold() for item in confirmed}:
            confirmed.append(written)
        added += 1
    if not added:
        return 0
    updated["languages"] = languages
    skills = updated.get("skills")
    skills = dict(skills) if isinstance(skills, dict) else {}
    skills[ATTESTED_LANGUAGES] = confirmed
    updated["skills"] = skills
    state[PARSED_CV] = updated
    state[EDIT_GENERATION] = edit_generation(state) + 1
    return added


def confirmed_skills(cv: dict[str, Any] | None) -> tuple[str, ...]:
    """The skills of a CV that its owner added and confirmed (``skills.user_attested``)."""
    return tuple(_listed(cv, ATTESTED)) if isinstance(cv, dict) else ()


def confirm_skills(state: State, names: Sequence[str]) -> int:
    """Add the skills the person ticked to the CV, marked as confirmed by them.

    Only a skill that was offered (``missing_skills``) can be added, and only when this is called:
    nothing is ever added by the page on its own. A skill goes into the technical skills and into
    ``user_attested``. Returns how many were added; the CV is left as it was when none were. The
    list is full at ``MAX_SKILLS``: the rest is not added.
    """
    cv = parsed_cv(state)
    if cv is None:
        raise BackendError("Parse your CV first.", kind="rejected")
    offered = {gap.requirement.casefold(): gap.requirement for gap in missing_skills(state)}
    wanted: list[str] = []
    for name in names:
        match = offered.get(_one_line(name).casefold()) if isinstance(name, str) else None
        if match is not None and match not in wanted:
            wanted.append(match)
    room = MAX_SKILLS - len(_listed(cv, "technical_skills"))
    wanted = wanted[: max(room, 0)]
    if not wanted:
        return 0
    updated: dict[str, Any] = json.loads(json.dumps(cv))
    skills = updated.get("skills")
    skills = dict(skills) if isinstance(skills, dict) else {}
    skills["technical_skills"] = [*_listed(updated, "technical_skills"), *wanted]
    skills[ATTESTED] = [*_listed(updated, ATTESTED), *wanted]
    updated["skills"] = skills
    state[PARSED_CV] = updated
    state[EDIT_GENERATION] = edit_generation(state) + 1  # the form starts again from this CV
    return len(wanted)


# === reviewing and correcting the parsed CV ===========================================


def save_cv_edits(state: State, cv: dict[str, Any]) -> bool:
    """Replace the parsed CV by the corrected one. Only called when the person pressed Save.

    The corrected CV was built by ``frontend.cv_edit.build_cv``, so it has the exact shape the
    backend expects. It is stored as a copy: later edits of the form never reach it by accident.
    Returns whether anything changed. A change means the CV has to be looked at again, and the
    form starts again from the saved CV.
    """
    current = parsed_cv(state)
    if current is None:
        raise BackendError("Parse your CV first.", kind="rejected")
    changed = current != cv
    if changed:
        state[PARSED_CV] = json.loads(json.dumps(cv))
        state[CV_REVIEWED] = False
    state[EDIT_GENERATION] = edit_generation(state) + 1
    return changed


def discard_edits(state: State) -> None:
    """Throw away what was typed and not saved: the form starts again from the saved CV."""
    state[EDIT_GENERATION] = edit_generation(state) + 1


def confirm_review(state: State) -> None:
    """The person is happy with the CV: mark it reviewed and go on to the job posting."""
    if parsed_cv(state) is None:
        raise BackendError("Parse your CV first.", kind="rejected")
    state[CV_REVIEWED] = True
    state[GOTO_TAB] = TAB_MATCH


def edit_feedback(state: State) -> dict[str, Any] | None:
    """What the last save wants to tell (shown once, then forgotten)."""
    value = state.get(EDIT_FEEDBACK)
    state[EDIT_FEEDBACK] = None
    return value if isinstance(value, dict) else None


def tell_after_save(state: State, message: str, warnings: list[str]) -> None:
    state[EDIT_FEEDBACK] = {"message": message, "warnings": list(warnings)}


# === optimizing the CV, the cover letter and the PDF ==================================


def optimized(state: State) -> OptimizeResult | None:
    value = state.get(OPTIMIZED)
    return value if isinstance(value, OptimizeResult) else None


def optimize_error(state: State) -> str | None:
    value = state.get(OPTIMIZE_ERROR)
    return value if isinstance(value, str) else None


def optimizing(state: State) -> bool:
    return bool(state.get(OPTIMIZING))


def optimize_generation(state: State) -> int:
    value = state.get(OPTIMIZE_GENERATION)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def company_name(state: State) -> str | None:
    value = state.get(COMPANY_NAME)
    return value.strip() or None if isinstance(value, str) else None


def forget_optimization(state: State) -> None:
    """Drop the optimized CV, the letter and the PDF (the original CV is not touched)."""
    state[OPTIMIZED] = None
    state[OPTIMIZE_FOR] = None
    state[OPTIMIZE_ERROR] = None
    state[PDF_BYTES] = None
    state[PDF_FOR] = None
    state[PDF_ERROR] = None
    state[OPTIMIZE_GENERATION] = optimize_generation(state) + 1


def can_optimize(state: State, *, clock: Callable[[], float] = time.time) -> bool:
    """A job analysis that allows it, signed in, policy accepted, and nothing already running."""
    result = match_results(state)
    return (
        result is not None
        and result.optimization_allowed
        and parsed_cv(state) is not None
        and not optimizing(state)
        and is_signed_in(state, clock=clock)
        and not needs_consent(state)
    )


def optimize_fingerprint(
    cv: dict[str, Any], job: dict[str, Any], language: str, company: str | None
) -> str:
    """What an optimization was made from."""
    canonical = json.dumps([cv, job, language, company], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def optimization_is_current(state: State) -> bool:
    """Is the shown optimization made from the CV, the posting and the language now in place?"""
    cv = parsed_cv(state)
    result = match_results(state)
    if cv is None or result is None or optimized(state) is None:
        return False
    return state.get(OPTIMIZE_FOR) == optimize_fingerprint(
        cv, result.job, result_language(state), company_name(state)
    )


def request_optimization(state: State) -> None:
    """The first step of a click: from now on the button is disabled (no second click)."""
    state[OPTIMIZE_ERROR] = None
    state[OPTIMIZING] = True


def run_optimization(state: State, client: BackendClient) -> None:
    """Do the optimization that was requested. It never raises: the outcome is in the state.

    The original ``parsed_cv`` is only read; the result is stored beside it. On a failure the
    earlier result stays and ``optimize_error`` holds a message to show.
    """
    try:
        cv = parsed_cv(state)
        match = match_results(state)
        if cv is None or match is None:
            raise BackendError("Analyze a job first.", kind="rejected")
        language = result_language(state)
        company = company_name(state)
        result = _guard_session(
            state,
            lambda: client.optimize_match(_token(state), cv, match.job, language, company),
        )
        state[OPTIMIZED] = result
        state[OPTIMIZE_FOR] = optimize_fingerprint(cv, match.job, language, company)
        state[OPTIMIZE_ERROR] = None
        state[PDF_BYTES] = None  # a PDF of an earlier CV is not this one's
        state[PDF_FOR] = None
        state[PDF_ERROR] = None
        state[OPTIMIZE_GENERATION] = optimize_generation(state) + 1  # the letter box starts afresh
    except BackendError as error:
        state[OPTIMIZE_ERROR] = error.user_message
    except Exception as error:  # the page must not crash on a surprise
        logger.warning("unexpected failure: %s", type(error).__name__)  # the type only
        state[OPTIMIZE_ERROR] = "Something went wrong. Please try again."
    finally:
        state[OPTIMIZING] = False


def include_references(state: State) -> bool:
    """Should the references go into the PDF? Yes, unless the person unticked the box."""
    return state.get(INCLUDE_REFERENCES) is not False


def set_include_references(state: State, value: bool) -> None:
    state[INCLUDE_REFERENCES] = bool(value)


def has_references(cv: dict[str, Any] | None) -> bool:
    """Does this CV (a parsed or an optimized one) name any reference?"""
    references = cv.get("references") if isinstance(cv, dict) else None
    return isinstance(references, list) and len(references) > 0


def pdf_bytes(state: State) -> bytes | None:
    """The PDF of the CV and the choices now in place, or ``None`` (none, or made for others)."""
    result = optimized(state)
    data = state.get(PDF_BYTES)
    if result is None or not isinstance(data, bytes):
        return None
    wanted = cv_fingerprint(result.cv, result_language(state), include_references(state))
    return data if state.get(PDF_FOR) == wanted else None


def pdf_is_stale(state: State) -> bool:
    """Is there a prepared PDF that no longer matches the language or the references choice?"""
    return isinstance(state.get(PDF_BYTES), bytes) and pdf_bytes(state) is None


def cv_fingerprint(cv: dict[str, Any], language: str, include_references: bool = True) -> str:
    """What a PDF was made from. The references choice only counts when the CV has references."""
    references = include_references and has_references(cv)
    canonical = json.dumps([cv, language, references], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def make_pdf(state: State, client: BackendClient) -> bytes | None:
    """Ask the backend for the PDF of the optimized CV and keep it for the session.

    Done once per CV: a second call returns what is kept. A failure is a message in the state.
    """
    result = optimized(state)
    if result is None:
        state[PDF_ERROR] = "Optimize your CV first."
        return None
    existing = pdf_bytes(state)
    if existing is not None:
        return existing
    language = result_language(state)
    references = include_references(state)
    try:
        data = _guard_session(
            state, lambda: client.render_pdf(_token(state), result.cv, language, references)
        )
    except BackendError as error:
        state[PDF_ERROR] = error.user_message
        return None
    except Exception as error:  # the page must not crash on a surprise
        logger.warning("unexpected failure: %s", type(error).__name__)
        state[PDF_ERROR] = "Something went wrong. Please try again."
        return None
    state[PDF_BYTES] = data
    state[PDF_FOR] = cv_fingerprint(result.cv, language, references)
    state[PDF_ERROR] = None
    return data


def pdf_error(state: State) -> str | None:
    value = state.get(PDF_ERROR)
    return value if isinstance(value, str) else None


# === deleting the account =============================================================


def delete_armed(state: State) -> bool:
    return state.get(DELETE_ARMED) is True


def arm_delete(state: State) -> None:
    """The first of the two actions: the page now asks "Are you sure?". Nothing is sent."""
    state[DELETE_ARMED] = True


def cancel_delete(state: State) -> None:
    state[DELETE_ARMED] = False


def delete_account(state: State, client: BackendClient) -> None:
    """The second action: erase the account on the backend, then forget everything here.

    It refuses to run unless the first action (``arm_delete``) came before, so one click can never
    send the request. If the backend does not confirm (no connection, a login that ran out, an
    error), **nothing** is cleared: the person still has their session and may try again. Raises
    ``BackendError``.
    """
    if not delete_armed(state):
        raise BackendError("Confirm the deletion first.", kind="rejected")
    state[DELETE_ARMED] = False  # a second request cannot follow from this one
    _guard_session(state, lambda: client.delete_account(_token(state)))
    # The file, the CV, the posting, the results, the letter, the PDF and the login:
    clear_session(state)
    state[DELETED_NOTICE] = True


def take_deleted_notice(state: State) -> bool:
    """Was an account just erased? True once, then False."""
    done = state.get(DELETED_NOTICE) is True
    state[DELETED_NOTICE] = False
    return done

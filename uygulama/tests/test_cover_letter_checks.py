"""Tests for the rule checks of a draft: structure, brevity, tone, placeholders, targets, skills."""

import pytest

from app.schemas.cover_letter import CoverLetterDraft
from app.services.cover_letter import check_draft
from app.services.cover_letter.checks import MAX_PROBLEMS
from app.services.skills import SkillDictionary
from app.services.skills.evidence import cv_text
from tests.cover_letter_samples import CV_, brief, draft, with_paragraph

DICTIONARY = SkillDictionary.bundled()
TRUTH = cv_text(CV_)


def problems(letter: CoverLetterDraft, target: object = None, truth: str = TRUTH) -> list[str]:
    return check_draft(letter, target or brief(), truth, DICTIONARY)  # type: ignore[arg-type]


def words(count: int) -> str:
    return " ".join(["word"] * count) + "."


# === a good letter passes =============================================================


def test_a_good_english_letter_passes() -> None:
    assert problems(draft()) == []


def test_a_good_turkish_letter_passes() -> None:
    assert problems(draft(language="tr"), brief(language="tr")) == []


def test_a_good_letter_without_a_company_or_a_title_passes() -> None:
    letter = draft(company=None, title=None)

    assert problems(letter, brief(company_name=None, job_title=None)) == []


# === placeholders =====================================================================


@pytest.mark.parametrize(
    "placeholder",
    [
        "[Company Name]",
        "[Insert Company Name]",
        "<company>",
        "{company}",
        "XYZ",
        "Company Name",
        "[Şirket Adı]",
    ],
)
def test_a_placeholder_is_rejected_with_a_hint_to_use_generic_words(placeholder: str) -> None:
    letter = with_paragraph(
        draft(company=None),
        "hook",
        f"I am applying for the Backend Engineer position at {placeholder}. "
        "As a Backend Developer at Globex Ltd, I build the Python services a team needs.",
    )

    found = problems(letter, brief(company_name=None))

    assert any(
        "placeholder" in item and placeholder.split()[0].strip("[]<>{}") in item for item in found
    )
    assert any("generic words" in item for item in found)


# === structure and brevity ============================================================


@pytest.mark.parametrize(
    ("text", "needle"), [("Hi.", "has 1 words"), (words(111), "has 111 words")]
)
def test_a_paragraph_must_be_between_15_and_110_words(text: str, needle: str) -> None:
    found = problems(with_paragraph(draft(), "call_to_action", text))

    assert any("Paragraph 3" in item and needle in item for item in found)


def test_the_whole_letter_must_stay_short() -> None:
    long = draft().model_copy(
        update={
            "hook": draft().hook + " " + words(60),
            "value_proposition": draft().value_proposition + " " + words(60),
            "call_to_action": draft().call_to_action + " " + words(60),
        }
    )

    assert any("shorter than 260" in item for item in problems(long))


def test_a_letter_that_is_too_thin_is_rejected() -> None:
    thin = draft().model_copy(
        update={"hook": words(15), "value_proposition": words(15), "call_to_action": words(15)}
    )

    assert any("at least 50" in item for item in problems(thin))


@pytest.mark.parametrize(
    "text", ["Dear Hiring Manager, I am applying.", "Sayın yetkili, başvuruyorum."]
)
def test_a_salutation_inside_a_paragraph_is_rejected(text: str) -> None:
    found = problems(with_paragraph(draft(), "hook", text + " " + draft().hook))

    assert any("salutation or a sign-off" in item for item in found)


def test_a_sign_off_inside_a_paragraph_is_rejected() -> None:
    found = problems(
        with_paragraph(draft(), "call_to_action", draft().call_to_action + "\nSincerely")
    )

    assert any("salutation or a sign-off" in item for item in found)


# === tone =============================================================================


@pytest.mark.parametrize(
    "sentence",
    [
        "Ever since I was a child, I dreamed of working at Acme Corp.",
        "This is my dream job.",
        "I am the perfect fit for you.",
        "I am the ideal candidate.",
        "I am thrilled to apply.",
        "I would be honored to join.",
        "Please give me a chance.",
        "I am a hard worker and a team player.",
        "I am passionate about backend work.",
        "I spearheaded the migration.",
        "Çocukluğumdan beri bu işi hayal ettim.",
        "Hayalimdeki iş burası.",
    ],
)
def test_dramatic_desperate_and_cliche_language_is_rejected(sentence: str) -> None:
    found = problems(
        with_paragraph(draft(), "value_proposition", draft().value_proposition + " " + sentence)
    )

    assert any("cliché or buzzword" in item for item in found)


def test_exclamation_marks_are_rejected() -> None:
    found = problems(
        with_paragraph(draft(), "call_to_action", draft().call_to_action + " Thank you!")
    )

    assert any("exclamation mark" in item for item in found)


def test_a_phrase_the_candidates_own_cv_uses_is_allowed() -> None:
    letter = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + " I am a team player."
    )

    assert any("team player" in item for item in problems(letter))
    assert not any("team player" in item for item in problems(letter, truth=TRUTH + " team player"))


# === the targets ======================================================================


def test_the_company_must_be_named_in_the_first_paragraph() -> None:
    letter = with_paragraph(draft(), "hook", draft().hook.replace("Acme Corp", "your organization"))

    assert "paragraph 1 must name the company exactly: 'Acme Corp'" in problems(letter)


def test_the_job_title_must_be_named_in_the_first_paragraph() -> None:
    letter = with_paragraph(
        draft(), "hook", draft().hook.replace("Backend Engineer", "engineering")
    )

    assert "paragraph 1 must name the job title exactly: 'Backend Engineer'" in problems(letter)


def test_the_targets_are_found_whatever_the_case_or_the_accents() -> None:
    letter = with_paragraph(draft(), "hook", draft().hook.replace("Acme Corp", "ACME CORP"))

    assert problems(letter) == []
    umlaut = brief(company_name="Ünal Holding")
    assert problems(draft(company="UNAL HOLDING"), umlaut) == []


def test_without_a_company_nothing_is_demanded() -> None:
    assert problems(draft(company=None), brief(company_name=None)) == []


# === the strongest skills =============================================================


def test_at_least_two_of_the_strongest_skills_must_be_named() -> None:
    thin = draft().model_copy(
        update={
            "hook": "I am applying for the Backend Engineer position at Acme Corp. "
            "I build backend services for teams.",
            "value_proposition": "I built REST APIs that serve 20 internal teams and I rewrote SQL "
            "queries to cut report time.",
        }
    )

    found = problems(thin)

    assert any("at least 2 of the strongest skills" in item and "names 0" in item for item in found)


def test_a_posting_with_one_matched_skill_demands_only_that_one() -> None:
    one = brief(strongest_skills=["Python"])
    python_only = draft().model_copy(update={"skills_highlighted": ["Python"]})

    assert problems(python_only, one) == []
    nothing = draft().model_copy(
        update={
            "hook": "I am applying for the Backend Engineer position at Acme Corp. "
            "I build services.",
            "value_proposition": "I built APIs that serve 20 internal teams and cut report time "
            "from 12 minutes to 3 minutes.",
        }
    )
    assert any("at least 1" in item for item in problems(nothing, one))


def test_another_name_of_a_strongest_skill_counts() -> None:
    target = brief(strongest_skills=["Kubernetes", "Python"], forbidden_terms=[])
    letter = with_paragraph(
        draft(), "value_proposition", draft().value_proposition.replace("FastAPI", "k8s")
    ).model_copy(update={"skills_highlighted": ["Python", "Kubernetes"]})

    assert problems(letter, target) == []


def test_skills_highlighted_must_be_strongest_skills() -> None:
    letter = draft().model_copy(update={"skills_highlighted": ["Python", "Haskell"]})

    assert (
        "skills_highlighted lists 'Haskell', which is not one of the strongest skills"
        in problems(letter)
    )


def test_skills_highlighted_may_use_another_name_of_a_strongest_skill() -> None:
    target = brief(strongest_skills=["Kubernetes", "Python", "Docker"], forbidden_terms=[])
    letter = draft().model_copy(update={"skills_highlighted": ["k8s"]})

    assert not any("skills_highlighted" in item for item in problems(letter, target))


# === skills the candidate lacks =======================================================


@pytest.mark.parametrize("name", ["Kubernetes", "kubernetes", "k8s", "Terraform"])
def test_a_skill_the_candidate_lacks_is_rejected_under_every_name(name: str) -> None:
    letter = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + f" I also use {name}."
    )

    found = problems(letter)

    assert any("a skill the candidate lacks" in item for item in found)


def test_the_list_of_problems_is_capped() -> None:
    wrecked = draft().model_copy(
        update={
            "hook": "Dear all! [X] <Y> {Z} dream job! perfect fit! I am thrilled, a hard worker, "
            "a team player, passionate about work!",
            "value_proposition": "Hi! I spearheaded Kubernetes work.",
            "call_to_action": "Bye! Ever since I was a child.",
        }
    )

    assert len(problems(wrecked)) == MAX_PROBLEMS

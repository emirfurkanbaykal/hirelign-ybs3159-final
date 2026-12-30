"""Does a reading of a posting look right? A wrong one is an error, never a score (S8-1).

A model can answer in the right format and still read the posting badly. Three signs are checked,
in code and with no model:

* **Sentences instead of skills.** An item of more than ``MAX_SKILL_WORDS`` words is a sentence
  copied from the text, not a skill. If the model keeps copying it, ``set_sentences_aside`` moves
  it to the other requirements: the person sees it, and it is not scored.
* **Almost nothing from a long text.** A posting of ``LONG_TEXT_CHARS`` readable characters or more
  that gives one or two requirements was probably cut short. (None at all is a different case: a
  text of company history and benefits is a real posting with nothing to match, and is told so.)
* **Far fewer than the last reading of the same text.** When the last reading of this text found
  ``MIN_BASELINE`` requirements or more and this one finds less than half, one of them is wrong.

The answer is the list of problems. The parser asks the model again with them as feedback; if the
last attempt is still doubtful the user gets an error and no score. A problem holds counts and
positions, never a skill name or a piece of the posting.
"""

from app.schemas.job_posting import JobPosting
from app.schemas.long_items import MAX_SKILL_WORDS, is_sentence
from app.services.job_posting.cache import requirement_count

LONG_TEXT_CHARS = 2500
MAX_FOR_LONG_TEXT = 2
MIN_BASELINE = 6
FAR_FEWER_SHARE = 0.5

WORDY = "wordy"
SPARSE = "sparse"
FAR_FEWER = "far_fewer"


_LISTS = ("mandatory_skills", "preferred_skills", "soft_skills")


def sentence_places(posting: JobPosting) -> list[tuple[str, int]]:
    """Where the sentences are and how many words each has; never the words themselves."""
    return [
        (f"{name}[{position}]", len(item.split()))
        for name in _LISTS
        for position, item in enumerate(getattr(posting, name))
        if is_sentence(item)
    ]


def set_sentences_aside(posting: JobPosting) -> JobPosting | None:
    """The posting with its sentences among the other requirements.

    ``None`` if there is none, or if they are more than the real skills: such a reading is wrong as
    a whole, and a score made from the rest would say nothing.
    """
    moved = [item for name in _LISTS for item in getattr(posting, name) if is_sentence(item)]
    lists = {name: [i for i in getattr(posting, name) if not is_sentence(i)] for name in _LISTS}
    if not moved or len(moved) > len(lists["mandatory_skills"]) + len(lists["preferred_skills"]):
        return None
    others = [*posting.other_requirements, *moved]
    return posting.model_copy(update={**lists, "other_requirements": others})


def reading_problems(
    text: str, posting: JobPosting, previous_count: int | None
) -> list[tuple[str, str]]:
    """The doubts about a reading, each as (code, an instruction for the model's next try)."""
    problems: list[tuple[str, str]] = [
        (
            WORDY,
            f"{place} is a sentence of more than {MAX_SKILL_WORDS} words: "
            "write each requirement as a short name, one skill per item.",
        )
        for place, _ in sentence_places(posting)
    ]
    found = requirement_count(posting)
    readable = len("".join(text.split()))
    if readable >= LONG_TEXT_CHARS and 1 <= found <= MAX_FOR_LONG_TEXT:
        problems.append(
            (
                SPARSE,
                f"only {found} requirement(s) were found in a long posting: read the whole text "
                "again and list every requirement it states.",
            )
        )
    if (
        previous_count is not None
        and previous_count >= MIN_BASELINE
        and found < previous_count * FAR_FEWER_SHARE
    ):
        problems.append(
            (
                FAR_FEWER,
                f"this reading found {found} requirements, while an earlier reading of the same "
                f"text found {previous_count}: read the whole text again and list every "
                "requirement it states.",
            )
        )
    return problems

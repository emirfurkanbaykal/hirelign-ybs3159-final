"""The memory of the model's decisions: names, questions and what it is valid for (no network)."""

from typing import Any

import pytest
from pydantic import TypeAdapter

from app.core.config import Settings
from app.core.llm import LLMUnavailableError
from app.schemas.decisions import SavedDecisions
from app.schemas.job_posting import JobPosting
from app.schemas.skill import Skill
from app.services.judge import LLMRequirementJudge
from app.services.judge.memory import DecisionMemory
from app.services.judge.questions import question_key
from app.services.match import analysis_cache
from app.services.match.decisions import RememberingNormalizer, decisions_basis
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.fakes import FakeLLMProvider
from tests.judge_fakes import PointingLLM

POSTING = JobPosting(mandatory_skills=["Python", "Table wrangling"])


def named(name: str) -> Skill:
    return Skill(original=name, canonical=name.casefold(), resolution="unchanged")


def again(memory: DecisionMemory) -> DecisionMemory:
    """The memory after it was sealed and opened."""
    adapter = TypeAdapter(SavedDecisions)
    kept = adapter.dump_json(memory.keep(cv_version="v", basis="b"))
    return DecisionMemory.of(adapter.validate_json(kept))


@pytest.mark.anyio
async def test_the_judge_asks_only_about_what_is_new() -> None:
    memory = DecisionMemory()
    first = LLMRequirementJudge(PointingLLM([(0, 0)]), memory=memory)
    wanted = [named("a b"), named("c d")]
    offered = [named("one"), named("two")]
    answer = await first.judge(wanted, offered)

    silent = PointingLLM()  # any call would fail the test
    assert await LLMRequirementJudge(silent, memory=again(memory)).judge(wanted, offered) == answer

    asked = PointingLLM([(0, 0)])
    later = LLMRequirementJudge(asked, memory=again(memory))
    result = await later.judge(wanted, [*offered, named("three")])
    assert result == [named("one"), named("three")]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "answer",
    [
        {"matches": []},
        {"matches": [{"id": 0, "standard": "data analysis"}]},
        LLMUnavailableError("x"),
    ],
)
async def test_a_name_gets_the_same_form_in_a_later_request(
    answer: dict[str, Any] | Exception,
) -> None:
    memory = DecisionMemory()
    dictionary = SkillDictionary.bundled()
    names = ["Python", " advanced data analysis work ", "Python"]
    first = RememberingNormalizer(
        HybridSkillNormalizer(dictionary, FakeLLMProvider(answer)), memory
    )
    before = await first.normalize(names)

    silent = FakeLLMProvider()  # any call would fail the test
    later = RememberingNormalizer(HybridSkillNormalizer(dictionary, silent), again(memory))
    assert await later.normalize(names) == before
    assert before[0].resolution == "dictionary" and "Python" not in memory.standard_names


@pytest.mark.anyio
async def test_a_blank_name_is_still_refused() -> None:
    inner = HybridSkillNormalizer(SkillDictionary.bundled())
    with pytest.raises(ValueError):
        await RememberingNormalizer(inner, DecisionMemory()).normalize(["Python", " "])


@pytest.mark.parametrize(
    ("turkish", "english"),
    [
        ("options:a / b veya benzeri", "options:a / b or similar"),
        ("options:a / b", "options:a / b"),
        (
            "field_of_study:bölüm: x veya ilgili bir bölüm",
            "field_of_study:field of study: x or a related field",
        ),
        ("field_of_study:bölüm: x", "field_of_study:field of study: x"),
    ],
)
def test_a_question_is_the_same_in_both_languages(turkish: str, english: str) -> None:
    assert question_key(turkish) == question_key(english)


def test_an_open_group_is_another_question_than_a_closed_one() -> None:
    assert question_key("options:a / b or similar") != question_key("options:a / b")
    assert question_key("field_of_study:bölüm: x") != question_key(
        "field_of_study:bölüm: x veya ilgili bir bölüm"
    )
    assert question_key("sql or similar") == "sql or similar"  # a skill keeps its words


def test_the_basis_changes_with_the_posting_the_model_and_the_prompts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(_env_file=None)
    basis = decisions_basis(POSTING, settings)
    assert basis == decisions_basis(POSTING.model_copy(update={"not_counted": ["x"]}), settings)
    assert basis != decisions_basis(JobPosting(mandatory_skills=["Python"]), settings)
    other = settings.model_copy(update={"llm_model": "another-model"})
    assert basis != decisions_basis(POSTING, other)
    for name in ("JUDGE_PROMPT_VERSION", "SKILL_PROMPT_VERSION"):
        with monkeypatch.context() as patch:
            patch.setattr(analysis_cache, name, "changed")
            assert basis != decisions_basis(POSTING, settings)

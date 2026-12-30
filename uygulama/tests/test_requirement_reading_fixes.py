"""One sentence of a posting is not four requirements, a quality is not a skill, and a skill the CV
shows in its work counts. The case is a business analyst posting reported by a user (0 points)."""

import pytest

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.matching import RequirementMatch
from app.schemas.skill import Skill
from app.services.job_posting.examples import group_examples
from app.services.job_posting.optional_items import add_interests, demote_optional
from app.services.job_posting.parser import LLMJobPostingParser
from app.services.job_posting.requirement_types import split_requirement_types
from app.services.judge.judge import LLMRequirementJudge
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.practice import met_in_practice
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer
from tests.judge_fakes import PointingLLM

TEXT = (
    "Aranan Nitelikler\n- İş gereksinimlerini analiz edebilecek, süreç akışları, kullanıcı "
    "hikayeleri ve kabul kriterleri gibi dökümantasyon oluşturabilecek\n"
    "- Çevik metodolojilere (Scrum, Kanban) hakim\n- SQL bilgisine sahip\n"
)
DICTIONARY = SkillDictionary.bundled()


def skill(name: str) -> Skill:
    return Skill(original=name, canonical=name.casefold(), resolution="unchanged")


def open_match(name: str) -> RequirementMatch:
    return RequirementMatch(
        requirement=skill(name), similarity=0.0, status="missing", method="none"
    )


def options(posting: JobPosting) -> list[list[str]]:
    return [list(group.options) for group in posting.skill_alternatives]


def test_the_examples_of_one_requirement_are_one_group() -> None:
    posting = JobPosting(
        mandatory_skills=[
            "İş gereksinimlerini analiz edebilecek", "süreç akışları", "kullanıcı hikayeleri",
            "kabul kriterleri", "dökümantasyon oluşturabilecek", "SQL",
        ]
    )  # fmt: skip
    assert options(group_examples(posting, TEXT)) == [
        ["süreç akışları", "kullanıcı hikayeleri", "kabul kriterleri",
         "dökümantasyon oluşturabilecek"]
    ]  # fmt: skip


def test_the_group_does_not_need_the_general_name() -> None:
    posting = JobPosting(mandatory_skills=["süreç akışları", "kabul kriterleri", "SQL"])
    # "kullanıcı hikayeleri" was not read: the list is broken there and nothing is guessed.
    assert options(group_examples(posting, TEXT)) == []


def test_english_examples_after_such_as() -> None:
    posting = JobPosting(mandatory_skills=["documentation", "process flows", "user stories"])
    text = "Requirements: able to write documentation such as process flows and user stories."
    assert options(group_examples(posting, text)) == [
        ["process flows", "user stories", "documentation"]
    ]


def test_one_method_split_by_its_brackets_is_joined() -> None:
    posting = JobPosting(
        mandatory_skills=["çevik metodolojiler (Scrum)", "çevik metodolojiler (Kanban)", "SQL"]
    )
    assert options(group_examples(posting, TEXT)) == [posting.mandatory_skills[:2]]


def test_named_technologies_are_never_joined() -> None:
    posting = JobPosting(mandatory_skills=["Python", "SQL", "Docker"])
    assert options(group_examples(posting, "Python, SQL ve Docker gibi araçlara hakim")) == []


def test_separate_requirements_stay_separate() -> None:
    posting = JobPosting(mandatory_skills=["süreç tasarımı", "bütçe planlama"])
    assert options(group_examples(posting, "Süreç tasarımı ve bütçe planlama bilen")) == []


def test_a_quality_is_shown_but_never_scored() -> None:
    posting = JobPosting(
        mandatory_skills=["Analitik düşünme", "Müzakere", "SQL"],
        soft_skills=["analitik düşünme", "müzakere", "SQL"],
    )
    split = split_requirement_types(posting)
    assert split.mandatory_skills == ["SQL"]
    assert split.soft_skills[:2] == ["analitik düşünme", "müzakere"]


def test_a_quality_listed_only_as_a_skill_moves_to_the_qualities() -> None:
    split = split_requirement_types(JobPosting(mandatory_skills=["Problem çözme", "SQL"]))
    assert (split.mandatory_skills, split.soft_skills) == (["SQL"], ["Problem çözme"])


def cv_with(line: str, summary: str | None = None) -> CV:
    return CV.model_validate(
        {
            "summary": summary,
            "work_experience": [{"company": "Kurgu A.Ş.", "bullet_points": [line]}],
        }
    )


@pytest.mark.parametrize(
    ("wanted", "line", "met"),
    [
        ("süreç akışları", "Satın alma için süreç akışlarını çizdim", True),
        ("kabul kriterleri", "Kabul testlerini yaptım", False),
        ("Python", "Python ile rapor otomasyonu yazdım", False),  # the tailoring surfaces it
        ("Java", "JavaScript ile form yazdım", False),
        ("raporlama", "Haftalık raporlama yaptım", False),  # one everyday word proves nothing
    ],
)
def test_a_skill_shown_in_the_work_counts(wanted: str, line: str, met: bool) -> None:
    [match] = met_in_practice([open_match(wanted)], cv_with(line), DICTIONARY)
    assert (match.status == "matched") is met


def test_the_summary_is_a_wish_not_evidence() -> None:
    cv = cv_with("Destek verdim", summary="Kabul kriterleri yazmayı öğrenmek istiyorum")
    [match] = met_in_practice([open_match("kabul kriterleri")], cv, DICTIONARY)
    assert match.status == "missing"


@pytest.mark.anyio
async def test_the_judge_sends_names_and_not_two_lists_of_numbers() -> None:
    """Both lists were numbered from 0 and the model mixed them up: "documentation" met by SQL."""
    llm = PointingLLM([(1, 1)])
    wanted = [skill("dökümantasyon oluşturabilecek"), skill("SQL bilgisine sahip")]
    met = await LLMRequirementJudge(llm).judge(wanted, [skill("Python"), skill("SQL")])
    assert met == [None, skill("SQL")]
    assert '"id"' not in llm.calls[0][2]


BOSCH = (
    "Qualifications\n* Strong interest in SAP, digital transformation, data analytics, and AI\n"
    "* Familiarity with Power BI, Tableau, or similar tools\n"
)


@pytest.mark.parametrize(
    ("text", "items", "expected"),
    [
        (BOSCH, ["SAP", "Power BI", "Tableau"], [["Power BI", "Tableau"]]),
        ("Power BI, Tableau vb. araçlar", ["Power BI", "Tableau"], [["Power BI", "Tableau"]]),
        ("Power BI veya benzeri araçlar, SQL", ["Power BI", "SQL"], []),
        ("SQL and Tableau", ["SQL", "Tableau"], []),
    ],
)
def test_or_similar_makes_one_requirement_of_the_list(
    text: str, items: list[str], expected: list[list[str]]
) -> None:
    posting = group_examples(JobPosting(mandatory_skills=items), text)
    assert options(posting) == expected
    assert all(group.open_ended for group in posting.skill_alternatives)


BOSCH_POSTING = """Smart Start Business Analyst
Your Contribution to Something Big
* Support the SAP S/4HANA transformation project through testing, data preparation, documentation
Qualifications
What Distinguishes You
* Strong interest in SAP, digital transformation, data analytics, and AI
* Familiarity with Power BI, Tableau, or similar tools
* Basic programming knowledge is an asset
* Analytical mindset and strong problem-solving skills
* Good communication and teamwork skills
"""


@pytest.mark.anyio
async def test_a_real_wrong_reading_of_a_posting_is_put_right() -> None:
    """The answer the real model gave: duties, a plus and qualities, all as mandatory skills."""
    read = [
        "SAP S/4HANA", "Power BI", "Tableau", "data preparation", "documentation",
        "data analytics", "AI", "programming knowledge", "analytical mindset",
        "problem-solving skills", "teamwork skills",
    ]  # fmt: skip
    llm = FakeLLMProvider(posting_answer(title="Business Analyst", mandatory=read))
    parser = LLMJobPostingParser(llm, max_retries=0, min_chars=20, max_chars=15_000)
    posting = await parser.parse(BOSCH_POSTING)
    assert posting.mandatory_skills == ["Power BI", "Tableau"]
    assert posting.preferred_skills == [
        "data analytics", "AI", "programming knowledge", "SAP", "digital transformation",
    ]  # fmt: skip
    assert options(posting) == [["Power BI", "Tableau"]]
    assert set(posting.soft_skills) == set(read[-3:])


@pytest.mark.parametrize(
    ("line", "moves"),
    [
        ("Docker is a plus", True),
        ("Docker bilgisi tercih sebebidir", True),
        ("Docker is required, Kubernetes is a plus", False),
        ("Experience with Docker", False),
        ("Docker bilen adaylar arıyoruz. Bankacılık deneyimi tercih sebebidir.", False),
        ("Docker is a plus\nDocker ile çalışmış", False),
    ],
)
def test_only_what_is_called_a_plus_is_a_plus(line: str, moves: bool) -> None:
    posting = demote_optional(JobPosting(mandatory_skills=["Docker"]), f"Requirements\n{line}")
    assert (posting.preferred_skills == ["Docker"]) is moves


@pytest.mark.parametrize("read", [["SAP", "AI"], ["digital transformation"], []])
def test_an_interest_list_is_read_the_same_whatever_the_model_left_out(read: list[str]) -> None:
    before = JobPosting(mandatory_skills=read)
    posting = add_interests(demote_optional(before, BOSCH_POSTING), BOSCH_POSTING)
    assert posting.mandatory_skills == []
    assert set(posting.preferred_skills) == {
        "SAP", "digital transformation", "data analytics", "AI",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("line", "mandatory", "preferred"),
    [
        ("Interest in AI and experience with Python", ["Python"], ["AI"]),
        ("Python bilen, yapay zeka konusuna ilgi duyan", ["Python"], ["yapay zeka"]),
        ("Experience with Docker. Interest in our mission and values", ["Docker"], []),
        ("We are interested in Python, Docker and SQL developers", ["Python", "Docker"], []),
        ("Interest in Python is required", ["Python"], []),
        ("Interest in SAP S/4HANA and Python", [], ["SAP S/4HANA", "Python"]),
        ("Python bölümü ile ilgili tecrübe", ["Python"], []),
    ],
)
def test_only_the_interest_part_of_a_sentence_is_a_plus(
    line: str, mandatory: list[str], preferred: list[str]
) -> None:
    text = f"Requirements\n{line}"
    before = JobPosting(mandatory_skills=[*mandatory, *preferred])
    posting = add_interests(demote_optional(before, text), text)
    assert (posting.mandatory_skills, posting.preferred_skills) == (mandatory, preferred)


def test_a_cv_with_every_must_and_three_of_five_extras_scores_in_the_seventies() -> None:
    """The Bosch posting: SAP and digital transformation are missing extras."""
    from app.core.config import Settings
    from app.services.scoring.settings_config import scoring_config
    from tests.test_scoring_formula import group, run

    config = scoring_config(Settings(_env_file=None))
    result = run(group("m", 3, 3), group("p", 5, 3), config=config)
    assert result.score == 78 and result.breakdown.preferred_penalty == 14
    assert "-14" in result.rationale

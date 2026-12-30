"""Tests for the hybrid skill normalizer (dictionary first, one batched model call for the rest).

The first half is the Definition of Done: tricky synonym pairs (Turkish/English, acronyms,
spelling variants) resolve to one canonical string, similar but different skills never merge,
and an unknown tool keeps its wording. The second half tests the model fallback with a scripted
fake model: one call per batch, only safe matches accepted, failures never break anything.
"""

import json
import logging
from typing import Any

import pytest

from app.core.llm import (
    LLMConfigurationError,
    LLMParsingError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.core.skills import SkillNormalizer
from app.core.text import fold
from app.schemas.skill import Skill
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from tests.fakes import FakeLLMProvider

pytestmark = pytest.mark.anyio

DICTIONARY = SkillDictionary.bundled()


def make(llm: FakeLLMProvider | None = None, **options: Any) -> HybridSkillNormalizer:
    return HybridSkillNormalizer(DICTIONARY, llm, **options)


async def canonicals(*terms: str, llm: FakeLLMProvider | None = None) -> list[str]:
    return [skill.canonical for skill in await make(llm).normalize(terms)]


def match(*pairs: tuple[int, str]) -> dict[str, Any]:
    return {"matches": [{"id": position, "standard": name} for position, name in pairs]}


NO_MATCH = match()


def question(fake: FakeLLMProvider, call: int = 0) -> tuple[list[str], list[str]]:
    """The skills and the standard names of the ``call``-th request to the model."""
    skills_part, standard_part = fake.calls[call][2].split("\n\nSTANDARD\n")
    skills = json.loads(skills_part.removeprefix("SKILLS\n"))
    return [item["skill"] for item in skills], json.loads(standard_part)


# === Definition of Done: synonyms resolve to one canonical string ===========================

SAME_SKILL = [
    # Turkish and English
    (
        "artificial intelligence",
        ["Yapay Zeka", "Artificial Intelligence", "AI", "yapay zekâ", "A.I."],
    ),
    (
        "data analysis",
        ["Veri Analizi", "Data Analysis", "Data Analytics", "veri analitiği"],
    ),
    (
        "machine learning",
        ["Makine Öğrenmesi", "Machine Learning", "ML", "Makine Öğrenimi", "makine ogrenmesi"],
    ),
    ("deep learning", ["Derin Öğrenme", "Deep Learning", "DL"]),
    ("data science", ["Veri Bilimi", "Data Science"]),
    ("natural language processing", ["Doğal Dil İşleme", "NLP", "Natural Language Processing"]),
    ("big data", ["Büyük Veri", "Big Data"]),
    ("data visualization", ["Veri Görselleştirme", "Data Visualization", "Data Visualisation"]),
    ("business intelligence", ["İş Zekası", "İş Zekâsı", "Business Intelligence", "BI"]),
    ("project management", ["Proje Yönetimi", "Project Management"]),
    ("teamwork", ["Takım Çalışması", "Ekip Çalışması", "Teamwork", "Team Player", "Team Work"]),
    ("communication", ["İletişim", "İletişim Becerileri", "Communication", "Communication Skills"]),
    ("leadership", ["Liderlik", "Leadership", "Liderlik Becerileri"]),
    ("time management", ["Zaman Yönetimi", "Time Management"]),
    ("problem solving", ["Problem Çözme", "Problem Solving", "Sorun Çözme"]),
    ("analytical thinking", ["Analitik Düşünme", "Analytical Thinking", "Analytical Skills"]),
    ("inventory management", ["Stok Yönetimi", "Inventory Management", "Stock Management"]),
    ("supplier management", ["Tedarikçi Yönetimi", "Supplier Management", "Vendor Management"]),
    ("procurement", ["Satın Alma", "Procurement", "Purchasing"]),
    ("labor law", ["İş Hukuku", "Labor Law", "Employment Law", "İŞ HUKUKU"]),
    ("payroll", ["Bordro", "Payroll"]),
    ("recruitment", ["İşe Alım", "Recruitment", "Recruiting", "Talent Acquisition"]),
    ("digital marketing", ["Dijital Pazarlama", "Digital Marketing"]),
    ("email marketing", ["E-posta Pazarlaması", "Email Marketing", "E-mail Marketing"]),
    ("customer service", ["Müşteri Hizmetleri", "Customer Service"]),
    ("cybersecurity", ["Siber Güvenlik", "Cybersecurity", "Cyber Security"]),
    ("agile", ["Çevik", "Agile", "Çevik Yöntemler", "Agile Methodology"]),
    ("erp", ["ERP", "ERP Sistemleri", "Enterprise Resource Planning", "Kurumsal Kaynak Planlama"]),
    ("english", ["İngilizce", "English", "Ingilizce"]),
    ("german", ["Almanca", "German"]),
    ("seo", ["SEO", "Search Engine Optimization", "Arama Motoru Optimizasyonu"]),
    (
        "object-oriented programming",
        ["OOP", "Object Oriented Programming", "Nesne Yönelimli Programlama"],
    ),
    ("quality assurance", ["QA", "Quality Assurance", "Kalite Güvencesi"]),
    ("ci/cd", ["CI/CD", "CICD", "CI CD", "Continuous Integration", "Sürekli Entegrasyon"]),
    # abbreviations and spelling variants
    (
        "javascript",
        [
            "JS",
            "Javascript",
            "Java Script",
            "JavaScript",
            "java-script",
            "ECMAScript",
            "JAVASCRIPT",
        ],
    ),
    ("kubernetes", ["K8s", "Kubernetes", "k8s", "kube", "K8S"]),
    ("typescript", ["TS", "TypeScript", "Type Script"]),
    ("c#", ["C#", "C Sharp", "CSharp"]),
    ("c++", ["C++", "CPP", "C Plus Plus"]),
    ("go", ["Go", "Golang", "Go Lang"]),
    ("postgresql", ["Postgres", "PostgreSQL", "Postgre SQL"]),
    ("node.js", ["Node.js", "NodeJS", "Node JS", "Node"]),
    ("react", ["React", "Reactjs", "React.js", "React JS"]),
    ("vue.js", ["Vue", "Vue.js", "VueJS"]),
    ("excel", ["Excel", "MS Excel", "Microsoft Excel", "Excel'de"]),
    ("power bi", ["Power BI", "PowerBI", "Microsoft Power BI"]),
    ("aws", ["AWS", "Amazon Web Services"]),
    ("gcp", ["GCP", "Google Cloud", "Google Cloud Platform"]),
    ("scikit-learn", ["scikit-learn", "sklearn", "scikit learn"]),
    ("mongodb", ["MongoDB", "Mongo", "Mongo DB"]),
    ("rest api", ["REST", "RESTful API", "REST APIs", "REST API design", "RESTful"]),
    ("pl/sql", ["PL/SQL", "PLSQL", "PL SQL"]),
    ("sql", ["SQL", "sql", "Structured Query Language", "SQL'de"]),
    ("apache kafka", ["Kafka", "Apache Kafka"]),
    ("microsoft office", ["MS Office", "Microsoft Office", "Ofis Programları"]),
    ("docker", ["Docker", "DOCKER", "docker"]),
]


@pytest.mark.parametrize(("expected", "spellings"), SAME_SKILL, ids=[row[0] for row in SAME_SKILL])
async def test_synonyms_and_variants_resolve_to_the_exact_same_canonical_string(
    expected: str, spellings: list[str]
) -> None:
    assert await canonicals(*spellings) == [expected] * len(spellings)


@pytest.mark.parametrize(
    "spellings",
    [
        ["Yapay Zeka", "Artificial Intelligence"],
        ["Veri Analizi", "Data Analysis"],
        ["JS", "Javascript", "Java Script"],
        ["K8s", "Kubernetes"],
    ],
)
async def test_the_examples_of_the_card_match(spellings: list[str]) -> None:
    first, second, *rest = await canonicals(*spellings)

    assert first == second and all(item == first for item in rest)


# --- similar but different skills never merge ---------------------------------------------

DISTINCT = [
    ("Java", "JavaScript"),
    ("Java Script", "Java"),
    ("JS", "Java"),
    ("C", "C++"),
    ("C++", "C#"),
    ("C", "C#"),
    ("C", "CPP"),
    ("Pandas", "Python"),
    ("NumPy", "Python"),
    ("Django", "Python"),
    ("FastAPI", "Python"),
    ("Scikit-learn", "Python"),
    ("React", "JavaScript"),
    ("React", "React Native"),
    ("Node.js", "JavaScript"),
    ("TypeScript", "JavaScript"),
    ("Spring", "Spring Boot"),
    ("Spring Boot", "Java"),
    ("SQL", "MySQL"),
    ("SQL", "T-SQL"),
    ("PostgreSQL", "SQL"),
    ("Kafka", "RabbitMQ"),
    ("Git", "GitHub"),
    ("Docker", "Kubernetes"),
    ("Machine Learning", "Deep Learning"),
    ("Veri Analizi", "Veri Bilimi"),
    ("Data Analysis", "Data Science"),
    ("Data Science", "Data Engineering"),
    ("UX", "UI"),
    ("İş Hukuku", "Bordro"),
    ("Takım Çalışması", "Liderlik"),
    ("Lojistik", "Lojistik Planlama"),
    ("Excel", "VBA"),
    ("Power BI", "Tableau"),
    ("AWS", "Azure"),
    ("Scrum", "Kanban"),
    ("Agile", "Scrum"),
    ("Linux", "Unix"),
    ("ERP", "SAP"),
    ("SEO", "SEM"),
    ("Sorumluluk", "Sahiplenme"),
]


@pytest.mark.parametrize(("left", "right"), DISTINCT)
async def test_similar_but_different_skills_strictly_stay_separate(left: str, right: str) -> None:
    first, second = await canonicals(left, right)

    assert first != second


async def test_java_and_javascript_stay_apart_in_every_spelling() -> None:
    java = {"Java", "java", "JAVA", "Core Java", "Java SE"}
    javascript = {"JS", "JavaScript", "Javascript", "Java Script", "java-script", "ECMAScript"}

    java_forms = set(await canonicals(*java))
    script_forms = set(await canonicals(*javascript))

    assert java_forms == {"java"} and script_forms == {"javascript"}


async def test_c_c_plus_plus_and_c_sharp_stay_apart_in_every_spelling() -> None:
    forms = {
        "c": await canonicals("C", "c", "C Language", "ANSI C"),
        "c++": await canonicals("C++", "c++", "CPP", "C Plus Plus", "C ++"),
        "c#": await canonicals("C#", "csharp", "C Sharp", "C #"),
    }

    assert forms == {"c": ["c"] * 4, "c++": ["c++"] * 5, "c#": ["c#"] * 4}


# --- the biggest risk: over-normalization -------------------------------------------------


@pytest.mark.parametrize(
    ("specific", "general"),
    [
        ("Pandas", "python"),
        ("pandas", "python"),
        ("NumPy", "python"),
        ("Django", "python"),
        ("Flask", "python"),
        ("PySpark", "python"),
        ("React", "javascript"),
        ("Vue.js", "javascript"),
        ("Angular", "typescript"),
        ("Spring Boot", "java"),
        ("JUnit", "java"),
        ("ASP.NET", "c#"),
        ("Rails", "ruby"),
        ("PostgreSQL", "sql"),
        ("MySQL", "sql"),
        ("Kubernetes", "docker"),
        ("TensorFlow", "machine learning"),
        ("Power BI", "data visualization"),
        ("Excel", "microsoft office"),
    ],
)
async def test_a_specific_tool_is_never_reduced_to_its_language_or_field(
    specific: str, general: str
) -> None:
    [canonical] = await canonicals(specific)

    assert canonical != general
    assert canonical in {entry.canonical for entry in DICTIONARY.entries}  # a skill of its own


async def test_pandas_keeps_its_granularity() -> None:
    [pandas, python] = await canonicals("Pandas", "Python")

    assert (pandas, python) == ("pandas", "python")


@pytest.mark.parametrize(
    "phrase", ["Python Pandas", "Python ve Pandas", "Pandas (Python)", "Python kütüphaneleri"]
)
async def test_a_phrase_that_mixes_a_tool_and_its_language_is_kept_as_written(phrase: str) -> None:
    [skill] = await make().normalize([phrase])

    assert skill.resolution == "unchanged" and skill.canonical == fold(phrase)
    assert skill.canonical != "python"


# --- unknown tools are preserved ----------------------------------------------------------

UNKNOWN = [
    "Acme Internal Tool",
    "SAP S/4HANA",
    "Polars",
    "Numba",
    "Convolutional Neural Networks",
    "Dijital Dönüşüm Danışmanlığı",
    "ProprietaryTool 9000",
    "Kriptografi",
    "日本語",
]


@pytest.mark.parametrize("name", UNKNOWN)
async def test_an_unknown_skill_keeps_its_original_wording(name: str) -> None:
    [skill] = await make().normalize([name])

    assert skill.original == name
    assert skill.resolution == "unchanged"
    assert skill.canonical == fold(name)


async def test_unknown_skills_are_never_dropped_or_reordered() -> None:
    names = ["Zeta Tool", "K8s", "Acme Tool", "Yapay Zeka", "Polars", "JS"]

    skills = await make().normalize(names)

    assert [skill.original for skill in skills] == names
    assert [skill.resolution for skill in skills] == [
        "unchanged",
        "dictionary",
        "unchanged",
        "dictionary",
        "unchanged",
        "dictionary",
    ]


async def test_unknown_spellings_of_the_same_unknown_tool_still_match_each_other() -> None:
    forms = await canonicals("KRİPTOGRAFİ", "Kriptografi", "  kriptografi  ")

    assert len(set(forms)) == 1


# --- canonical outputs are lowercase and stripped -----------------------------------------


async def test_every_canonical_output_is_lowercase_and_stripped() -> None:
    names = [name for entry in DICTIONARY.entries for name in (entry.canonical, *entry.aliases)]
    names += ["  PADDED Tool  ", "ÖZEL YAZILIM", "SAP S/4HANA", "İSTANBUL Teknik", "MiXeD CaSe 123"]

    skills = await make().normalize(names)

    assert len(skills) == len(names)
    for skill in skills:
        assert skill.canonical == skill.canonical.strip() == skill.canonical.casefold()
        assert skill.original == skill.original.strip()


async def test_every_name_in_the_dictionary_resolves_to_its_own_canonical_form() -> None:
    for entry in DICTIONARY.entries:
        names = [entry.canonical, *entry.aliases]
        assert await canonicals(*names) == [entry.canonical] * len(names)


async def test_the_original_is_kept_exactly_but_trimmed() -> None:
    [skill] = await make().normalize(["  K8s  "])

    assert (skill.original, skill.canonical) == ("K8s", "kubernetes")


# --- input handling -----------------------------------------------------------------------


async def test_an_empty_list_gives_an_empty_result_without_any_call() -> None:
    fake = FakeLLMProvider()

    assert await make(fake).normalize([]) == []
    assert fake.calls == []


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
async def test_a_blank_skill_is_a_programming_error(blank: str) -> None:
    with pytest.raises(ValueError, match="must not be blank"):
        await make().normalize(["Python", blank])


async def test_duplicates_in_the_input_stay_duplicates_in_the_output() -> None:
    skills = await make().normalize(["K8s", "Kubernetes", "K8s"])

    assert [skill.canonical for skill in skills] == ["kubernetes"] * 3


async def test_the_normalizer_satisfies_the_interface() -> None:
    assert isinstance(make(), SkillNormalizer)


async def test_skills_are_returned_as_valid_skill_models() -> None:
    skills = await make().normalize(["K8s", "Acme Tool"])

    assert all(isinstance(skill, Skill) for skill in skills)
    assert skills[0] == Skill(original="K8s", canonical="kubernetes", resolution="dictionary")


# === the model fallback =====================================================================


async def test_the_model_is_not_asked_when_the_dictionary_knows_everything() -> None:
    fake = FakeLLMProvider()

    skills = await make(fake).normalize(["K8s", "JS", "Yapay Zeka", "Pandas"])

    assert fake.calls == []
    assert {skill.resolution for skill in skills} == {"dictionary"}


async def test_without_a_model_nothing_is_ever_asked() -> None:
    skills = await make(None).normalize(["Çevik Metodolojiler", "Acme Tool"])

    assert {skill.resolution for skill in skills} == {"unchanged"}


async def test_all_unknown_skills_go_out_in_one_batched_call() -> None:
    fake = FakeLLMProvider(NO_MATCH)
    names = ["K8s", "Foo Skill", "Bar Skill", "Çevik Metodolojiler", "JS", "Baz Skill"]

    await make(fake).normalize(names)

    assert len(fake.calls) == 1  # not one call per skill
    skills, _ = question(fake)
    assert skills == ["Foo Skill", "Bar Skill", "Çevik Metodolojiler", "Baz Skill"]  # no known ones


async def test_the_model_only_sees_standard_names_of_general_skills_never_technologies() -> None:
    fake = FakeLLMProvider(NO_MATCH)

    await make(fake).normalize(["Some Unknown Skill"])

    _, standard = question(fake)
    assert sorted(standard) == sorted(entry.canonical for entry in DICTIONARY.general_entries())
    assert {"agile", "teamwork", "machine learning", "english"} <= set(standard)
    assert not {
        "python",
        "java",
        "javascript",
        "kubernetes",
        "pandas",
        "react",
        "sql",
        "aws",
    } & set(standard)


async def test_a_match_to_a_standard_name_is_used_and_marked_as_from_the_model() -> None:
    fake = FakeLLMProvider(match((0, "agile")))

    [skill] = await make(fake).normalize(["Çevik Metodolojiler"])

    assert skill == Skill(original="Çevik Metodolojiler", canonical="agile", resolution="model")


async def test_ids_are_positions_among_the_distinct_unknown_skills() -> None:
    fake = FakeLLMProvider(match((2, "decision making"), (1, "agile")))

    skills = await make(fake).normalize(["Foo Skill", "K8s", "Çevik Metodolojiler", "Karar Alma"])

    assert [skill.canonical for skill in skills] == [
        "foo skill",
        "kubernetes",
        "agile",
        "decision making",
    ]
    assert [skill.resolution for skill in skills] == ["unchanged", "dictionary", "model", "model"]


async def test_the_standard_name_may_be_written_in_any_case() -> None:
    fake = FakeLLMProvider(match((0, "Agile")))

    [skill] = await make(fake).normalize(["Çevik Metodolojiler"])

    assert skill.canonical == "agile" and skill.resolution == "model"


UNSAFE_ANSWERS = [
    ("Polars", "python"),  # a library is not its language (and python is not on the list)
    ("Kubernetes Cluster Management", "kubernetes"),  # technologies are never on the list
    ("Quantum Gardening", "quantum computing"),  # invented standard name
    ("Machine Learning Algorithms", "machine learning"),  # more specific than the standard skill
    ("Deep Learning Models", "deep learning"),
    ("Data", "data science"),  # the start of another name
    ("Çevik Metodolojiler", ""),
    ("Çevik Metodolojiler", "   "),
    ("Çevik Metodolojiler", "not on the list"),
    ("Çevik Metodolojiler", "AGILE ; DROP"),
]


@pytest.mark.parametrize(("name", "answer"), UNSAFE_ANSWERS)
async def test_an_unsafe_answer_is_ignored_and_the_skill_stays_as_written(
    name: str, answer: str
) -> None:
    fake = FakeLLMProvider(match((0, answer)))

    [skill] = await make(fake).normalize([name])

    assert len(fake.calls) == 1
    assert skill.resolution == "unchanged" and skill.canonical == fold(name)


@pytest.mark.parametrize("position", [-1, 1, 7, 100])
async def test_an_answer_for_an_id_that_does_not_exist_is_ignored(position: int) -> None:
    fake = FakeLLMProvider(match((position, "agile")))

    [skill] = await make(fake).normalize(["Çevik Metodolojiler"])

    assert skill.resolution == "unchanged"


async def test_when_an_id_is_answered_twice_the_first_answer_counts() -> None:
    fake = FakeLLMProvider(match((0, "agile"), (0, "scrum")))

    [skill] = await make(fake).normalize(["Çevik Metodolojiler"])

    assert skill.canonical == "agile"


async def test_the_same_unknown_skill_written_twice_is_asked_once_and_matched_twice() -> None:
    fake = FakeLLMProvider(match((0, "agile")))

    skills = await make(fake).normalize(
        ["Çevik Metodolojiler", "çevik-metodolojiler", "ÇEVİK METODOLOJİLER"]
    )

    assert question(fake)[0] == ["Çevik Metodolojiler"]
    assert [skill.canonical for skill in skills] == ["agile"] * 3
    assert [skill.original for skill in skills][1] == "çevik-metodolojiler"


async def test_skills_without_latin_letters_are_never_sent_to_the_model() -> None:
    fake = FakeLLMProvider()

    [skill] = await make(fake).normalize(["日本語"])

    assert fake.calls == [] and skill.resolution == "unchanged"


async def test_an_empty_answer_leaves_every_skill_unchanged() -> None:
    fake = FakeLLMProvider(NO_MATCH)

    skills = await make(fake).normalize(["Foo Skill", "Bar Skill"])

    assert [skill.resolution for skill in skills] == ["unchanged", "unchanged"]


# --- answers are remembered ----------------------------------------------------------------


async def test_a_match_is_remembered_and_not_asked_again() -> None:
    fake = FakeLLMProvider(match((0, "agile")))
    normalizer = make(fake)

    first = await normalizer.normalize(["Çevik Metodolojiler"])
    second = await normalizer.normalize(["çevik metodolojiler", "K8s"])

    assert len(fake.calls) == 1
    assert first[0].canonical == second[0].canonical == "agile"


async def test_no_match_is_remembered_too_so_in_house_tools_are_asked_only_once() -> None:
    fake = FakeLLMProvider(NO_MATCH)
    normalizer = make(fake)

    await normalizer.normalize(["Acme Internal Tool"])
    await normalizer.normalize(["ACME internal-tool"])

    assert len(fake.calls) == 1


async def test_only_new_names_are_asked_when_some_are_remembered() -> None:
    fake = FakeLLMProvider(NO_MATCH, NO_MATCH)
    normalizer = make(fake)

    await normalizer.normalize(["Foo Skill"])
    await normalizer.normalize(["Foo Skill", "Bar Skill"])

    assert question(fake, 1)[0] == ["Bar Skill"]


async def test_the_memory_is_bounded_and_forgets_the_oldest_answer() -> None:
    fake = FakeLLMProvider(NO_MATCH, NO_MATCH, NO_MATCH, NO_MATCH)
    normalizer = make(fake, cache_size=2)

    await normalizer.normalize(["Aaa Skill", "Bbb Skill", "Ccc Skill"])  # Aaa is forgotten
    await normalizer.normalize(["Bbb Skill", "Ccc Skill"])  # both remembered: no call
    assert len(fake.calls) == 1
    await normalizer.normalize(["Aaa Skill"])  # forgotten: asked again

    assert len(fake.calls) == 2 and question(fake, 1)[0] == ["Aaa Skill"]


# --- the model can fail without breaking anything -------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        LLMUnavailableError("down"),
        LLMTimeoutError("slow"),
        LLMRateLimitError("busy"),
        LLMConfigurationError("bad key"),
        LLMParsingError("garbage"),
    ],
    ids=lambda error: type(error).__name__,
)
async def test_a_failing_model_never_breaks_normalization(error: Exception) -> None:
    fake = FakeLLMProvider(error)

    skills = await make(fake).normalize(["K8s", "Çevik Metodolojiler", "Acme Tool"])

    assert [skill.canonical for skill in skills] == [
        "kubernetes",
        "çevik metodolojiler",
        "acme tool",
    ]
    assert [skill.resolution for skill in skills] == ["dictionary", "unchanged", "unchanged"]


async def test_a_failed_call_is_not_remembered_so_the_next_request_tries_again() -> None:
    fake = FakeLLMProvider(LLMUnavailableError("down"), match((0, "agile")))
    normalizer = make(fake)

    first = await normalizer.normalize(["Çevik Metodolojiler"])
    second = await normalizer.normalize(["Çevik Metodolojiler"])

    assert first[0].resolution == "unchanged"
    assert second[0].canonical == "agile" and len(fake.calls) == 2


async def test_a_failure_keeps_the_answers_that_were_remembered() -> None:
    fake = FakeLLMProvider(match((0, "agile")), LLMTimeoutError("slow"))
    normalizer = make(fake)
    await normalizer.normalize(["Çevik Metodolojiler"])

    skills = await normalizer.normalize(["Çevik Metodolojiler", "Foo Skill"])

    assert [skill.canonical for skill in skills] == ["agile", "foo skill"]


# --- bounded cost ---------------------------------------------------------------------------


async def test_at_most_the_configured_number_of_names_goes_into_one_call() -> None:
    fake = FakeLLMProvider(NO_MATCH, NO_MATCH, NO_MATCH)
    names = [f"Skill {letter}" for letter in "ABCDE"]
    normalizer = make(fake, max_model_terms=2)

    skills = await normalizer.normalize(names)

    assert question(fake, 0)[0] == ["Skill A", "Skill B"]
    assert [skill.resolution for skill in skills] == ["unchanged"] * 5  # nothing is lost
    await normalizer.normalize(names)  # the first two are remembered: the next two are asked
    assert question(fake, 1)[0] == ["Skill C", "Skill D"]


# --- privacy ---------------------------------------------------------------------------------


async def test_skill_names_are_never_logged(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    secret = "SECRET-SKILL-NAME-7431"
    fake = FakeLLMProvider(match((0, "agile")), LLMUnavailableError("down"))
    normalizer = make(fake)

    with caplog.at_level(logging.DEBUG):
        await normalizer.normalize([secret, "Çevik Metodolojiler", "K8s"])
        await normalizer.normalize([f"{secret} two"])

    output = log_stream.getvalue() + caplog.text
    assert "skills_normalized skills=3 dictionary=1 model=1 unchanged=1" in output
    assert "skills_model terms=2 accepted=1 rejected=0 skipped=0" in output
    assert "skills_model_failed terms=1" in output
    for private in (secret, "Çevik", "Metodolojiler", "kubernetes"):
        assert private not in output

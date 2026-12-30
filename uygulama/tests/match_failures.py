"""The failure set of the matching (S8-1): what went wrong in manual runs, as synthetic data.

Every case here comes from a real manual run of the page, reduced to numbers and invented skill
names: no real person, CV or posting. Two kinds:

* ``MANUAL_RUNS``: one CV and one posting gave five different scores because the model read the
  posting a little differently each time. ``tests/test_scoring_penalty_curve.py`` and
  ``tests/test_match_failure_set.py`` hold the checks.
* ``NEAR_MATCHES``: a skill the CV has under one name and the posting asks for under another that
  a person reads as the same, or must not read as the same. S8-2 fixes them through the
  dictionary, the phrase rule of the matcher and the judge (``tests/test_near_matches.py``), and
  ``tests/live/test_match_stability_live.py`` shows whether the real model and embeddings get
  them right.
* ``REQUIREMENT_TYPES``: items of a posting that were offered as "skills you lack" although they
  are not skills (S8-2): a degree, a portfolio, a hackathon, a spoken language.

A case is added here when a manual run finds a new one, with what the right answer is.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ManualRun:
    """What one analysis of the same CV and posting found (the log line ``scored ...``)."""

    name: str
    mandatory_total: int
    mandatory_met: int
    preferred_total: int
    preferred_met: int
    score_then: int


MANUAL_RUNS = (
    ManualRun("run 1", 11, 8, 12, 7, 40),
    ManualRun("run 2: the zero", 12, 6, 12, 7, 0),
    ManualRun("run 3", 12, 8, 12, 8, 27),
    ManualRun("run 4: the best reading", 13, 13, 12, 11, 98),
    ManualRun("run 5: one skill missing", 12, 11, 12, 12, 79),
)


@dataclass(frozen=True)
class NearMatch:
    """A CV skill and a requirement that a person reads as the same thing."""

    cv_skill: str
    requirement: str
    should_match: bool
    why: str


NEAR_MATCHES: tuple["NearMatch", ...] = (
    NearMatch(
        "CLTV Modelleme",
        "CLTV modellerinde gelişim",
        True,
        "reported in a manual run: the requirement is the CV skill with a Turkish ending and a "
        "word of experience, and it scored about 0%",
    ),
    NearMatch(
        "CLTV Modelleme",
        "CLTV",
        True,
        "the same skill, in short",
    ),
)

NEAR_MATCHES += (
    NearMatch(
        "CLTV Modelleme",
        "Müşteri yaşam boyu değeri",
        True,
        "the Turkish words for the same metric: the dictionary knows them",
    ),
    NearMatch(
        "CLV",
        "Customer Lifetime Value",
        True,
        "the abbreviation and its English name",
    ),
    NearMatch(
        "RFM Segmentasyonu",
        "RFM analizi ve müşteri segmentasyonu deneyimi",
        True,
        "a longer phrase that contains the distinctive word of the CV skill",
    ),
    NearMatch(
        "Python",
        "Python ile veri analizi",
        True,
        "the requirement is the CV skill plus generic words",
    ),
    NearMatch(
        "Excel'de",
        "Microsoft Excel",
        True,
        "a Turkish ending after an apostrophe, and the full product name",
    ),
    NearMatch(
        "Java",
        "JavaScript",
        False,
        "two different skills: a prefix is not a match",
    ),
    NearMatch(
        "Java",
        "Java Spring",
        False,
        "the extra word is a skill of its own that the CV does not show",
    ),
    NearMatch(
        "SQL",
        "SQL Server administration",
        False,
        "the CV skill covers only a part of the requirement",
    ),
    NearMatch(
        "Veri Analizi",
        "Veri Madenciliği",
        False,
        "only a generic word is shared",
    ),
    NearMatch(
        "R",
        "R analizi",
        False,
        "a one-letter name is not a distinctive word, even beside a generic one",
    ),
    NearMatch(
        "SQL",
        "SQL Reporting",
        False,
        "the CV skill covers exactly half of the requirement: more than half is needed",
    ),
    NearMatch(
        "Machine Learning",
        "Machine Learning TensorFlow",
        False,
        "the CV skill covers most of it, but the rest is a skill of its own that the CV lacks",
    ),
    NearMatch(
        "Dart",
        "Dartboard",
        False,
        "a short word is only itself: no prefix match under five letters",
    ),
    NearMatch(
        "R",
        "R ile istatistik",
        False,
        "a one-letter name has no distinctive word",
    ),
)


@dataclass(frozen=True)
class TypedItem:
    """One item as a posting lists it, and the type it must be read as."""

    text: str
    kind: str  # "skill", "language" or "other"
    why: str


REQUIREMENT_TYPES = (
    TypedItem("Bilgisayar Mühendisliği öğrencisi", "other", "a student status"),
    TypedItem("Kaggle portföyü", "other", "a portfolio"),
    TypedItem("Hackathon deneyimi", "other", "a competition"),
    TypedItem("Bachelor's degree in Computer Science", "other", "a degree"),
    TypedItem("Lisans mezunu", "other", "a degree"),
    TypedItem("3+ years of experience", "other", "years are the experience check"),
    TypedItem("B2 Almanca", "language", "a language with a level"),
    TypedItem("İngilizce", "language", "a spoken language"),
    TypedItem("Fluent English", "language", "a language with a level word"),
    TypedItem("Python", "skill", "a skill"),
    TypedItem("Experience with Python", "skill", "experience with a tool is a skill"),
    TypedItem("LLM uygulamaları", "skill", "a skill"),
    TypedItem("Go", "skill", "a programming language, not a spoken one"),
    TypedItem("Almanca konuşabilen Python geliştirici", "skill", "a phrase, not just a language"),
)

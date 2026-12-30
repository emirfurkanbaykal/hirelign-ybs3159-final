"""The language of the results follows the job posting (automatic), unless one is chosen."""

from typing import Any

import httpx2
import pytest

from frontend import flow
from frontend.languages import MIN_WORDS_TO_DETECT, detect_language
from tests.frontend_helpers import FakeBackend, analysis_body, optimize_body
from tests.test_frontend_app import button
from tests.test_frontend_results_app import go

ENGLISH = (
    "We are looking for a Data Scientist with strong experience in Python and machine learning. "
    "You will work with our team to build and test models for our customers."
)
TURKISH = (
    "Yeni yapay zeka araçlarını ve güncel araştırma makalelerini inceleyip ekiple paylaşmak. "
    "Python programlama diline ve temel veri yapılarına hakim olan adaylar aranmaktadır."
)
JOB_TAB = 2


@pytest.mark.parametrize(
    ("text", "language"),
    [
        (ENGLISH, "en"),
        (TURKISH, "tr"),
        ("Aranan Nitelikler: Python ve SQL bilen, ekip çalışmasına yatkın, İngilizce bilen", "tr"),
        ("Requirements: strong Python, SQL and a degree in computer science or statistics", "en"),
        ("", None),
        ("Python", None),
        (
            "Senior Data Engineer Python Spark Kafka Airflow dbt Snowflake AWS Terraform Docker",
            None,
        ),
    ],
)
def test_detect_language(text: str, language: str | None) -> None:
    assert detect_language(text) == language


def test_a_text_too_short_to_tell_is_not_guessed() -> None:
    assert detect_language(" ".join(["the"] * (MIN_WORDS_TO_DETECT - 1))) is None
    assert detect_language(" ".join(["the"] * MIN_WORDS_TO_DETECT)) == "en"


def test_a_tie_is_not_guessed() -> None:
    assert detect_language("the and ve ile python spark kafka airflow dbt") is None


def test_automatic_follows_the_posting_and_a_choice_wins() -> None:
    state: flow.State = {}
    flow.init_state(state)
    assert flow.result_language(state) == "tr"  # nothing known yet: the default

    flow.note_job_language(state, ENGLISH)
    state[flow.RESULT_LANGUAGE] = flow.LANGUAGE_AUTO
    assert flow.result_language(state) == "en"
    state[flow.RESULT_LANGUAGE] = "tr"
    assert flow.result_language(state) == "tr"

    flow.note_job_language(state, "x")  # a text that cannot be told: back to the default
    state[flow.RESULT_LANGUAGE] = flow.LANGUAGE_AUTO
    assert flow.result_language(state) == "tr"


def test_only_a_language_code_is_kept_of_the_posting() -> None:
    state: flow.State = {}
    flow.init_state(state)

    flow.note_job_language(state, ENGLISH)

    assert state[flow.JOB_LANGUAGE] == "en"


def page(monkeypatch: pytest.MonkeyPatch, text: str, choice: str | None = None) -> tuple[Any, Any]:
    backend = FakeBackend()
    backend.analyze_answer = lambda: httpx2.Response(200, json=analysis_body(80, "GREEN", gaps=[]))
    backend.optimize_answer = lambda: httpx2.Response(200, json=optimize_body())
    at, backend = go(monkeypatch, backend)
    if choice:
        at.sidebar.selectbox[0].select(choice).run()
    at.tabs[JOB_TAB].text_area[0].set_value(text).run()
    button(at, "Analyze Match").click().run()
    return at, backend


def test_an_english_posting_gets_an_english_analysis_and_cover_letter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at, backend = page(monkeypatch, ENGLISH)
    button(at, "Optimize My CV").click().run()

    assert backend.analyze_bodies[-1]["language"] == "en"
    assert backend.optimize_bodies[-1]["language"] == "en"


def test_a_turkish_posting_gets_turkish(monkeypatch: pytest.MonkeyPatch) -> None:
    _at, backend = page(monkeypatch, TURKISH)

    assert backend.analyze_bodies[-1]["language"] == "tr"


def test_a_chosen_language_wins_over_the_posting(monkeypatch: pytest.MonkeyPatch) -> None:
    _at, backend = page(monkeypatch, ENGLISH, choice="tr")

    assert backend.analyze_bodies[-1]["language"] == "tr"


def test_the_accented_letters_count_a_little_but_not_more_than_the_words() -> None:
    mostly_english = "the and with Çağrı Şule Gül Özge plus project manager"
    mostly_turkish = (
        "Öğrenci mühendis çözümleri görevlendirilecek şirketimizde yüksek sorumluluk üstlenecek"
    )

    assert detect_language(mostly_english) == "en"
    assert detect_language(mostly_turkish) == "tr"


def test_signing_out_forgets_the_language_of_the_posting() -> None:
    state: flow.State = {}
    flow.init_state(state)
    flow.note_job_language(state, ENGLISH)

    flow.sign_out(state)

    assert state[flow.JOB_LANGUAGE] is None

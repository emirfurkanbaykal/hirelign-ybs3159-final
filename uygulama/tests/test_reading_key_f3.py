"""F3-AC-21: K2-11, the cache keys ignore invisible characters and Unicode forms."""

import unicodedata

from app.core.config import Settings
from app.services.job_posting.cache import reading_key
from app.services.match.analysis_cache import analysis_key

CLEAN = "Aranan nitelikler: Python geliştirici, Power BI ve SQL bilgisi. Örnek Veri A.Ş."
INVISIBLE = CLEAN.replace("Python ", "Python\u200b ").replace("Power", "Pow\u200ber\ufeff")
NFD = unicodedata.normalize("NFD", CLEAN)


def test_f3_ac21_zero_width_characters_do_not_change_the_reading_key() -> None:
    assert INVISIBLE != CLEAN
    assert reading_key(INVISIBLE) == reading_key(CLEAN)


def test_f3_ac21_nfd_and_nfc_give_one_reading_key() -> None:
    assert NFD != CLEAN
    assert reading_key(NFD) == reading_key(CLEAN)


def test_f3_ac21_the_analysis_key_follows() -> None:
    settings = Settings(_env_file=None)

    def key(text: str) -> object:
        return analysis_key(
            user_id="kullanici-1",
            evidence_version="3f9a0c1d2e4b5a6f",
            job_text=text,
            language="tr",
            settings=settings,
        )

    assert key(INVISIBLE) == key(CLEAN) == key(NFD)


def test_f3_ac21_different_words_still_give_different_keys() -> None:
    assert reading_key(CLEAN) != reading_key(CLEAN.replace("Python", "Rust"))

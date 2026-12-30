"""F2-AC-13: the main domain of a page (public-suffix rules for the sites we read)."""

import pytest

from app.services.match.domain import registrable_domain


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("tr.linkedin.com", "linkedin.com"),
        ("www.kariyer.net", "kariyer.net"),
        ("isyeri.com.tr", "isyeri.com.tr"),
        ("www.isyeri.com.tr", "isyeri.com.tr"),
        ("jobs.ornek.co.uk", "ornek.co.uk"),
        ("kariyer.net", "kariyer.net"),
        ("WWW.Indeed.com", "indeed.com"),
        ("web", "web"),
        ("unknown", "unknown"),
    ],
)
def test_registrable_domain(given: str, expected: str) -> None:
    assert registrable_domain(given) == expected

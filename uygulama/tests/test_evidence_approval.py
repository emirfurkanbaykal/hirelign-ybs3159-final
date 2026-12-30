"""The version of a saved CV (``bank_version``): the same content, the same version."""

import re

from app.services.evidence.approval import bank_version
from tests.evidence_helpers import can_cv


def test_bank_version_changes_only_with_content() -> None:
    first, same, other = can_cv(), can_cv(), can_cv()
    assert bank_version(first) == bank_version(same)
    assert re.fullmatch(r"[0-9a-f]{16}", bank_version(first))

    other.skills.technical_skills.remove("SQL")
    assert bank_version(other) != bank_version(first)

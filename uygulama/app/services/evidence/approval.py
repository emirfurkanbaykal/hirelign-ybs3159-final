"""The version of a saved CV (pure): a new version is a new analysis."""

import hashlib
import json

from app.schemas.cv import CV


def bank_version(cv: CV) -> str:
    """16 hex characters of the SHA-256 of the canonical JSON of ``cv``."""
    canonical = json.dumps(
        cv.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]

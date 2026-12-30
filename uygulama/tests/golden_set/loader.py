"""Loading the golden set file."""

from functools import lru_cache
from pathlib import Path

from tests.golden_set.schema import GoldenSet

DEFAULT_DATASET_PATH = Path(__file__).with_name("golden_set.json")


def load_golden_set(path: Path | None = None) -> GoldenSet:
    """Read and validate a golden set file (the bundled one by default).

    Raises:
        OSError: If the file cannot be read.
        pydantic.ValidationError: If the file does not match the schema.
    """
    return GoldenSet.model_validate_json((path or DEFAULT_DATASET_PATH).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def bundled_golden_set() -> GoldenSet:
    """The bundled golden set, loaded once (models are immutable, so sharing is safe)."""
    return load_golden_set()

"""A short memory of whole analyses, so the same posting twice costs one model call (F2, M3).

The key holds everything the answer depends on (the candidate, the bank version, the posting
reading key, the language, the models, the thresholds, every prompt version, the synonym
dictionary, the loss version), built in one place: :func:`analysis_key`. Change any of them and the
old answer is not given back.

Memory of the process only, nothing is written to a disk, at most ``max_entries`` answers, each
forgotten after ``ttl_seconds``. The posting text is hashed, never stored; nothing is logged.
"""

import hashlib
import json
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from functools import lru_cache
from typing import Final, NewType

from app.core.config import Settings
from app.schemas.decisions import SavedDecisions
from app.schemas.mine import AnalyzeMineResponse
from app.services.job_posting.cache import reading_key
from app.services.judge.prompts import PROMPT_VERSION as JUDGE_PROMPT_VERSION
from app.services.scoring.loss import LOSS_VERSION
from app.services.skills.dictionary import DICTIONARY_PATH
from app.services.skills.prompts import PROMPT_VERSION as SKILL_PROMPT_VERSION

AnalysisCacheKey = NewType("AnalysisCacheKey", str)

# The settings that can change a score, a label or a line of the answer. A test checks that every
# setting whose name starts with a scoring prefix is here or in EXCLUDED_SETTINGS.
KEY_SETTINGS: Final = (
    "approved_threshold",
    "embedding_model",
    "job_posting_context_filter",
    "llm_max_output_tokens",
    "llm_model",
    "llm_provider",
    "llm_temperature",
    "locked_threshold",
    "match_judge_enabled",
    "match_judge_max_requirements",
    "match_judge_max_skills",
    "missing_mandatory_max_points",
    "missing_mandatory_points",
    "missing_preferred_max_points",
    "missing_preferred_points",
    "partial_credit_floor",
    "partial_credit_max",
    "semantic_match_threshold",
    "skill_llm_fallback_enabled",
    "skill_llm_max_terms",
    "stuffing_max_density",
    "stuffing_max_mentions_per_position",
    "stuffing_max_penalty",
    "stuffing_penalty_points",
    "surface_evidenced_skills",
)
# Left out on purpose: they change speed, cost or retries, never an answer that is given.
EXCLUDED_SETTINGS: Final = (
    "embedding_batch_size",  # how the embeddings are sent, not what they are
    "embedding_cache_size",  # memory size
    "llm_max_retries",  # retries until a valid answer; a valid answer is the same
    "llm_retry_base_delay_seconds",
    "llm_timeout_seconds",
    "llm_zdr_confirmed",  # a contract flag
    "match_timeout_seconds",  # a deadline: a late answer is an error, never cached
)


@lru_cache
def _synonyms_digest() -> str:
    """A short digest of the synonym dictionary file."""
    return hashlib.sha256(DICTIONARY_PATH.read_bytes()).hexdigest()[:16]


def model_basis(settings: Settings) -> list[object]:
    """The prompts, the dictionary and the settings a decision of the model depends on."""
    dump = settings.model_dump(mode="json", include=set(KEY_SETTINGS))
    return [
        JUDGE_PROMPT_VERSION,
        SKILL_PROMPT_VERSION,
        _synonyms_digest(),
        LOSS_VERSION,
        {name: dump[name] for name in KEY_SETTINGS},
    ]


def analysis_key(
    *,
    user_id: str,
    evidence_version: str,
    job_text: str,
    language: str,
    settings: Settings,
) -> AnalysisCacheKey:
    """The key of one analysis. The reading key already holds the reading prompt version."""
    parts = [
        user_id,
        evidence_version,
        reading_key(job_text),
        language,
        *model_basis(settings),
    ]
    encoded = json.dumps(parts, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return AnalysisCacheKey(hashlib.sha256(encoded.encode()).hexdigest())


class AnalysisCache:
    """The last analyses, by key. Answers go in and out as copies; safe between threads."""

    def __init__(
        self,
        *,
        max_entries: int,
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create the cache.

        Raises:
            ValueError: ``max_entries`` is below 1 or ``ttl_seconds`` is not finite and above 0.
        """
        if max_entries < 1:
            raise ValueError("an analysis cache holds at least one entry")
        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("the time to live must be finite and above 0")
        self._max_entries = max_entries
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        # key -> (made at, user, answer, what the model decided for it)
        self._entries: OrderedDict[
            str, tuple[float, str, AnalyzeMineResponse, SavedDecisions | None]
        ] = OrderedDict()

    def _sweep(self) -> None:
        """Drop what is too old (the caller holds the lock)."""
        now = self._clock()
        for key in [k for k, (made, _, _, _) in self._entries.items() if now - made >= self._ttl]:
            del self._entries[key]

    def get(self, key: AnalysisCacheKey) -> AnalyzeMineResponse | None:
        """A copy of the answer marked ``cache_hit``, or ``None`` (never made, or too old)."""
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            made_at, _, response, _ = entry
            if self._clock() - made_at >= self._ttl:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return response.model_copy(deep=True, update={"cache_hit": True})

    def decisions(
        self, user_id: str, basis: str, cv_version: str | None = None
    ) -> SavedDecisions | None:
        """What the model decided in this person's last analysis with this basis (and CV)."""
        with self._lock:
            self._sweep()
            for _, owner, _, decided in reversed(self._entries.values()):
                if (
                    owner == user_id
                    and decided is not None
                    and decided.basis == basis
                    and cv_version in (None, decided.cv_version)
                ):
                    return decided  # frozen; its reader copies it
        return None

    def put(
        self,
        key: AnalysisCacheKey,
        response: AnalyzeMineResponse,
        *,
        user_id: str,
        decisions: SavedDecisions | None = None,
    ) -> None:
        """Keep a copy of the answer (stored with ``cache_hit`` false), marked with its user."""
        stored = response.model_copy(deep=True, update={"cache_hit": False})
        with self._lock:
            self._sweep()
            self._entries[key] = (self._clock(), user_id, stored, decisions)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def forget_user(self, user_id: str) -> None:
        """Forget every answer of one person (their data was taken out)."""
        with self._lock:
            for key in [k for k, (_, owner, _, _) in self._entries.items() if owner == user_id]:
                del self._entries[key]

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def clear(self) -> None:
        """Forget everything."""
        with self._lock:
            self._entries.clear()


def build_analysis_cache(settings: Settings) -> AnalysisCache | None:
    """The memory of analyses the process shares, or ``None`` when it is switched off."""
    if settings.analysis_cache_entries == 0:
        return None
    return AnalysisCache(
        max_entries=settings.analysis_cache_entries,
        ttl_seconds=settings.analysis_cache_ttl_seconds,
    )

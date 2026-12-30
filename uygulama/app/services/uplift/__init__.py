"""Re-scoring and uplift: ``build_optimization_pipeline`` (score, tailor, re-score)."""

from app.services.uplift.factory import build_optimization_pipeline
from app.services.uplift.pipeline import OptimizationPipeline
from app.services.uplift.stuffing import (
    DEFAULT_STUFFING,
    StuffingConfig,
    detect_keyword_stuffing,
)
from app.services.uplift.surfacing import surface_evidenced_skills
from app.services.uplift.uplift import UpliftService, build_uplift

__all__ = [
    "DEFAULT_STUFFING",
    "OptimizationPipeline",
    "StuffingConfig",
    "UpliftService",
    "build_optimization_pipeline",
    "build_uplift",
    "detect_keyword_stuffing",
    "surface_evidenced_skills",
]

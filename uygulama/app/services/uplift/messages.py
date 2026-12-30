"""The sentence that tells the user what the optimization gained, in Turkish or English."""

from collections.abc import Sequence

from app.core.phrasing import Language, join_names
from app.schemas.uplift import StuffingReport


def _points(delta: int) -> str:
    return f"{delta:+d}" if delta else "0"


def build_message(
    original: int,
    optimized: int,
    delta: int,
    stuffing: StuffingReport,
    surfaced: Sequence[str],
    language: Language,
) -> str:
    """One short paragraph: the two scores, the difference in points, and what explains it."""
    turkish = language == "tr"
    if turkish:
        if delta == 0:
            parts = [f"Uyum skorun değişmedi (%{original}): 0 puan."]
        else:
            parts = [f"Uyum skorun %{original} → %{optimized}: {_points(delta)} puan."]
        if surfaced:
            parts.append(
                "Beceriler bölümüne, deneyim metninde zaten geçen şu beceriler eklendi: "
                f"{join_names(surfaced, language)}."
            )
        if stuffing.detected:
            names = join_names([item.keyword for item in stuffing.keywords], language)
            parts.append(
                f"Aşırı anahtar kelime tekrarı bulundu ({names}); {stuffing.penalty} puan düşüldü."
            )
    else:
        if delta == 0:
            parts = [f"Your match score did not change ({original}%): 0 points."]
        else:
            parts = [
                f"Your match score went from {original}% to {optimized}%: {_points(delta)} points."
            ]
        if surfaced:
            parts.append(
                "Skills your experience already names were added to the skills section: "
                f"{join_names(surfaced, language)}."
            )
        if stuffing.detected:
            names = join_names([item.keyword for item in stuffing.keywords], language)
            parts.append(
                f"Unnatural keyword repetition was found ({names}); {stuffing.penalty} points were "
                "taken off."
            )
    return " ".join(parts)

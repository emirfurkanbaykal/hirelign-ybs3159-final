"""Small text helpers shared by all layers."""

import unicodedata


def fold(text: str) -> str:
    """Normalize text for comparison: Unicode form, case and whitespace.

    Turkish ``ı``/``İ`` and plain ``i``/``I`` count as the same letter, so a heading written
    in capitals (``ÖRNEK TEKNOLOJİ``) still matches ``Örnek Teknoloji``. Line breaks and runs
    of spaces become single spaces. Other letters (``ş``, ``ğ``, ``ü``...) are kept apart on
    purpose: ``çalışma`` and ``calisma`` are different words.
    """
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = folded.replace("\u0307", "").replace("ı", "i")  # dot above, dotless i
    return " ".join(folded.split())


def ascii_fold(text: str) -> str:
    """Lowercase ``text`` and drop accents and Turkish marks (``ş`` -> ``s``, ``â`` -> ``a``)."""
    decomposed = unicodedata.normalize("NFKD", fold(text))
    return "".join(char for char in decomposed if not unicodedata.combining(char))

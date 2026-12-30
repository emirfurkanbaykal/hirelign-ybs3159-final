"""A sentence the model gave where a short item belongs is cut to size, not a reason to fail.

"İş analizi, veri analizi, raporlama veya süreç geliştirme alanlarında deneyim sahibi" is one line
of a real posting. The model copied it whole, three times out of three, and the whole reading was
refused for one item. A long skill that is a list becomes its parts (one of them is enough when the
list says "or"); a long other requirement is cut at a word. The grounding check still looks every
part up in the posting. What cannot be cut (one endless word) is left, and refused as before.

An item of more than ``MAX_SKILL_WORDS`` words is long too, even under the limit of characters:
"Certified in Design Thinking Practices, UX, and CX concepts (preferably)" cost a whole reading. A
certificate goes to the other requirements as written, and the words that only introduce a skill
("Understanding of the ...") are dropped. A sentence that is neither is left for the parser, which
asks the model again (see :mod:`app.services.job_posting.plausibility`).
"""

import re
from typing import Any

_PARTS = re.compile(r"\s*[,;]\s*|\s+(?:ve|veya|ya da|and|or)\s+", re.IGNORECASE)
_OR = re.compile(r"\s(?:veya|ya da|or)\s", re.IGNORECASE)
_TAIL = re.compile(
    r"\s+(?:alan|konu)(?:lar)?(?:ında|sında|unda|larında)\b.*$"
    r"|\s+(?:deneyimi?|tecrübesi?|bilgisi?|bilgi|becerisi|becerileri)\s+"
    r"(?:sahibi|sahip|olan|güçlü|gelişmiş|yüksek)\b.*$",
    re.IGNORECASE,
)
_MAX_PART_WORDS = 6
MAX_SKILL_WORDS = 8  # a longer item is a sentence, not the name of a skill
_MAX_OTHERS = 20  # a certificate is not moved into a full list: that would refuse the reading
_CERTIFICATE = re.compile(r"\W*(?:certified|certifications?|certificates?|sertifika\w*)\b", re.I)
_LEAD_IN = re.compile(
    r"\W*(?:(?:strong|good|solid|proven|demonstrated|hands-on|practical|working|basic|deep|in-depth"
    r"|excellent|extensive|previous|prior)\s+)*(?:understanding|knowledge|experience|familiarity"
    r"|proficiency|expertise)\s+(?:of|in|with)\s+(?:the\s+)?",
    re.IGNORECASE,
)


def _parts(item: str) -> list[str]:
    """The short names in a long item; empty if it is not a list of them."""
    names = [part.strip(" .") for part in _PARTS.split(_TAIL.sub("", item.strip()))]
    names = [name for name in names if name]
    if len(names) < 2 or any(len(name.split()) > _MAX_PART_WORDS for name in names):
        return []
    return names


def _cut(item: str, limit: int) -> str:
    """The beginning of ``item`` up to a word, at most ``limit`` characters."""
    head = item[: limit + 1].rsplit(" ", 1)[0].rstrip(" ,;")
    return head if len(head) <= limit else item


def is_sentence(item: str) -> bool:
    """Whether an item of a skill list has too many words to be the name of a skill."""
    return len(item.split()) > MAX_SKILL_WORDS


def _shorter(item: str, max_skill: int) -> list[str]:
    """The short names a long item stands for; empty if they cannot be told."""
    names = _parts(item) if len(item) > max_skill else []
    if names:
        return names
    lead = _LEAD_IN.match(item)
    if lead is None:
        return []
    rest = item[lead.end() :].strip()
    if rest and len(rest) <= max_skill and not is_sentence(rest):
        return [rest]
    return _parts(rest)


def cut_to_size(data: Any, *, max_skill: int, max_other: int) -> Any:
    """The raw answer with its long items cut; anything that is not an answer is given back."""
    if not isinstance(data, dict):
        return data
    result = dict(data)
    groups: list[dict[str, Any]] = []
    given = result.get("other_requirements", [])
    room = _MAX_OTHERS - len(given) if isinstance(given, list) else 0
    certificates: list[str] = []
    for name in ("mandatory_skills", "preferred_skills", "soft_skills"):
        items = result.get(name)
        if not isinstance(items, list):
            continue
        kept: list[Any] = []
        for item in items:
            if not isinstance(item, str) or not (len(item) > max_skill or is_sentence(item)):
                kept.append(item)
                continue
            if _CERTIFICATE.match(item) and len(certificates) < room:
                certificates.append(item)
                continue
            names = _shorter(item, max_skill)
            kept.extend(names or [item])
            if len(names) > 1 and name != "soft_skills" and _OR.search(item):
                groups.append({"options": names, "open_ended": False})
        result[name] = kept
    if certificates:
        result["other_requirements"] = [*given, *certificates]
    others = result.get("other_requirements")
    if isinstance(others, list):
        result["other_requirements"] = [
            _cut(item, max_other) if isinstance(item, str) and len(item) > max_other else item
            for item in others
        ]
    if groups and isinstance(result.get("skill_alternatives", []), list):
        result["skill_alternatives"] = [*result.get("skill_alternatives", []), *groups]
    return result

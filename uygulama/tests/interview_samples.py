"""What a model that works answers for interview practice (used by the tests and the demo)."""

import json
import re
from typing import Any

_POINTS = re.compile(r"BEGIN REFERENCE POINTS =====\n(.*?)\n===== END REFERENCE POINTS", re.DOTALL)


def reference_points(user_message: str) -> list[str]:
    """The reference points a feedback request carries (the demo model answers one per point)."""
    found = _POINTS.search(user_message)
    return list(json.loads(found.group(1))) if found else []


def questions_answer(language: str = "tr") -> dict[str, Any]:
    if language == "en":
        return {
            "questions": [
                {"kind": "concept", "level": "mid", "question": "What is the difference between a process and a thread?", "points": ["a process has its own memory", "threads of a process share memory", "threads are cheaper to start", "shared memory needs synchronisation"]},
                {"kind": "scenario", "level": "senior", "question": "A nightly job suddenly takes three times longer. How do you find out why?", "points": ["compare with the last good run", "measure before changing anything", "check the data volume and the slowest step", "verify the fix with a new measurement"]},
                {"kind": "practical", "level": "junior", "question": "How do you reverse a list without changing the original?", "points": ["make a copy or use a reversed view", "name the cost: a copy needs memory"]},
            ]
        }  # fmt: skip
    return {
        "questions": [
            {"kind": "concept", "level": "mid", "question": "Süreç (process) ile iş parçacığı (thread) arasındaki fark nedir?", "points": ["süreç kendi belleğine sahiptir", "bir sürecin thread'leri belleği paylaşır", "thread başlatmak daha ucuzdur", "paylaşılan bellek için senkronizasyon gerekir"]},
            {"kind": "scenario", "level": "senior", "question": "Her gece çalışan bir iş birden üç kat yavaşladı. Nedenini nasıl bulursun?", "points": ["son iyi çalışmayla karşılaştırırsın", "değiştirmeden önce ölçersin", "veri hacmine ve en yavaş adıma bakarsın", "çözümü yeni bir ölçümle doğrularsın"]},
            {"kind": "practical", "level": "junior", "question": "Bir listeyi, özgün listeyi değiştirmeden nasıl ters çevirirsin?", "points": ["kopya alırsın veya ters görünüm kullanırsın", "bedelini söylersin: kopya bellek kullanır"]},
        ]
    }  # fmt: skip


def feedback_answer(points: int = 4) -> dict[str, Any]:
    """Feedback for an answer that covers the first half of the reference points."""
    checks = [
        {
            "covered": index < (points + 1) // 2,
            "note": "Cevapta var." if index < (points + 1) // 2 else "Cevapta yok: ekle.",
        }
        for index in range(points)
    ]
    return {
        "points": checks,
        "strengths": ["Somut bir örnek seçmişsin.", "Cevabın düzenli."],
        "improvements": ["Eksik noktaları ekle.", "Bir örnekle destekle."],
        "overall": 3,
        "outline": [
            "Önce tanımı söyle.",
            "Sonra farkı bir örnekle göster.",
            "Eksik: [kendi işinden kısa bir örnek]",
        ],
    }

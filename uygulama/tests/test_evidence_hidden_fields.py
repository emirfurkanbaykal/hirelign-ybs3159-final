"""F1 (kırmızı iskelet, K0-KRİTİK-1): eşleştirmeye giren her CV alanı onaylı bir satırdan gelir.

Satır ayrıca CV metninde geçmelidir.

Proje teknolojileri, eğitimde bölüm/derece ve `user_attested*` alanları eşleştirmeye giriyor
(`_additional_names`, eğitim puanı). Aday onları onay ekranında görmezse ya da CV metninde
geçmiyorlarsa kanıt bankasına girmemeliler (F1-AC-27). Veriler kurgusal.
"""

from app.schemas.cv import CV

RAW_TEXT = """\
Projeler
Satış Paneli
Excel ile aylık satış raporu hazırladım.
Teknolojiler: Excel
Eğitim
Örnek Üniversitesi
Lisans
"""


def _cv() -> CV:
    return CV.model_validate(
        {
            "projects": [
                {
                    "name": "Satış Paneli",
                    "bullet_points": ["Excel ile aylık satış raporu hazırladım."],
                    # Model "Power BI"yi uydurdu: metinde yok.
                    "technologies": ["Excel", "Power BI"],
                }
            ],
            "education": [
                {
                    "institution": "Örnek Üniversitesi",
                    "degree": "Lisans",
                    # Metinde yok: uydurma bölüm.
                    "field_of_study": "Bilgisayar Mühendisliği",
                }
            ],
            "skills": {
                "technical_skills": ["Tableau"],
                "user_attested": ["Tableau"],
                "user_attested_languages": ["Almanca"],
            },
            "languages": [{"name": "Almanca"}],
        }
    )


def _matching_names(cv: CV) -> set[str]:
    from app.services.skills.pipeline import _additional_names

    names = {n.casefold() for n in _additional_names(cv)}
    names |= {n.casefold() for n in cv.skills.technical_skills + cv.skills.user_attested}
    for edu in cv.education:
        names |= {v.casefold() for v in (edu.degree, edu.field_of_study) if v}
    return names


def test_unstated_hidden_fields_never_reach_matching() -> None:
    from app.services.evidence.rows import derive_rows

    derived = derive_rows(_cv(), RAW_TEXT)
    # Proje teknolojisi aday tarafından görülen ayrı bir satırdır.
    tech_labels = [r.label for r in derived.rows if r.section == "technology"]
    assert tech_labels == ["Excel"]
    assert derived.dropped_unverified >= 2  # Power BI + bölüm

    names = _matching_names(derived.cv)
    assert "power bi" not in names
    assert "bilgisayar mühendisliği" not in names
    assert "tableau" not in names and "almanca" not in names  # banka yalnızca CV metninden
    assert "excel" in names and "lisans" in names

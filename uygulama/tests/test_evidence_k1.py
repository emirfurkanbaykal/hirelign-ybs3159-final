"""K1 (devil's advocate round 1): inputs of the referee, fictional data only.

Structural rules: every text that reaches the bank is checked whole (not cut), a bullet must
occur in the raw text as one normalized run, negations and intents are read per sentence.
"""

from typing import Any

import pytest

from app.schemas.cv import CV
from app.services.evidence.bank import bank_rows
from app.services.evidence.privacy import is_personal
from app.services.evidence.rows import derive_rows

JOB = {"company": "Örnek Veri A.Ş.", "job_title": "Veri Analisti"}
HEAD = "DENEYİM\nVeri Analisti - Örnek Veri A.Ş.\n"


def cv_of(**parts: Any) -> CV:
    return CV.model_validate(parts)


def skills_of(*names: str) -> CV:
    return cv_of(skills={"technical_skills": list(names)})


def labels(cv: CV, raw: str, section: str = "skill") -> list[str]:
    return [row.label for row in derive_rows(cv, raw).rows if row.section == section]


def work_cv(bullets: list[str], **extra: Any) -> CV:
    return cv_of(work_experience=[{**JOB, "bullet_points": bullets, **extra}])


# --- K1-01 -----------------------------------------------------------------------------


def test_k1_01_cut_text_is_not_a_way_around_the_filter() -> None:
    filler = ("Python ile veri analizi yaptim. " * 25)[:599]
    bullet = filler + " Rust uzmani. Tel: 0532 123 45 67, can@ornek.com, TCKN: 12345678901"
    cv = work_cv([bullet])
    derived = derive_rows(cv, HEAD + "• " + bullet)
    assert not [r for r in derived.rows if r.section == "work_bullet"]
    assert not [r for r in bank_rows(cv) if is_personal(r.evidence) or is_personal(r.label)]
    assert not [r for r in bank_rows(cv) if r.section == "work_bullet"]


def test_k1_01_long_clean_bullet_is_left_out_whole_not_cut() -> None:
    bullet = "Python ile veri analizi yaptim. " * 30
    cv = work_cv([bullet])
    derived = derive_rows(cv, HEAD + "• " + bullet)
    assert not [r for r in derived.rows if r.section == "work_bullet"]
    assert derived.dropped_unverified >= 1


# --- K1-02 / K1-05: bullets are checked against the raw text ---------------------------


def test_k1_02_negated_sentence_takes_the_bullet_with_it() -> None:
    raw = HEAD + "• Kubernetes bilmiyorum; Excel ile rapor yazdım."
    derived = derive_rows(work_cv(["Excel ile rapor yazdım."]), raw)
    assert not [r for r in derived.rows if r.section == "work_bullet"]


def test_k1_02_bullet_not_in_raw_text_is_dropped_and_counted() -> None:
    raw = HEAD + "• Excel ile rapor yazdı."
    derived = derive_rows(work_cv(["Kubernetes ile rapor yazdı."]), raw)
    assert not [r for r in derived.rows if r.section == "work_bullet"]
    assert derived.dropped_unverified >= 1


def test_k1_02_bullet_with_other_spacing_case_and_marker_is_kept() -> None:
    raw = HEAD + "  ▪  EXCEL ile\n   aylık rapor   yazdı.\n"
    derived = derive_rows(work_cv(["Excel ile aylık rapor yazdı."]), raw)
    assert [r for r in derived.rows if r.section == "work_bullet"]


def test_k1_02_dates_not_in_raw_text_are_emptied() -> None:
    raw = HEAD + "• Excel ile rapor yazdı."
    cv = work_cv(["Excel ile rapor yazdı."], start_date="2015-01", end_date="2025-12")
    derived = derive_rows(cv, raw)
    assert "2015" not in "".join(r.evidence + r.label for r in derived.rows)
    assert derived.cv.work_experience[0].start_date is None
    assert [r for r in derived.rows if r.section == "work"]


def test_k1_02_dates_in_raw_text_stay() -> None:
    raw = "DENEYİM\nVeri Analisti - Örnek Veri A.Ş. (2023-06 - 2023-09)\n• Excel ile rapor yazdı."
    cv = work_cv(["Excel ile rapor yazdı."], start_date="2023-06", end_date="2023-09")
    rows = derive_rows(cv, raw).rows
    assert any("2023-06" in r.evidence for r in rows if r.section == "work")


def test_k1_02_certification_date_not_in_raw_is_emptied() -> None:
    cv = cv_of(certifications=[{"name": "ISO 27001", "date": "2011-05"}])
    derived = derive_rows(cv, "SERTİFİKALAR\nISO 27001")
    assert derived.cv.certifications[0].date is None


def test_k1_02_project_description_must_be_in_raw() -> None:
    cv = cv_of(projects=[{"name": "Panel", "description": "Uydurma açıklama."}])
    derived = derive_rows(cv, "PROJELER\nPanel\nGerçek açıklama.")
    assert not [r for r in derived.rows if r.section == "project_bullet"]


@pytest.mark.parametrize(
    "heading", ["ÖZET", "REFERANS KİŞİLER", "REFERANSLAR", "ÖĞRENMEK İSTEDİKLERİM",
                "HEDEFLERİM", "İLGİ ALANLARI", "HOBİLER"]
)  # fmt: skip
def test_k1_05_non_evidence_sections_give_no_skills(heading: str) -> None:
    raw = f"{heading}\nStaj\nR, Scala\nRust Mimarı, Örnek A.Ş.\nPython\nDENEYİM\nx"
    cv = cv_of(
        summary="Staj\nR, Scala",
        references=[{"name": "Dr. Ali Veli"}],
        skills={"technical_skills": ["R", "Scala", "Rust", "Python"]},
    )
    assert labels(cv, raw) == []


def test_k1_05_section_goes_on_to_the_next_known_heading() -> None:
    raw = "REFERANS KİŞİLER\nDr. Ali Veli\nSQL / EXCEL\nKADIKÖY\nRust\nYETENEKLER\nPython"
    assert labels(skills_of("Rust", "Python"), raw) == ["Python"]


# --- K1-03 / K1-04: negation ------------------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "skill"),
    [
        ("Python deneyimim bulunmuyor.", "Python"),
        ("Python deneyimim bulunmamaktadır.", "Python"),
        ("Docker kursu almadım.", "Docker"),
        ("Kubernetes deneyimim olmadı.", "Kubernetes"),
        ("Rust öğrenmeye çalışıyorum.", "Rust"),
        ("No Go experience.", "Go"),
        ("Worked without Docker.", "Docker"),
        ("Never used Kubernetes.", "Kubernetes"),
        ("Python; kullanmadım.", "Python"),
        ("Python | kullanmadım", "Python"),
    ],
)
def test_k1_03_negated_forms_are_not_evidence(sentence: str, skill: str) -> None:
    raw = f"DENEYİM\nStajyer - Örnek A.Ş.\n{sentence}"
    assert labels(skills_of(skill), raw) == []


def test_k1_03_a_clean_sentence_still_counts() -> None:
    raw = "DENEYİM\nStajyer - Örnek A.Ş.\nPython ile rapor hazırladım. Docker kurdum."
    assert labels(skills_of("Python", "Docker"), raw) == ["Python", "Docker"]


@pytest.mark.parametrize("marker", ["Hayır", "Yok", "N/A", "0/5", "-", "—"])
def test_k1_04_table_row_with_a_negative_mark_is_dropped(marker: str) -> None:
    raw = f"BECERİLER\nPower BI | Evet\nTableau | {marker}"
    assert labels(skills_of("Power BI", "Tableau"), raw) == ["Power BI"]


def test_k1_04_learning_wishes_section_is_not_evidence() -> None:
    raw = "DENEYİM\nÖĞRENMEK İSTEDİKLERİM:\n• Python\n• Power BI"
    assert labels(skills_of("Python", "Power BI"), raw) == []


# --- K1-06 -----------------------------------------------------------------------------


def test_k1_06_language_level_must_stand_by_the_language() -> None:
    cv = cv_of(languages=[{"name": "İngilizce", "proficiency": "İleri"}])
    derived = derive_rows(cv, "DİLLER\nİngilizce\nBECERİLER\nİleri düzey Excel.")
    assert [r.evidence for r in derived.rows if r.section == "language"] == ["İngilizce"]
    assert derived.dropped_unverified >= 1


def test_k1_06_language_level_next_to_the_language_is_kept() -> None:
    cv = cv_of(languages=[{"name": "İngilizce", "proficiency": "İleri"}])
    rows = derive_rows(cv, "DİLLER\nİngilizce (İleri), Almanca (A2)").rows
    assert [r.evidence for r in rows if r.section == "language"] == ["İngilizce (İleri)"]


def test_k1_06_degree_is_a_whole_word() -> None:
    cv = cv_of(education=[{"institution": "Örnek Üni", "degree": "Lisans"}])
    rows = derive_rows(cv, "EĞİTİM\nÖrnek Üni\nPROJELER\nLisanslı ürün").rows
    assert [r.label for r in rows if r.section == "education"] == ["Örnek Üni"]


@pytest.mark.parametrize(
    "raw", ["C sınıfı ehliyet. Go to market.", "BECERİLER\nGo to market, C sınıfı"]
)
def test_k1_06_one_and_two_letter_names_need_a_skills_context(raw: str) -> None:
    assert labels(skills_of("C", "Go"), raw) == []
    assert not derive_rows(cv_of(projects=[{"name": "C++"}]), raw).rows


def test_k1_06_short_names_in_a_skills_list_or_pattern_are_kept() -> None:
    assert labels(skills_of("C", "Go", "R"), "YETENEKLER\nPython, R, Go\nC") == ["C", "Go", "R"]
    raw = "DENEYİM\nAnalist - Örnek A.Ş.\nR ile istatistik, Go dilinde servis yazdım."
    assert labels(skills_of("R", "Go"), raw) == ["R", "Go"]


# --- K1-07 / K1-10 / K1-11 ---------------------------------------------------------------


def test_k1_07_category_names_are_no_evidence() -> None:
    cv = cv_of(
        skills={
            "technical_skills": ["Python"],
            "categories": [{"name": "Kıdemli Bulut Mimarı (10 Yıl)", "skills": ["Python"]}],
        }
    )
    derived = derive_rows(cv, "BECERİLER\nPython")
    for row in [*derived.rows, *bank_rows(cv)]:
        assert "Mimar" not in row.label and "Mimar" not in row.evidence


def test_k1_11_multiline_text_does_not_hide_rows() -> None:
    cv = cv_of(
        projects=[
            {"name": "Panel", "description": "Segmentasyon aracı.\nREFERANSLAR\nmodülü eklendi."}
        ],
        education=[{"institution": "Örnek Üni"}],
        languages=[{"name": "İngilizce"}],
    )
    sections = {row.section for row in bank_rows(cv)}
    assert {"language", "project", "project_bullet", "education"} <= sections


# --- K1-08 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "+90 532 123–45–67", "(650) 555-0199", "can [at] ornek.com",
        "0532/123 45 67", "905321234567", "0532 123 45 67",
        "123 456 78 901", "12345 678901", "12345678901", "123 456 789 01",
        "14 Mayıs 1998 doğumlu", "1999 doğumlu", "Born: 1998", "D.T.: 01.02.1999",
        "d.t. 1999", "DOB 01/02/1999", "01.02.1999 tarihinde doğdu",
        "Atatürk Mah. Cumhuriyet Cad. No:12 D:4 Kadıköy/İstanbul",
        "Örnek Mahallesi 5. Sokak No: 3",
        "https://canyalin.github.io", "www.canyalin.dev", "kaggle.com/canyalin",
        "medium.com/@canyalin", "Portföy: https://ornek.com/can",
    ],
)  # fmt: skip
def test_k1_08_personal_forms(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["1.250.000 TL gelir", "2019–2023 arasında", "2019-2023", "%12,5 artış", "ISO 27001",
     "Python ile analiz yaptı.", "Doğum günü kampanyası hazırladı.", "12.500.000.000 TL",
     "Node.js ve Next.js kullandı", "Kasım 2022 - Mart 2024"],
)  # fmt: skip
def test_k1_08_clean_forms(text: str) -> None:
    assert not is_personal(text), text


# --- K1 round 2 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "skill"),
    [
        ("Kubernetes olmadan dağıtım yaptım.", "Kubernetes"),
        ("Kubernetes kullanmadan Docker ile dağıtım yaptım.", "Kubernetes"),
        ("Kubernetes olmaksızın dağıtım yaptım.", "Kubernetes"),
        ("Kubernetes bilmeden dağıtım yaptım.", "Kubernetes"),
        ("Kubernetes yerine Excel kullandım.", "Kubernetes"),
        ("Kubernetes dışında Excel kullandım.", "Kubernetes"),
        ("Kubernetes hariç her şeyi kurdum.", "Kubernetes"),
        ("Used Excel instead of Kubernetes.", "Kubernetes"),
        ("Used Excel rather than Kubernetes.", "Kubernetes"),
        ("Docker deneyimi sıfır", "Docker"),
        ("Docker: 0", "Docker"),
        ("Docker - 0", "Docker"),
        ("Docker (0)", "Docker"),
        ("Docker: yok", "Docker"),
        ("Docker bilgim yok", "Docker"),
    ],
)
def test_k1_r2_contrast_and_zero_are_not_evidence(sentence: str, skill: str) -> None:
    raw = f"DENEYİM\nStajyer - Örnek A.Ş.\n{sentence}"
    assert labels(skills_of(skill), raw) == []


def test_k1_r2_duties_fulfilled_and_other_lines_survive() -> None:
    raw = "BECERİLER\nPython\nDocker: 0\nSQL\nDENEYİM\nGörevleri yerine getirdim. Excel kullandım."
    assert labels(skills_of("Python", "SQL", "Docker", "Excel"), raw) == ["Python", "SQL", "Excel"]


@pytest.mark.parametrize(
    "text",
    [
        "can @ ornek.com", "can @ ornek . com", "Doğ. Tar. 01/02/1998", "Doğ.Tar: 1998",
        "İstanbul, Kadıköy 34710", "34710 Kadıköy/İstanbul", "Posta Kodu: 34710",
        "0 532 1 2 3 4 5 6 7", "5 3 2 1 2 3 4 5 6 7", "5-3-2 1 2 3 4 5 6 7",
    ],
)  # fmt: skip
def test_k1_r2_personal_forms(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["2019 - 2023 arası 15 proje", "1.250.000 TL", "2019–2023", "%12,5 artış", "ISO 27001",
     "ISO 27001 sertifikası aldı", "2019 2020 2021 yıllarında", "Python 3 11 sürümü"],
)  # fmt: skip
def test_k1_r2_clean_forms(text: str) -> None:
    assert not is_personal(text), text


# --- K1 round 3 (allow-list: a skill is a list item or sits in a positive pattern) ---------


@pytest.mark.parametrize(
    ("sentence", "skill"),
    [
        ("• Docker'sız ortamda geliştirme yaptım.", "Docker"),
        ("• Kafka kullanmayan sistemi sıfırdan yazdım.", "Kafka"),
        ("• Kafka'sız bir mimari kurdum.", "Kafka"),
        ("• Spark konusunda yalnızca teorik bilgim var.", "Spark"),
        ("• Kafka hakkında sadece makale okudum.", "Kafka"),
        ("• Only read about Kafka; no hands-on.", "Kafka"),
        ("• Spark bilgim yetersiz.", "Spark"),
        ("• Spark çalışma olmamıştır.", "Spark"),
        ("• Kafka eğitimini aldım ama kullanmadım.", "Kafka"),
        ("• Kafka ekibiyle toplantılara katıldım.", "Kafka"),
        ("• Kafka konusunda bilgi sahibiyim.", "Kafka"),
    ],
)
def test_k1_r3_yk4_yk6_prose_needs_a_positive_pattern(sentence: str, skill: str) -> None:
    raw = f"DENEYİM\nStajyer - Örnek A.Ş.\n{sentence}"
    assert labels(skills_of(skill), raw) == []


@pytest.mark.parametrize(
    "tail",
    ["bilmiyorum", "kullanmadım", "deneyimim yok", "not used", "(hiç kullanmadım)",
     "yok", "hayır", "n/a", "0/5", "sıfır", "yetersiz"],
)  # fmt: skip
def test_k1_r3_yk5_marker_line_drops_the_item_before_it(tail: str) -> None:
    raw = f"BECERİLER\nPython\nRust\n{tail}\nSQL"
    assert labels(skills_of("Python", "Rust", "SQL"), raw) == ["Python", "SQL"]


def test_k1_r3_yk5_bulleted_item_and_wrapped_marker() -> None:
    raw = "BECERİLER\n• Python\n• Rust\n  (hiç kullanmadım)\n• SQL"
    assert labels(skills_of("Python", "Rust", "SQL"), raw) == ["Python", "SQL"]


@pytest.mark.parametrize(
    "item",
    ["Kafka (0/10)", "Kafka: n/a", "Kafka experience: zero", "Kafka - sıfır", "Kafka yok",
     "Kafkasız", "Kafka'sız"],
)  # fmt: skip
def test_k1_r3_list_item_with_zero_marker_is_dropped(item: str) -> None:
    raw = f"BECERİLER\nPython\n{item}\nSQL"
    assert labels(skills_of("Python", "Kafka", "SQL"), raw) == ["Python", "SQL"]


@pytest.mark.parametrize(
    "sentence",
    ["• Python ile satış raporlarını otomatikleştirdim.", "• Kafka kullanarak olay akışı kurdum.",
     "• Kafka'da tüketici yazdım.", "• Kafka üzerinde test yaptım.",
     "• Built pipelines using Kafka.", "• Developed services with Kafka."],
)  # fmt: skip
def test_k1_r3_positive_patterns_are_evidence(sentence: str) -> None:
    skill = "Python" if "Python" in sentence else "Kafka"
    raw = f"DENEYİM\nVeri Analisti - Örnek Veri A.Ş.\n{sentence}"
    assert labels(skills_of(skill), raw) == [skill]


def test_k1_r3_can_yalin_is_kept() -> None:
    raw = (
        "DENEYİM\nVeri Analisti - Örnek Veri A.Ş.\n"
        "• Python ile satış raporlarını otomatikleştirdim.\n"
        "• Power BI kullanarak 12 pano hazırladım.\n"
        "BECERİLER\nPython, SQL, Power BI\n"
    )
    bullets = ["Python ile satış raporlarını otomatikleştirdim.",
               "Power BI kullanarak 12 pano hazırladım."]  # fmt: skip
    cv = cv_of(
        skills={"technical_skills": ["Python", "SQL", "Power BI"]},
        work_experience=[{**JOB, "bullet_points": bullets}],
    )
    derived = derive_rows(cv, raw)
    assert [r.label for r in derived.rows if r.section == "skill"] == ["Python", "SQL", "Power BI"]
    assert [r.evidence for r in derived.rows if r.section == "work_bullet"] == bullets
    assert derived.dropped_unverified == 0


@pytest.mark.parametrize(
    "text",
    ["d. 1998", "d.1998", "12.03.1998", "12/03/1998", "can@ornek", "can at ornek dot com",
     "can [at] ornek [dot] com", "can (at) ornek (dot) com"],
)  # fmt: skip
def test_k1_r3_personal_forms(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["2019-2023", "Kasım 2022 - Mart 2024", "Python 3.11.2 sürümü", "1.250.000 TL", "%12,5",
     "Developer @ Acme Corp", "Twitter @can_yalin"],
)  # fmt: skip
def test_k1_r3_clean_forms(text: str) -> None:
    assert not is_personal(text), text


# --- K1 round 4: personal-data remainders (E48) -------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["IBAN: TR33 0006 1005 1978 6457 8413 26", "TR330006100519786457841326",
     "iban tr33 0006 1005 1978 6457 8413 26", "Pasaport No: U12345678", "Passport: U 1234567",
     "Pasaport numarası 123456789", "Sicil No: 123456", "Sicil: 48213",
     "1 Şubat 1998", "14 March 1998", "Şubat 1998'de doğdum", "1998'de doğdum",
     "27 yaşında", "27 yaşındayım", "Yaş: 27", "27 years old", "Age: 27",
     "5 3 2 - 1 2 3 - 4 5 - 6 7", "532 - 123 - 45 - 67", "0532 - 123 - 45 - 67",
     "linkedin/in/canyalin", "linkedin / in / can", "can_yalin AT gmail",
     "Kan grubu: A Rh+", "Medeni hali: Bekar", "Medeni durum: Evli", "Cinsiyet: Erkek",
     "Uyruk: T.C.", "Nationality: Turkish", "Gender: Male", "Marital status: Single"],
)  # fmt: skip
def test_k1_r4_personal_forms(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["Şubat 2022 - Mart 2024", "2019 - 2023", "2019 - 2021 - 2023", "3 yıl Python deneyimi",
     "10 - 15 kişilik ekibi yönettim.", "Pasaport başvuru sistemini Python ile yazdım.",
     "Cinsiyet eşitliği projesinde Python kullandım.", "TR pazarında %12 büyüme",
     "Sicil kayıt modülünü Django ile geliştirdim.", "1.250.000 TL", "Mart 2021'de canlıya aldım",
     "Kubernetes 1.27 sürümüne geçtim.", "Ekip 27 kişiydi."],
)  # fmt: skip
def test_k1_r4_clean_forms(text: str) -> None:
    assert not is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["TR33-0006-1005-1978-6457-8413-26", "February 1, 1998", "Feb 1, 1998", "1st February 1998",
     "01-Feb-1998", "1 Şub 1998", "Doğum yeri: Ankara", "Din: İslam", "Religion: Muslim",
     "Askerlik: Tecilli", "Askerlik durumu: Yapıldı", "Military status: exempt",
     "Sağlık durumu: diyabet", "Engelli raporu %40", "Uyruğu: TC", "Employee ID: 99887",
     "27-year-old", "LinkedIn: in/canyalin", "linked in / in / can", "Instagram: @can_yalin",
     "Telegram: @can_yalin"],
)  # fmt: skip
def test_k1_r4b_personal_forms(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["Askerlik şubesi için Python ile otomasyon yazdım.", "Sağlık sektöründe SQL kullandım.",
     "Din kültürü uygulamasını Flutter ile geliştirdim.", "Feb 2022 - Mar 2024",
     "Instagram reklam panosunu Looker ile kurdum.", "Twitter @can_yalin",
     "5 aracı 2023 yılında Python ile izledim.", "Disability-friendly UI tasarladım."],
)  # fmt: skip
def test_k1_r4b_clean_forms(text: str) -> None:
    assert not is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["Pasaport No: U-1234567", "can AT ornek.com", "can at ornek.com", "Uyruğu: T.C.",
     "0532 123 - 4567", "Kan grubu A Rh+", "Blood type: AB"],
)  # fmt: skip
def test_k1_r4_gemini_personal_forms(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    ["SGK 2023 mevzuatına uygun bordro modülü yazdım.", "Software Engineer at Yahoo",
     "Kan grubu eşleştirme uygulamasını Python ile geliştirdim.", "2023-06 - 2023-09",
     "Data Analyst at Example Corp"],
)  # fmt: skip
def test_k1_r4_gemini_clean_forms(text: str) -> None:
    assert not is_personal(text), text

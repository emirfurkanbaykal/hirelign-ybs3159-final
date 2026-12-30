"""The parts of a letter the system writes itself: salutation, closing, signature, the fallback.

Fixed templates, so the model has no place to leave a placeholder or invent a name, and a letter
always has the same shape: salutation, three paragraphs, closing, signature.

The fallback letter is built only from facts: the job title and company the user gave, the skills
of the posting the candidate has, and the candidate's latest position from the CV. It is plain,
and it is always true.
"""

from collections.abc import Sequence

from app.core.phrasing import Language
from app.schemas.cover_letter import CoverLetter, LetterBrief
from app.schemas.cv import CV, WorkExperience


def salutation(brief: LetterBrief) -> str:
    """``Dear Acme Hiring Team,`` with a company; the generic form without one."""
    if brief.language == "tr":
        if brief.company_name:
            return f"Sayın {brief.company_name} İşe Alım Ekibi,"
        return "Sayın İşe Alım Yetkilisi,"
    if brief.company_name:
        return f"Dear {brief.company_name} Hiring Team,"
    return "Dear Hiring Manager,"


def closing(language: Language) -> str:
    return "Saygılarımla," if language == "tr" else "Sincerely,"


def assemble(
    paragraphs: Sequence[str], cv: CV, brief: LetterBrief, skills_highlighted: Sequence[str]
) -> CoverLetter:
    """The finished letter: salutation, the three paragraphs, closing and the candidate's name."""
    greeting, farewell = salutation(brief), closing(brief.language)
    signature = cv.contact.full_name
    parts = [
        greeting,
        *[p.strip() for p in paragraphs],
        farewell + (f"\n{signature}" if signature else ""),
    ]
    return CoverLetter(
        content="\n\n".join(parts),
        salutation=greeting,
        paragraphs=[p.strip() for p in paragraphs],
        closing=farewell,
        signature=signature,
        company_name=brief.company_name,
        job_title=brief.job_title,
        skills_highlighted=list(skills_highlighted),
    )


def _listing(items: Sequence[str], language: Language) -> str:
    joiner = " ve " if language == "tr" else " and "
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + joiner + items[-1]


def _latest_position(cv: CV) -> WorkExperience | None:
    return cv.work_experience[0] if cv.work_experience else None


def fallback_paragraphs(cv: CV, brief: LetterBrief) -> list[str]:
    """Three plain paragraphs made only of facts (see the module docstring)."""
    turkish = brief.language == "tr"
    title, company = brief.job_title, brief.company_name
    position = _latest_position(cv)
    role = position.job_title if position else None
    employer = position.company if position else None
    current = bool(position and position.end_date == "Present")
    skills = _listing(brief.strongest_skills[:4], brief.language)

    if turkish:
        where = f"{company} bünyesindeki" if company else "Kuruluşunuzdaki"
        what = f"{title} pozisyonuna" if title else "açık pozisyona"
        first = (
            f"{where} {what} başvurmak istiyorum, çünkü geçmişimin bu role katkı "
            "sağlayacağına inanıyorum."
        )
        if role and employer:
            first += (
                f" Şu anda {employer} bünyesinde {role} olarak çalışıyorum."
                if current
                else f" En son {employer} bünyesinde {role} olarak çalıştım."
            )
        second = (
            f"Deneyimim; {skills} alanlarında uygulamalı çalışmayı içeriyor ve bu pozisyonun "
            "temel gereksinimleriyle örtüşüyor."
            if skills
            else "Mesleki geçmişim bu pozisyonun gereksinimlerinin birçoğuyla örtüşüyor ve ilgili "
            "çalışmalarımı ayrıntılı olarak anlatmaktan memnuniyet duyarım."
        )
        third = (
            "Ekibinize nasıl katkı sağlayabileceğimi görüşme fırsatı bulmaktan memnuniyet duyarım. "
            "Zaman ayırdığınız ve başvurumu değerlendirdiğiniz için teşekkür ederim."
        )
        return [first, second, third]

    where = f"at {company}" if company else "at your organization"
    what = f"the {title} position" if title else "the open position"
    first = (
        f"I am writing to apply for {what} {where}, because I believe my background is relevant "
        "to the role."
    )
    if role and employer:
        first += (
            f" I currently work as {role} at {employer}."
            if current
            else f" I most recently worked as {role} at {employer}."
        )
    second = (
        f"My experience includes hands-on work with {skills}, which matches the core "
        "requirements of this position."
        if skills
        else "My professional background matches several of the requirements of this position, "
        "and I would be glad to describe the relevant work in detail."
    )
    third = (
        "I would welcome the opportunity to discuss how I can contribute to your team. "
        "Thank you for your time and for considering my application."
    )
    return [first, second, third]

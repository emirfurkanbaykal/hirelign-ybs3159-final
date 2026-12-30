"""The headings of the document, in the language of the CV."""

from dataclasses import dataclass

from app.core.phrasing import Language


@dataclass(frozen=True, slots=True)
class Labels:
    """Section headings and a few fixed words. Standard names: ATS software looks for them."""

    document: str
    summary: str
    education: str
    experience: str
    projects: str
    skills: str
    technical: str
    soft: str
    certifications: str
    languages: str
    leadership: str
    references: str
    other_skills: str
    gpa: str
    technologies: str


LABELS: dict[Language, Labels] = {
    "en": Labels(
        document="Curriculum Vitae",
        summary="Summary",
        education="Education",
        experience="Professional Experience",
        projects="Projects",
        skills="Skills",
        technical="Technical skills",
        soft="Soft skills",
        certifications="Certifications",
        languages="Languages",
        leadership="Leadership and Volunteering",
        references="References",
        other_skills="Other",
        gpa="GPA",
        technologies="Technologies",
    ),
    "tr": Labels(
        document="Özgeçmiş",
        summary="Özet",
        education="Eğitim",
        experience="Deneyim",
        projects="Projeler",
        skills="Beceriler",
        technical="Teknik beceriler",
        soft="Kişisel beceriler",
        certifications="Sertifikalar",
        languages="Diller",
        leadership="Liderlik ve Gönüllülük",
        references="Referanslar",
        other_skills="Diğer",
        gpa="Not ortalaması",
        technologies="Teknolojiler",
    ),
}

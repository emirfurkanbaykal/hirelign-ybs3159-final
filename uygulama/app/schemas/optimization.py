"""The tailored CV the language model returns (S3-1).

``OptimizedCV`` is deliberately *smaller* than the CV: it holds only what the model is allowed to
rewrite, the professional summary and the bullet points of each position
and project. It has no date
fields, no contact details, no skill lists: what is not in the schema cannot be invented. The
rest of the CV is taken from the original, never from the model.

Every rewritten bullet says which original bullets it rephrases (``source_bullets``) and which
job keywords it uses (``keywords_used``). That trail lets the checks in
``app.services.optimization.guards`` verify the rewrite against the original.

The schema is sent to the model as a JSON schema (OpenAI Structured Outputs), so it follows
the same rules as the other LLM-facing schemas: no unknown fields, no titles, no constraint
keywords the strict mode does not accept. The rules that cannot be expressed in the JSON schema
are validators here.
"""

from pydantic import Field, field_validator, model_validator

from app.schemas.base import LLMSchemaModel, OptionalText, TextList

MAX_BULLET_CHARS = 300  # about two lines on a page; stated to the model, enforced by the checks
MAX_SUMMARY_CHARS = 600


class OptimizedBullet(LLMSchemaModel):
    """One rewritten bullet point of a position or a project."""

    text: str = Field(
        description="The rewritten bullet point: one sentence, two at most, starting with a "
        "strong action verb, in the language of the original bullet. Only facts of the "
        f"original bullet(s); at most {MAX_BULLET_CHARS} characters."
    )
    source_bullets: list[int] = Field(
        description="0-based indexes of the original bullet points of THIS position or project "
        "that this bullet rephrases. At least one. Never an index of another one."
    )
    keywords_used: TextList = Field(
        default_factory=list,
        description="The job posting keywords that appear in this bullet's text, written as in "
        "the posting. Empty list if none. Never a skill the candidate lacks.",
    )

    @field_validator("text")
    @classmethod
    def _text_is_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value

    @field_validator("source_bullets")
    @classmethod
    def _sources_are_valid(cls, value: list[int]) -> list[int]:
        if not value:
            raise ValueError("source_bullets must name at least one original bullet")
        if any(index < 0 for index in value):
            raise ValueError("source_bullets must be 0-based indexes (not negative)")
        if len(set(value)) != len(value):
            raise ValueError("source_bullets must not repeat an index")
        return value


class OptimizedExperience(LLMSchemaModel):
    """The rewritten bullet points of one position of the original CV."""

    source_index: int = Field(
        description="The 0-based index of this position in the original CV's work_experience."
    )
    company: OptionalText = Field(
        default=None,
        description="Employer exactly as in the original position. Null if the original has none.",
    )
    job_title: OptionalText = Field(
        default=None,
        description="Job title exactly as in the original position. Null if the original has none.",
    )
    bullet_points: list[OptimizedBullet] = Field(
        default_factory=list,
        description="The rewritten bullet points, the most relevant to the job first. Empty "
        "list if the original position has no bullet points.",
    )

    @field_validator("source_index")
    @classmethod
    def _index_is_not_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("source_index must be a 0-based index (not negative)")
        return value


class OptimizedProject(LLMSchemaModel):
    """The rewritten bullet points of one project of the original CV."""

    source_index: int = Field(
        description="The 0-based index of this project in the original CV's projects."
    )
    name: OptionalText = Field(
        default=None, description="Project name exactly as in the original project."
    )
    bullet_points: list[OptimizedBullet] = Field(
        default_factory=list,
        description="The rewritten bullet points, the most relevant to the job first. Empty "
        "list if the original project has no bullet points.",
    )

    @field_validator("source_index")
    @classmethod
    def _index_is_not_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("source_index must be a 0-based index (not negative)")
        return value


class OptimizedCV(LLMSchemaModel):
    """A CV's summary, experience and projects, rewritten for one job posting.

    Attributes:
        summary: The rewritten professional summary, or ``None``. ``None`` whenever the original
            CV has no summary: a summary is never written from scratch.
        work_experience: Every position of the original CV, once, in the original order.
        projects: The projects of the original CV. One the answer leaves out keeps its own text.
    """

    summary: OptionalText = Field(
        default=None,
        description="The rewritten professional summary (at most "
        f"{MAX_SUMMARY_CHARS} characters). Null if the original CV has no summary.",
    )
    work_experience: list[OptimizedExperience] = Field(
        default_factory=list,
        description="All positions of the original CV, each exactly once, in the original order.",
    )
    projects: list[OptimizedProject] = Field(
        default_factory=list,
        description="All projects of the original CV, each exactly once, in the original order.",
    )

    @model_validator(mode="after")
    def _entries_are_unique(self) -> "OptimizedCV":
        for name, entries in (("position", self.work_experience), ("project", self.projects)):
            indexes = [entry.source_index for entry in entries]
            if len(set(indexes)) != len(indexes):
                raise ValueError(f"each {name} may appear only once (duplicate source_index)")
        return self

    def entries(self) -> list[OptimizedExperience | OptimizedProject]:
        """The positions, then the projects: everything with rewritten bullet points."""
        return [*self.work_experience, *self.projects]

    def all_text(self) -> list[str]:
        """Every sentence the model wrote: the summary (if any), then all bullet texts."""
        texts = [self.summary] if self.summary else []
        texts += [bullet.text for entry in self.entries() for bullet in entry.bullet_points]
        return texts

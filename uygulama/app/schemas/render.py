"""What ``POST /api/v1/cv/render`` takes (cards S6-4, S7-4): the CV to put on paper."""

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.core.phrasing import Language
from app.schemas.cv import CV


class RenderRequest(BaseModel):
    """A CV (as the page holds it) and the language of the headings of the PDF."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cv: CV
    language: Language = Field(default="tr", description="The language of the section headings.")
    include_references: StrictBool = Field(
        default=True,
        description="Print the references of the CV (S7-4). They are printed as they are, never "
        "rewritten; false leaves the section out. Only a JSON true or false is accepted. Without "
        "references there is nothing to print.",
    )

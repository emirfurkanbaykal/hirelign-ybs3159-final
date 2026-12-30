"""The contact form of the promotional site: the same fields and limits as the CRM's own form."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ContactForm(BaseModel):
    """A visitor's message. It is passed on once: not stored, not queued and not logged here."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True, str_strip_whitespace=True
    )

    name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=150, pattern=r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$")
    title: str = Field(min_length=2, max_length=110)
    body: str = Field(min_length=5, max_length=1400)
    privacy: Literal[True]  # the notice was read: the box starts unticked
    allow: bool = False  # campaign messages: a separate, optional choice
    website: str = Field(default="", max_length=0)  # a hidden trap: only a script fills it in


class ContactReceipt(BaseModel):
    """What the visitor is told: a receipt number, never an id of the CRM."""

    model_config = ConfigDict(frozen=True)

    receipt: str

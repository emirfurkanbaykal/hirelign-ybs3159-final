"""Building blocks shared by the schemas a language model fills in (the LLM-facing schemas).

Every such schema is sent to the model as a JSON schema, so the same rules apply to all of
them: unknown fields are rejected, text is stripped, and the schema carries no auto-generated
titles (they only cost tokens). Text that is blank or ``null`` where a list is expected means
"not stated" instead of being an error.
"""

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict
from pydantic.json_schema import DEFAULT_REF_TEMPLATE, GenerateJsonSchema, JsonSchemaMode


def blank_to_none(value: object) -> object:
    """``""`` and whitespace-only text mean "not stated"."""
    if isinstance(value, str):
        return value.strip() or None
    return value


def text_list(value: object) -> object:
    """``null`` where a list is expected means "none"; blank strings are dropped."""
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if not (isinstance(item, str) and not item.strip())]
    return value


OptionalText = Annotated[str | None, BeforeValidator(blank_to_none)]
TextList = Annotated[list[str], BeforeValidator(text_list)]


class CompactJsonSchema(GenerateJsonSchema):
    """JSON schema generator that leaves out auto-generated field titles.

    Pydantic adds a ``title`` ("Full Name") to every field. They carry no information
    beyond the field name and only cost tokens when the schema is sent to the model.
    """

    def field_title_should_be_set(self, schema: Any) -> bool:
        return False


class LLMSchemaModel(BaseModel):
    """Base of all models the language model fills in: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @classmethod
    def model_json_schema(
        cls,
        by_alias: bool = True,
        ref_template: str = DEFAULT_REF_TEMPLATE,
        schema_generator: type[GenerateJsonSchema] = CompactJsonSchema,
        mode: JsonSchemaMode = "validation",
        **kwargs: Any,
    ) -> dict[str, Any]:
        """JSON schema without field titles (everything else is Pydantic's default)."""
        return super().model_json_schema(
            by_alias=by_alias,
            ref_template=ref_template,
            schema_generator=schema_generator,
            mode=mode,
            **kwargs,
        )

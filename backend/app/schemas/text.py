"""Text fields. PostgreSQL refuses some control characters, and none of them belong here."""

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, StringConstraints


def _refuse_control_characters(value: str) -> str:
    if any(unicodedata.category(character) in {"Cc", "Zl", "Zp"} for character in value):
        raise ValueError("control characters are not allowed")
    return value


PlainText = Annotated[str, AfterValidator(_refuse_control_characters)]
# For names that people type: spaces at the ends are removed before the length is checked.
TrimmedText = Annotated[
    str,
    StringConstraints(strip_whitespace=True),
    AfterValidator(_refuse_control_characters),
]

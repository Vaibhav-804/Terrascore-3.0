"""Model calls. The only module allowed to import a model provider."""

from collections.abc import Mapping
from typing import Any, Literal, Protocol

from pydantic import BaseModel


class ModelClient(Protocol):
    def complete[T: BaseModel](
        self, role: Literal["locate", "extract"], prompt: str, schema: type[T]
    ) -> T: ...


class FakeModelError(Exception):
    pass


class FakeModel:
    """Returns scripted output for known prompts. Anything else raises."""

    def __init__(self, script: Mapping[str, dict[str, Any]]):
        self._script = dict(script)

    def complete[T: BaseModel](
        self, role: Literal["locate", "extract"], prompt: str, schema: type[T]
    ) -> T:
        if prompt not in self._script:
            raise FakeModelError(f"no scripted output for {role} prompt: {prompt[:80]!r}")
        return schema.model_validate(self._script[prompt])

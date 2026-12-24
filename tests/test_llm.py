import pytest
from pydantic import BaseModel, ValidationError

from terrascore.llm import FakeModel, FakeModelError


class Out(BaseModel):
    weeks: int


def test_scripted_output_parses_into_schema():
    m = FakeModel({"p": {"weeks": 16}})
    assert m.complete("extract", "p", Out) == Out(weeks=16)


def test_unscripted_prompt_raises():
    with pytest.raises(FakeModelError):
        FakeModel({}).complete("locate", "nope", Out)


def test_invalid_output_raises():
    with pytest.raises(ValidationError):
        FakeModel({"p": {"weeks": "many"}}).complete("extract", "p", Out)

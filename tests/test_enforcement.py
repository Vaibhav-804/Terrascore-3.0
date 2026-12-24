import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "terrascore"
ENV = re.compile(r"os\.environ|os\.getenv|\bgetenv\(|dotenv")
PROVIDER = re.compile(
    r"^\s*(?:import|from)\s+(anthropic|openai|google\.generativeai|google\.genai|"
    r"langchain_anthropic|langchain_google_genai|langchain_openai)\b",
    re.M,
)


def _files(excluding: str):
    return [p for p in SRC.rglob("*.py") if p.name != excluding]


def test_only_config_reads_env_vars():
    offenders = [p.name for p in _files("config.py") if ENV.search(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_only_llm_imports_a_model_provider():
    offenders = [p.name for p in _files("llm.py") if PROVIDER.search(p.read_text(encoding="utf-8"))]
    assert offenders == []

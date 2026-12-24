import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "terrascore"

ENV_NAMES = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}
PROVIDER_PREFIXES = (
    "anthropic",
    "openai",
    "langchain_anthropic",
    "langchain_google_genai",
    "langchain_google_vertexai",
    "langchain_openai",
    "google.genai",
    "google.generativeai",
    "google.ai",
    "vertexai",
)


def find_env_reads(source: str) -> list[str]:
    """Every way to reach the environment: os attributes through any alias, from-imports, dotenv."""
    tree = ast.parse(source)
    os_names: set[str] = set()
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "os" or a.name.startswith("os."):
                    os_names.add(a.asname or "os")
                if a.name.split(".")[0] == "dotenv":
                    hits.append(f"import {a.name}")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root == "dotenv":
                hits.append(f"from {node.module} import ...")
            if node.module == "os":
                hits += [
                    f"from os import {a.name}" for a in node.names if a.name in ENV_NAMES | {"*"}
                ]
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ENV_NAMES:
            if isinstance(node.value, ast.Name) and node.value.id in os_names:
                hits.append(f"{node.value.id}.{node.attr}")
    return hits


def _is_provider(module: str) -> bool:
    return any(module == p or module.startswith(p + ".") for p in PROVIDER_PREFIXES)


def find_provider_imports(source: str) -> list[str]:
    hits: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            hits += [a.name for a in node.names if _is_provider(a.name)]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if _is_provider(node.module):
                hits.append(node.module)
            hits += [
                f"{node.module}.{a.name}"
                for a in node.names
                if _is_provider(f"{node.module}.{a.name}")
            ]
    return hits


def _scan(finder, allowed: str) -> list[str]:
    out = []
    for p in SRC.rglob("*.py"):
        rel = p.relative_to(SRC).as_posix()
        if rel != allowed and finder(p.read_text(encoding="utf-8")):
            out.append(rel)
    return out


def test_only_config_reads_env_vars():
    assert _scan(find_env_reads, "config.py") == []


def test_only_llm_imports_a_model_provider():
    assert _scan(find_provider_imports, "llm.py") == []


def test_env_scan_catches_aliases_and_from_imports():
    assert find_env_reads("import os\nx = os.environ['A']")
    assert find_env_reads("import os as o\nx = o.getenv('A')")
    assert find_env_reads("from os import environ\n")
    assert find_env_reads("from os import getenv as g\n")
    assert find_env_reads("import os.path, os\nos.environ.get('A')")
    assert find_env_reads("from dotenv import load_dotenv\n")
    assert not find_env_reads("import os\nx = os.path.join('a', 'b')")


def test_provider_scan_catches_aliases_and_from_imports():
    assert find_provider_imports("import anthropic as a\n")
    assert find_provider_imports("from anthropic import Anthropic\n")
    assert find_provider_imports("from google import genai\n")
    assert find_provider_imports("import google.generativeai as g\n")
    assert find_provider_imports("from langchain_google_genai import ChatGoogleGenerativeAI\n")
    assert not find_provider_imports("import google.protobuf\nfrom pydantic import BaseModel\n")

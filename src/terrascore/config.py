"""Settings. The only module that reads environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlparse

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str
    gemini_model: str
    anthropic_model: str
    storage_dir: Path
    google_api_key: str | None = None
    anthropic_api_key: str | None = None


LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_REQUIRED = ("DATABASE_URL", "GEMINI_MODEL", "ANTHROPIC_MODEL", "STORAGE_DIR")


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _load(env_file: Path | None, environ: Mapping[str, str] | None) -> dict[str, str]:
    values: dict[str, str] = {}
    if env_file is not None and env_file.is_file():
        values.update(_parse_env_file(env_file))
    # Real environment variables win over the file, so CI and Docker can override it.
    values.update(os.environ if environ is None else environ)
    return values


def _build(values: Mapping[str, str]) -> Settings:
    missing = [k for k in _REQUIRED if not values.get(k)]
    if missing:
        raise ConfigError(f"missing required settings: {', '.join(missing)}")
    return Settings(
        database_url=values["DATABASE_URL"],
        gemini_model=values["GEMINI_MODEL"],
        anthropic_model=values["ANTHROPIC_MODEL"],
        storage_dir=Path(values["STORAGE_DIR"]),
        google_api_key=values.get("GOOGLE_API_KEY") or None,
        anthropic_api_key=values.get("ANTHROPIC_API_KEY") or None,
    )


def _database_name(url: str, values: Mapping[str, str]) -> str:
    try:
        parts = conninfo_to_dict(url)
    except ProgrammingError as e:
        raise ConfigError(f"DATABASE_URL is not a valid connection string: {e}") from e
    # libpq falls back to PGDATABASE, then to the user name, when the URL names no database.
    return (
        parts.get("dbname")
        or values.get("PGDATABASE")
        or parts.get("user")
        or values.get("PGUSER")
        or ""
    )


def get_settings(
    env_file: Path | None = Path(".env"), environ: Mapping[str, str] | None = None
) -> Settings:
    return _build(_load(env_file, environ))


def get_test_settings(
    env_file: Path | None = Path(".env"), environ: Mapping[str, str] | None = None
) -> Settings:
    """Settings pointing at the test database; refuses anything that could be the dev one."""
    values = _load(env_file, environ)
    settings = _build(values)
    # Judge the name libpq will actually use (query overrides, user-name default), so a dev URL
    # such as `.../app?dbname=app_test` cannot pass for a development database.
    dev_name = _database_name(settings.database_url, values)
    if dev_name.endswith("_test"):
        raise ConfigError(
            f"DATABASE_URL names {dev_name!r}: a development database must not end in _test"
        )
    test_url = values.get("TEST_DATABASE_URL")
    if not test_url:
        raise ConfigError("TEST_DATABASE_URL is not set")
    if test_url == settings.database_url:
        raise ConfigError("TEST_DATABASE_URL must differ from DATABASE_URL")
    parsed = urlparse(test_url)
    if parsed.scheme not in ("postgresql", "postgres"):
        raise ConfigError("TEST_DATABASE_URL must be a postgresql:// URL")
    # A query string can override the host or database name in the URL's path.
    if parsed.query:
        raise ConfigError("TEST_DATABASE_URL must not have a query string")
    if parsed.hostname not in LOCAL_HOSTS:
        raise ConfigError("the test database must be on this machine")
    if not parsed.path.lstrip("/").endswith("_test"):
        raise ConfigError("the test database name must end in _test")
    return replace(settings, database_url=test_url)

import pytest

from terrascore.config import ConfigError, get_settings, get_test_settings

BASE = {
    "DATABASE_URL": "postgresql://u:p@localhost/terrascore",
    "TEST_DATABASE_URL": "postgresql://u:p@localhost/terrascore_test",
    "GEMINI_MODEL": "g",
    "ANTHROPIC_MODEL": "a",
    "STORAGE_DIR": "./x",
}


@pytest.mark.parametrize("key", ["GEMINI_MODEL", "ANTHROPIC_MODEL"])
def test_missing_model_id_raises(key):
    env = {k: v for k, v in BASE.items() if k != key}
    with pytest.raises(ConfigError, match=key):
        get_settings(env_file=None, environ=env)


def test_no_model_id_has_a_default():
    env = {"DATABASE_URL": "x", "STORAGE_DIR": "y"}
    with pytest.raises(ConfigError) as e:
        get_settings(env_file=None, environ=env)
    assert "GEMINI_MODEL" in str(e.value) and "ANTHROPIC_MODEL" in str(e.value)


def test_env_file_is_read_without_dotenv(tmp_path):
    f = tmp_path / ".env"
    f.write_text("# c\nDATABASE_URL=d\nGEMINI_MODEL='g'\nANTHROPIC_MODEL=a\nSTORAGE_DIR=s\n")
    s = get_settings(env_file=f, environ={"ANTHROPIC_MODEL": "override"})
    assert (s.gemini_model, s.anthropic_model) == ("g", "override")


def test_test_settings_use_the_test_database():
    s = get_test_settings(env_file=None, environ=BASE)
    assert s.database_url.endswith("terrascore_test")


def test_test_database_equal_to_dev_refuses():
    env = {**BASE, "TEST_DATABASE_URL": BASE["DATABASE_URL"]}
    with pytest.raises(ConfigError):
        get_test_settings(env_file=None, environ=env)


def test_test_database_not_named_test_refuses():
    env = {**BASE, "TEST_DATABASE_URL": "postgresql://u:p@localhost/other"}
    with pytest.raises(ConfigError, match="_test"):
        get_test_settings(env_file=None, environ=env)


def test_test_database_url_with_a_query_string_refuses():
    env = {**BASE, "TEST_DATABASE_URL": BASE["TEST_DATABASE_URL"] + "?dbname=terrascore"}
    with pytest.raises(ConfigError, match="query"):
        get_test_settings(env_file=None, environ=env)


@pytest.mark.parametrize("host", ["db.example.com", "10.0.0.5", ""])
def test_test_database_on_a_non_local_host_refuses(host):
    env = {**BASE, "TEST_DATABASE_URL": f"postgresql://u:p@{host}/terrascore_test"}
    with pytest.raises(ConfigError, match="this machine"):
        get_test_settings(env_file=None, environ=env)


@pytest.mark.parametrize(
    "dev_url",
    [
        "postgresql://u:p@localhost/terrascore_test",
        # libpq lets the query string override the path, so judge the name it will use.
        "postgresql://u:p@localhost/terrascore?dbname=other_test",
        "postgresql://u:p@localhost/?dbname=other_test",
    ],
)
def test_development_database_named_test_refuses(dev_url):
    env = {
        **BASE,
        "DATABASE_URL": dev_url,
        "TEST_DATABASE_URL": "postgresql://u:p@localhost/x_test",
    }
    with pytest.raises(ConfigError, match="development database"):
        get_test_settings(env_file=None, environ=env)


def test_development_database_with_no_name_uses_the_user_name_libpq_would():
    env = {**BASE, "DATABASE_URL": "postgresql://app_test:p@localhost/"}
    with pytest.raises(ConfigError, match="development database"):
        get_test_settings(env_file=None, environ=env)


def test_development_database_url_that_is_not_a_connection_string_refuses():
    env = {**BASE, "DATABASE_URL": "this is not a connection string"}
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        get_test_settings(env_file=None, environ=env)

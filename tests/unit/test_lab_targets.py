import pytest

from reliability_lab.runtime import validate_api_url, validate_database_url, validate_redis_url


@pytest.mark.parametrize(
    ("validate", "url"),
    [
        (validate_api_url, "http://api:8000"),
        (validate_api_url, "http://127.0.0.1:8080"),
        (validate_api_url, "http://127.0.0.1:28072"),
        (validate_database_url, "postgresql://lab@db:5432/lab"),
        (validate_database_url, "postgresql://agent@127.0.0.1:25472/lab"),
        (validate_redis_url, "redis://redis:6379/0"),
        (validate_redis_url, "redis://127.0.0.1:26372/0"),
    ],
)
def test_recognizes_only_lab_routes(validate, url):
    assert validate(url) == url


@pytest.mark.parametrize(
    ("validate", "url"),
    [
        (validate_api_url, "https://example.invalid:8000"),
        (validate_api_url, "http://api:8000/other"),
        (validate_api_url, "http://api:8000?url=http://example.invalid"),
        (validate_database_url, "postgresql://lab@production.invalid:5432/lab"),
        (validate_database_url, "postgresql://lab@db:5432/lab?host=example.invalid"),
        (validate_database_url, "postgresql://lab@db:5432/other"),
        (validate_database_url, "postgresql://lab@127.0.0.1:5432/lab"),
        (validate_redis_url, "redis://example.invalid:6379/0"),
        (validate_redis_url, "redis://redis:6379/1"),
        (validate_redis_url, "redis://127.0.0.1:6379/0"),
    ],
)
def test_refuses_remote_or_nonlab_routes_without_connecting(validate, url):
    with pytest.raises(ValueError, match="isolated lab"):
        validate(url)


@pytest.mark.parametrize("variable", ["PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"])
def test_repository_refuses_ambient_libpq_routing(monkeypatch, variable):
    from reliability_lab.repository import Repository

    monkeypatch.setenv(variable, "synthetic-override")
    repo = Repository("postgresql://agent@127.0.0.1:25472/lab")
    with pytest.raises(ValueError, match="ambient libpq overrides"):
        repo.connection()

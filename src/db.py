from __future__ import annotations

from contextlib import contextmanager
from importlib import import_module
from typing import Iterator
from urllib.parse import quote_plus

from src.settings import get_optional_env


def get_database_url() -> str:
    direct_url = get_optional_env("DATABASE_URL", "")
    if direct_url:
        return direct_url

    host = get_optional_env("POSTGRES_HOST", "")
    if not host:
        return ""

    port = get_optional_env("POSTGRES_PORT", "5432")
    dbname = get_optional_env("POSTGRES_DB", "hormozi")
    user = get_optional_env("POSTGRES_USER", "hormozi")
    password = get_optional_env("POSTGRES_PASSWORD", "")

    if password:
        userinfo = f"{quote_plus(user)}:{quote_plus(password)}"
    else:
        userinfo = quote_plus(user)

    return f"postgresql://{userinfo}@{host}:{port}/{quote_plus(dbname)}"


def has_database_config() -> bool:
    return bool(get_database_url())


def require_psycopg():
    try:
        return import_module("psycopg")
    except ImportError as exc:
        raise RuntimeError(
            "Postgres backend requires 'psycopg'. Install dependencies from requirements.txt."
        ) from exc


@contextmanager
def postgres_connection() -> Iterator[object]:
    psycopg = require_psycopg()
    connection = psycopg.connect(get_database_url())
    try:
        yield connection
    finally:
        connection.close()

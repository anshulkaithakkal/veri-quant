import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from veriquant.store import Store


@pytest.fixture
def store() -> Iterator[Store]:
    """A store in its own schema, removed afterwards."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TEST_DATABASE_URL to run the Postgres tests")
    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            with Store(make_conninfo(url, options=f"-c search_path={schema}")) as store:
                store.create_tables()
                yield store
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")

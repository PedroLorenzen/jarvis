import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo


@pytest.fixture(autouse=True)
def isolate_provider_configuration(monkeypatch):
    # Tests must never use credentials from the private root environment.
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'synthetic-test-placeholder')
    monkeypatch.setenv('ANTHROPIC_MODEL', 'claude-haiku-5-5')


@pytest.fixture
def test_database():
    database_url = os.getenv('JARVIS_TEST_DATABASE_URL')
    if not database_url:
        pytest.skip('Set JARVIS_TEST_DATABASE_URL for the local PoC database')

    schema = 'poc_test_' + uuid4().hex
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        try:
            connection_string = make_conninfo(
                database_url, options=f'-c search_path={schema},public -c statement_timeout=5000',
                connect_timeout='5',
            )
            init_sql = Path(__file__).resolve().parents[3] / 'infrastructure/init.sql'
            with psycopg.connect(connection_string) as connection:
                connection.execute(init_sql.read_text(encoding='utf-8'))
            yield connection_string
        finally:
            admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))

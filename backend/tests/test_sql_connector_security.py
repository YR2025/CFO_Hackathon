from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import decrypt_json_payload, encrypt_json_payload
from app.services.sql_connector import (
    SqlSecurityError,
    assert_read_only_sql,
    build_allowlisted_select_query,
    validate_safe_identifier,
)
from tests.conftest import create_user_and_company


@pytest.mark.parametrize(
    "bad_sql",
    [
        "DELETE FROM transactions",
        "UPDATE transactions SET amount = 0",
        "INSERT INTO transactions VALUES (1)",
        "DROP TABLE transactions",
        "ALTER TABLE transactions ADD COLUMN x INT",
        "TRUNCATE TABLE transactions",
        "SELECT * FROM transactions; DROP TABLE users",
        "SELECT * FROM transactions -- comment bypass",
        "SELECT * FROM transactions /* block comment */",
        "GRANT ALL ON transactions TO public",
        "EXEC sp_executesql N'SELECT 1'",
    ],
)
def test_read_only_sql_guard_blocks_all_writes_and_injections(bad_sql: str):
    with pytest.raises(SqlSecurityError):
        assert_read_only_sql(bad_sql)


def test_allowlisted_select_query_builder_enforces_identifiers_and_allowlist():
    sql, params = build_allowlisted_select_query(
        source_type="postgresql",
        schema_name="public",
        table_name="erp_invoices",
        columns=["id", "invoice_date", "amount"],
        allowed_columns={"id", "invoice_date", "amount", "updated_at"},
        cursor_column="updated_at",
        last_cursor_value="2026-01-01T00:00:00",
        limit=100,
    )
    assert sql.startswith('SELECT "id", "invoice_date", "amount" FROM "public"."erp_invoices"')
    assert 'WHERE "updated_at" > %s ORDER BY "updated_at" ASC LIMIT %s' in sql
    assert params == ["2026-01-01T00:00:00", 100]

    # Reject column not in allowlist
    with pytest.raises(SqlSecurityError):
        build_allowlisted_select_query(
            source_type="postgresql",
            schema_name="public",
            table_name="erp_invoices",
            columns=["secret_col"],
            allowed_columns={"id", "amount"},
        )

    # Reject SQL injection in table/column identifier
    with pytest.raises(SqlSecurityError):
        validate_safe_identifier("invoices; DROP TABLE users;--", "table_name")


def test_sql_credentials_encrypted_at_rest_and_never_exposed_in_api(client: TestClient, db_session: Session):
    _, _, headers = create_user_and_company(db_session, "sqlsec@example.com", "SQL Sec Corp", "EGP")

    secret_pw = "SuperSecretReadOnlyPass#99!"
    res = client.post(
        "/api/v1/data-sources/sql?skip_connection_check=true",
        headers=headers,
        json={
            "name": "External ERP Postgres",
            "source_type": "postgresql",
            "host": "db.internal.local",
            "port": 5432,
            "database": "erp_readonly",
            "username": "ro_analytics",
            "password": secret_pw,
            "ssl_mode": "require",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()

    # Password must NEVER appear in response JSON
    assert secret_pw not in res.text
    assert "password" not in (body.get("safe_config") or {})
    assert body["safe_config"]["has_password"] is True
    assert body["safe_config"]["host"] == "db.internal.local"

    # Also verify encryption round-trip works properly
    encrypted = encrypt_json_payload({"password": secret_pw, "host": "db.internal.local"})
    assert secret_pw not in encrypted
    assert decrypt_json_payload(encrypted)["password"] == secret_pw

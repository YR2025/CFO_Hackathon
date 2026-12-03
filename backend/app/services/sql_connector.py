from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterator

from sqlalchemy.orm import Session

from app.core.security import decrypt_json_payload
from app.models import Company, DataSource, ImportJob
from app.schemas.ingestion import (
    SqlColumnInfo,
    SqlConnectionConfig,
    SqlTableInfo,
    SqlTablePreviewResponse,
    SqlTestResponse,
)
from app.services.importer import execute_transactional_import, suggest_column_mapping, validate_and_normalize_rows

logger = logging.getLogger(__name__)

# Strict safe SQL identifier pattern (alphanumeric + underscore, must start with letter or underscore)
SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")

# Disallowed write/DDL/admin SQL keywords for defense-in-depth validation
FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|MERGE|REPLACE|"
    r"COPY|EXEC|EXECUTE|CALL|SET|PRAGMA|ATTACH|DETACH|VACUUM|LOCK|UNLOCK|"
    r"COMMIT|ROLLBACK|SAVEPOINT|INTO\s+OUTFILE|LOAD\s+DATA"
    r")\b",
    re.IGNORECASE,
)


class SqlSecurityError(ValueError):
    """Raised when a SQL identifier, statement, or connector operation violates read-only safety."""


def validate_safe_identifier(identifier: str, label: str = "identifier") -> str:
    if not identifier or not SAFE_IDENTIFIER_RE.fullmatch(identifier):
        raise SqlSecurityError(
            f"Invalid {label} '{identifier}'. Only letters, numbers, and underscores are permitted."
        )
    return identifier


def assert_read_only_sql(sql: str) -> None:
    """
    Defense-in-depth read-only guard.
    SmartLedger never executes arbitrary user SQL; even internally generated queries
    are verified to be single SELECT statements with zero DDL/DML tokens or semicolons.
    """
    stripped = sql.strip()
    if not stripped:
        raise SqlSecurityError("Empty SQL statement is not allowed.")
    # Disallow multi-statement queries
    if ";" in stripped.rstrip(";"):
        raise SqlSecurityError("Multi-statement SQL queries are strictly prohibited.")
    # Disallow SQL comments that could mask payloads
    if "--" in stripped or "/*" in stripped or "*/" in stripped:
        raise SqlSecurityError("SQL comments are not permitted in connector queries.")
    if not stripped.upper().startswith("SELECT "):
        raise SqlSecurityError("Only read-only SELECT queries are allowed.")
    if FORBIDDEN_SQL_KEYWORDS.search(stripped):
        raise SqlSecurityError("Write, DDL, or administrative SQL operations are strictly prohibited.")


def quote_identifier(source_type: str, identifier: str) -> str:
    validate_safe_identifier(identifier)
    if source_type == "mysql":
        return f"`{identifier}`"
    return f'"{identifier}"'


def _serialize_cell(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", errors="replace")
    return value


@contextmanager
def open_read_only_connection(source_type: str, config: dict[str, Any]) -> Iterator[Any]:
    """
    Open a strictly read-only PostgreSQL or MySQL connection.
    Never logs credentials. Enforces session-level read-only transaction mode immediately.
    """
    host = config["host"]
    port = int(config["port"])
    database = config["database"]
    username = config["username"]
    password = config.get("password", "")
    ssl_mode = config.get("ssl_mode", "prefer")

    if source_type == "postgresql":
        import psycopg

        conn = psycopg.connect(
            host=host,
            port=port,
            dbname=database,
            user=username,
            password=password,
            sslmode=ssl_mode,
            connect_timeout=8,
            autocommit=False,
        )
        try:
            with conn.cursor() as cur:
                cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            conn.commit()
            yield conn
        finally:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.close()

    elif source_type == "mysql":
        import pymysql

        conn = pymysql.connect(
            host=host,
            port=port,
            database=database,
            user=username,
            password=password,
            connect_timeout=8,
            read_timeout=15,
            autocommit=False,
            cursorclass=pymysql.cursors.Cursor,
        )
        try:
            with conn.cursor() as cur:
                cur.execute("SET SESSION TRANSACTION READ ONLY")
            conn.commit()
            yield conn
        finally:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.close()
    else:
        raise SqlSecurityError(f"Unsupported SQL connector type: {source_type}")


def test_sql_connection(cfg: SqlConnectionConfig) -> SqlTestResponse:
    config_dict = {
        "host": cfg.host,
        "port": cfg.port,
        "database": cfg.database,
        "username": cfg.username,
        "password": cfg.password,
        "ssl_mode": cfg.ssl_mode,
    }
    try:
        with open_read_only_connection(cfg.source_type, config_dict) as conn:
            with conn.cursor() as cur:
                if cfg.source_type == "postgresql":
                    cur.execute("SELECT version(), current_setting('default_transaction_read_only')")
                    row = cur.fetchone()
                    version = str(row[0]) if row else "PostgreSQL"
                    ro_verified = bool(row and str(row[1]).lower() == "on")
                else:
                    cur.execute("SELECT VERSION(), @@transaction_read_only")
                    row = cur.fetchone()
                    version = str(row[0]) if row else "MySQL"
                    ro_verified = bool(row and str(row[1]) in ("1", "ON", "True", "true"))
            return SqlTestResponse(
                ok=True,
                message="Connection validated in read-only mode.",
                server_version=version[:120],
                read_only_verified=ro_verified,
            )
    except Exception as exc:
        logger.warning("SQL connection test failed for %s:%s/%s (%s)", cfg.host, cfg.port, cfg.database, type(exc).__name__)
        return SqlTestResponse(
            ok=False,
            message=f"Connection failed: {type(exc).__name__}: {exc}",
            server_version=None,
            read_only_verified=False,
        )


def discover_sql_tables(data_source: DataSource) -> list[SqlTableInfo]:
    if not data_source.encrypted_config:
        raise SqlSecurityError("SQL data source has no connection configuration.")
    config = decrypt_json_payload(data_source.encrypted_config)

    with open_read_only_connection(data_source.source_type, config) as conn:
        with conn.cursor() as cur:
            if data_source.source_type == "postgresql":
                query = (
                    "SELECT table_schema, table_name, table_type "
                    "FROM information_schema.tables "
                    "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
                    "AND table_type IN ('BASE TABLE', 'VIEW') "
                    "ORDER BY table_schema, table_name"
                )
                assert_read_only_sql(query)
                cur.execute(query)
            else:
                query = (
                    "SELECT table_schema, table_name, table_type "
                    "FROM information_schema.tables "
                    "WHERE table_schema = %s "
                    "AND table_type IN ('BASE TABLE', 'VIEW') "
                    "ORDER BY table_name"
                )
                assert_read_only_sql(query)
                cur.execute(query, (config["database"],))
            rows = cur.fetchall()

    tables: list[SqlTableInfo] = []
    for schema_name, table_name, table_type in rows:
        if SAFE_IDENTIFIER_RE.fullmatch(str(schema_name)) and SAFE_IDENTIFIER_RE.fullmatch(str(table_name)):
            tables.append(
                SqlTableInfo(
                    schema_name=str(schema_name),
                    table_name=str(table_name),
                    table_type=str(table_type),
                )
            )
    return tables


def _discover_table_columns(conn: Any, source_type: str, schema_name: str, table_name: str) -> list[SqlColumnInfo]:
    validate_safe_identifier(schema_name, "schema_name")
    validate_safe_identifier(table_name, "table_name")

    query = (
        "SELECT column_name, data_type, is_nullable "
        "FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position"
    )
    assert_read_only_sql(query)
    with conn.cursor() as cur:
        cur.execute(query, (schema_name, table_name))
        rows = cur.fetchall()
    if not rows:
        raise SqlSecurityError(f"Table '{schema_name}.{table_name}' was not found or is not accessible.")
    return [
        SqlColumnInfo(
            name=str(r[0]),
            data_type=str(r[1]),
            is_nullable=str(r[2]).upper() == "YES",
        )
        for r in rows
        if SAFE_IDENTIFIER_RE.fullmatch(str(r[0]))
    ]


def build_allowlisted_select_query(
    source_type: str,
    schema_name: str,
    table_name: str,
    columns: list[str],
    allowed_columns: set[str],
    cursor_column: str | None = None,
    last_cursor_value: str | None = None,
    limit: int | None = None,
) -> tuple[str, list[Any]]:
    """
    Construct a strictly parameterized SELECT query using only allowlisted schema/table/column identifiers.
    """
    validate_safe_identifier(schema_name, "schema_name")
    validate_safe_identifier(table_name, "table_name")

    if not columns:
        raise SqlSecurityError("At least one column must be selected.")

    quoted_cols: list[str] = []
    for col in columns:
        validate_safe_identifier(col, "column_name")
        if col not in allowed_columns:
            raise SqlSecurityError(f"Column '{col}' is not in the allowlist for '{schema_name}.{table_name}'.")
        quoted_cols.append(quote_identifier(source_type, col))

    table_ref = f"{quote_identifier(source_type, schema_name)}.{quote_identifier(source_type, table_name)}"
    sql = f"SELECT {', '.join(quoted_cols)} FROM {table_ref}"
    params: list[Any] = []

    if cursor_column:
        validate_safe_identifier(cursor_column, "cursor_column")
        if cursor_column not in allowed_columns:
            raise SqlSecurityError(f"Cursor column '{cursor_column}' is not in the table column allowlist.")
        q_cursor = quote_identifier(source_type, cursor_column)
        if last_cursor_value is not None:
            sql += f" WHERE {q_cursor} > %s"
            params.append(last_cursor_value)
        sql += f" ORDER BY {q_cursor} ASC"

    if limit is not None:
        safe_limit = max(1, min(int(limit), 50000))
        sql += " LIMIT %s"
        params.append(safe_limit)

    assert_read_only_sql(sql)
    return sql, params


def preview_sql_table(
    data_source: DataSource,
    schema_name: str,
    table_name: str,
    limit: int = 20,
    target_entity: str = "transactions",
) -> SqlTablePreviewResponse:
    if not data_source.encrypted_config:
        raise SqlSecurityError("SQL data source has no connection configuration.")
    config = decrypt_json_payload(data_source.encrypted_config)

    with open_read_only_connection(data_source.source_type, config) as conn:
        columns = _discover_table_columns(conn, data_source.source_type, schema_name, table_name)
        col_names = [c.name for c in columns]
        sql, params = build_allowlisted_select_query(
            source_type=data_source.source_type,
            schema_name=schema_name,
            table_name=table_name,
            columns=col_names,
            allowed_columns=set(col_names),
            limit=limit,
        )
        with conn.cursor() as cur:
            cur.execute(sql, params)
            fetched = cur.fetchall()

    sample_rows = [
        {col_names[i]: _serialize_cell(row[i]) for i in range(len(col_names))}
        for row in fetched
    ]

    suggested_cursors = [
        c.name
        for c in columns
        if c.name.lower() in ("updated_at", "modified_at", "id", "created_at")
        or "timestamp" in c.data_type.lower()
        or "int" in c.data_type.lower()
    ]

    return SqlTablePreviewResponse(
        schema_name=schema_name,
        table_name=table_name,
        columns=columns,
        sample_rows=sample_rows,
        suggested_mapping=suggest_column_mapping(col_names, target_entity=target_entity),
        suggested_cursor_columns=suggested_cursors,
    )


def fetch_sql_mapped_rows(
    data_source: DataSource,
    limit: int | None = None,
) -> tuple[list[dict[str, Any]], str, str | None]:
    """
    Fetch rows from configured SQL table using allowlisted columns.
    Returns (rows, sync_mode ['incremental'|'full'], max_cursor_value).
    """
    if not data_source.encrypted_config or not data_source.table_mapping:
        raise SqlSecurityError("SQL data source is missing connection configuration or table mapping.")

    config = decrypt_json_payload(data_source.encrypted_config)
    tm = data_source.table_mapping
    schema_name = tm["schema_name"]
    table_name = tm["table_name"]
    column_mapping: dict[str, str] = tm.get("column_mapping") or {}

    selected_cols = sorted(set(v for v in column_mapping.values() if v))
    cursor_col = data_source.sync_cursor_column
    if cursor_col and cursor_col not in selected_cols:
        selected_cols.append(cursor_col)

    sync_mode = "incremental" if (cursor_col and data_source.last_cursor_value is not None) else "full"

    with open_read_only_connection(data_source.source_type, config) as conn:
        columns = _discover_table_columns(conn, data_source.source_type, schema_name, table_name)
        allowed_cols = {c.name for c in columns}
        sql, params = build_allowlisted_select_query(
            source_type=data_source.source_type,
            schema_name=schema_name,
            table_name=table_name,
            columns=selected_cols,
            allowed_columns=allowed_cols,
            cursor_column=cursor_col,
            last_cursor_value=data_source.last_cursor_value if sync_mode == "incremental" else None,
            limit=limit,
        )
        with conn.cursor() as cur:
            cur.execute(sql, params)
            fetched = cur.fetchall()

    rows = [
        {selected_cols[i]: _serialize_cell(row[i]) for i in range(len(selected_cols))}
        for row in fetched
    ]

    max_cursor: str | None = None
    if cursor_col and rows:
        cursor_vals = [str(r[cursor_col]) for r in rows if r.get(cursor_col) is not None]
        if cursor_vals:
            max_cursor = cursor_vals[-1]

    return rows, sync_mode, max_cursor


def sync_sql_data_source(
    db: Session,
    company: Company,
    data_source: DataSource,
    user_id: Any = None,
) -> tuple[ImportJob, list[Any]]:
    if not data_source.table_mapping:
        raise SqlSecurityError("Please configure table and column mapping before syncing.")

    tm = data_source.table_mapping
    target_entity = tm.get("target_entity", "transactions")
    column_mapping = tm.get("column_mapping") or {}
    default_currency = tm.get("default_currency") or company.base_currency

    import_job = ImportJob(
        company_id=company.id,
        data_source_id=data_source.id,
        job_type="sql_sync",
        target_entity=target_entity,
        status="uploaded",
        sheet_name=f"{tm['schema_name']}.{tm['table_name']}",
        column_mapping=column_mapping,
        created_by_user_id=user_id,
    )
    db.add(import_job)
    db.flush()

    try:
        rows, sync_mode, max_cursor = fetch_sql_mapped_rows(data_source)
    except Exception as exc:
        import_job.status = "failed"
        import_job.completed_at = datetime.now(timezone.utc)
        import_job.summary_metadata = {"error": str(exc)}
        data_source.status = "error"
        data_source.last_error_message = str(exc)
        db.commit()
        raise

    job, errors = execute_transactional_import(
        db=db,
        company=company,
        data_source=data_source,
        import_job=import_job,
        raw_rows=rows,
        column_mapping=column_mapping,
        target_entity=target_entity,
        default_currency=default_currency,
    )

    if data_source.sync_cursor_column and max_cursor is not None:
        data_source.last_cursor_value = max_cursor
        meta = dict(job.summary_metadata or {})
        meta["sync_mode"] = sync_mode
        meta["new_cursor_value"] = max_cursor
        job.summary_metadata = meta
        db.commit()
        db.refresh(job)

    return job, errors


def preview_sql_sync_validation(
    db: Session,
    company: Company,
    data_source: DataSource,
    sample_limit: int = 100,
):
    rows, sync_mode, _ = fetch_sql_mapped_rows(data_source, limit=sample_limit)
    tm = data_source.table_mapping or {}
    preview_results, valid_records, errors = validate_and_normalize_rows(
        db=db,
        company=company,
        data_source_id=data_source.id,
        raw_rows=rows,
        column_mapping=tm.get("column_mapping") or {},
        target_entity=tm.get("target_entity", "transactions"),
        default_currency=tm.get("default_currency") or company.base_currency,
    )
    return {
        "data_source_id": data_source.id,
        "schema_name": tm.get("schema_name", ""),
        "table_name": tm.get("table_name", ""),
        "sync_mode": sync_mode,
        "total_rows_sampled": len(rows),
        "valid_rows": len(valid_records),
        "invalid_rows": sum(1 for r in preview_results if r.status == "invalid"),
        "duplicate_rows": sum(1 for r in preview_results if r.status == "duplicate"),
        "preview_rows": preview_results[:50],
        "errors": errors[:100],
    }

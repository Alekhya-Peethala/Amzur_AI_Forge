"""MySQL database service: connection management, schema introspection, and query execution."""

import logging
import re

import pymysql
import pymysql.cursors

from app.config import settings

logger = logging.getLogger(__name__)

# Pattern matching destructive SQL statements
_DESTRUCTIVE_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|RENAME|GRANT|REVOKE|CALL|EXEC|EXECUTE|LOAD|SET)\b",
    re.IGNORECASE,
)


def _get_connection(database: str | None = None) -> pymysql.Connection:
    """Create a new MySQL connection for the given database."""
    ssl_config = None
    if settings.MYSQL_SSL_MODE.upper() in ("REQUIRED", "VERIFY_CA", "VERIFY_IDENTITY"):
        ssl_config = {"ssl": True}

    return pymysql.connect(
        host=settings.MYSQL_HOST,
        port=settings.MYSQL_PORT,
        user=settings.MYSQL_USER,
        password=settings.MYSQL_PASSWORD,
        database=database or settings.MYSQL_DATABASE or None,
        ssl=ssl_config,
        connect_timeout=10,
        read_timeout=settings.MYSQL_QUERY_TIMEOUT,
        write_timeout=settings.MYSQL_QUERY_TIMEOUT,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def list_schemas() -> list[str]:
    """List all accessible MySQL schemas/databases, excluding system schemas."""
    system_schemas = {"information_schema", "mysql", "performance_schema", "sys"}
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW DATABASES")
            rows = cur.fetchall()
            return sorted(
                row["Database"] for row in rows
                if row["Database"].lower() not in system_schemas
            )
    finally:
        conn.close()


def get_schema_tables(database: str) -> list[dict]:
    """Get tables with column details for a database.

    Returns list of {table_name, columns: [{name, type, nullable, key, default, extra}]}.
    """
    conn = _get_connection(database)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES")
            tables = [list(row.values())[0] for row in cur.fetchall()]

            result = []
            for table in tables:
                cur.execute(f"DESCRIBE `{table}`")
                columns = []
                for col in cur.fetchall():
                    columns.append({
                        "name": col["Field"],
                        "type": col["Type"],
                        "nullable": col["Null"] == "YES",
                        "key": col["Key"] or None,
                        "default": col["Default"],
                        "extra": col["Extra"] or None,
                    })
                result.append({"table_name": table, "columns": columns})

            return result
    finally:
        conn.close()


def get_foreign_keys(database: str) -> list[dict]:
    """Get foreign key relationships for a database."""
    conn = _get_connection("information_schema")
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    TABLE_NAME, COLUMN_NAME,
                    REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME,
                    CONSTRAINT_NAME
                FROM KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = %s
                  AND REFERENCED_TABLE_NAME IS NOT NULL
                ORDER BY TABLE_NAME, COLUMN_NAME
                """,
                (database,),
            )
            return [
                {
                    "table": row["TABLE_NAME"],
                    "column": row["COLUMN_NAME"],
                    "ref_table": row["REFERENCED_TABLE_NAME"],
                    "ref_column": row["REFERENCED_COLUMN_NAME"],
                    "constraint": row["CONSTRAINT_NAME"],
                }
                for row in cur.fetchall()
            ]
    finally:
        conn.close()


def build_schema_context(database: str) -> str:
    """Build a text representation of the database schema for LLM context."""
    tables = get_schema_tables(database)
    fks = get_foreign_keys(database)

    parts = [f"Database: `{database}`\n"]

    for table_info in tables:
        tname = table_info["table_name"]
        cols = table_info["columns"]
        col_lines = []
        for c in cols:
            line = f"  - `{c['name']}` {c['type']}"
            if c["key"] == "PRI":
                line += " PRIMARY KEY"
            elif c["key"] == "UNI":
                line += " UNIQUE"
            elif c["key"] == "MUL":
                line += " INDEX"
            if not c["nullable"]:
                line += " NOT NULL"
            if c["extra"]:
                line += f" {c['extra']}"
            col_lines.append(line)

        parts.append(f"Table `{tname}`:\n" + "\n".join(col_lines))

    # Add foreign keys
    if fks:
        fk_lines = []
        for fk in fks:
            fk_lines.append(
                f"  - `{fk['table']}`.`{fk['column']}` → `{fk['ref_table']}`.`{fk['ref_column']}`"
            )
        parts.append("Foreign Keys:\n" + "\n".join(fk_lines))

    return "\n\n".join(parts)


def validate_sql(sql: str) -> str:
    """Validate that SQL is read-only. Returns cleaned SQL or raises ValueError."""
    cleaned = sql.strip().rstrip(";").strip()

    if not cleaned:
        raise ValueError("Empty SQL query.")

    if _DESTRUCTIVE_PATTERN.search(cleaned):
        raise ValueError(
            "Only SELECT queries are allowed. Destructive operations "
            "(INSERT, UPDATE, DELETE, DROP, ALTER, etc.) are blocked."
        )

    # Must start with SELECT, WITH, or SHOW
    first_word = cleaned.split()[0].upper()
    if first_word not in ("SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN"):
        raise ValueError(
            f"Only SELECT queries are allowed. Got: {first_word}"
        )

    return cleaned


def execute_query(database: str, sql: str) -> dict:
    """Execute a validated read-only SQL query and return results.

    Returns {columns: [...], rows: [...], row_count: int, truncated: bool}.
    Raises ValueError for invalid/destructive SQL.
    Raises RuntimeError for connection/execution errors.
    """
    cleaned_sql = validate_sql(sql)
    max_rows = settings.MYSQL_MAX_ROWS

    # Add LIMIT if not already present
    if "LIMIT" not in cleaned_sql.upper():
        exec_sql = f"{cleaned_sql} LIMIT {max_rows + 1}"
    else:
        exec_sql = cleaned_sql

    conn = _get_connection(database)
    try:
        with conn.cursor() as cur:
            cur.execute(exec_sql)
            rows = cur.fetchall()

            truncated = len(rows) > max_rows
            if truncated:
                rows = rows[:max_rows]

            columns = [desc[0] for desc in cur.description] if cur.description else []

            # Convert non-serialisable values to strings
            clean_rows = []
            for row in rows:
                clean_row = {}
                for k, v in row.items():
                    if v is None:
                        clean_row[k] = None
                    elif isinstance(v, (int, float, bool)):
                        clean_row[k] = v
                    else:
                        clean_row[k] = str(v)
                clean_rows.append(clean_row)

            logger.info("SQL executed on %s: %s → %d rows", database, cleaned_sql[:200], len(clean_rows))

            return {
                "columns": columns,
                "rows": clean_rows,
                "row_count": len(clean_rows),
                "truncated": truncated,
            }
    except pymysql.OperationalError as e:
        raise RuntimeError(f"Query execution error: {e}") from e
    except pymysql.ProgrammingError as e:
        raise RuntimeError(f"SQL error: {e}") from e
    finally:
        conn.close()


def test_connection(database: str | None = None) -> bool:
    """Test if MySQL connection works."""
    try:
        conn = _get_connection(database)
        conn.ping()
        conn.close()
        return True
    except Exception:
        return False

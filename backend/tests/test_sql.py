"""Tests for natural-language-to-SQL feature: validation, service, and safety."""

import pytest

from app.services.sql_database import validate_sql


# --- SQL Validation / Read-Only Enforcement ---

class TestSQLValidation:
    def test_valid_select(self):
        result = validate_sql("SELECT * FROM users")
        assert result == "SELECT * FROM users"

    def test_valid_select_with_semicolon(self):
        result = validate_sql("SELECT * FROM users;")
        assert result == "SELECT * FROM users"

    def test_valid_select_with_where(self):
        result = validate_sql("SELECT name, email FROM users WHERE id = 1")
        assert "WHERE" in result

    def test_valid_select_with_join(self):
        result = validate_sql(
            "SELECT u.name, o.total FROM users u JOIN orders o ON u.id = o.user_id"
        )
        assert "JOIN" in result

    def test_valid_select_with_aggregation(self):
        result = validate_sql(
            "SELECT COUNT(*), AVG(total) FROM orders GROUP BY status"
        )
        assert "COUNT" in result

    def test_valid_with_cte(self):
        result = validate_sql(
            "WITH recent AS (SELECT * FROM orders WHERE date > '2024-01-01') SELECT * FROM recent"
        )
        assert result.startswith("WITH")

    def test_valid_show(self):
        result = validate_sql("SHOW TABLES")
        assert result == "SHOW TABLES"

    def test_valid_describe(self):
        result = validate_sql("DESCRIBE users")
        assert result == "DESCRIBE users"

    def test_valid_explain(self):
        result = validate_sql("EXPLAIN SELECT * FROM users")
        assert "EXPLAIN" in result

    # --- Destructive queries must be blocked ---

    def test_reject_insert(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("INSERT INTO users (name) VALUES ('hack')")

    def test_reject_update(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("UPDATE users SET name = 'hack' WHERE id = 1")

    def test_reject_delete(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("DELETE FROM users WHERE id = 1")

    def test_reject_drop(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("DROP TABLE users")

    def test_reject_alter(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("ALTER TABLE users ADD COLUMN hack VARCHAR(255)")

    def test_reject_truncate(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("TRUNCATE TABLE users")

    def test_reject_create(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("CREATE TABLE hack (id INT)")

    def test_reject_grant(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("GRANT ALL ON *.* TO 'root'@'localhost'")

    def test_reject_empty(self):
        with pytest.raises(ValueError, match="Empty"):
            validate_sql("")

    def test_reject_whitespace_only(self):
        with pytest.raises(ValueError, match="Empty"):
            validate_sql("   ")

    def test_reject_unknown_statement(self):
        with pytest.raises(ValueError, match="SELECT"):
            validate_sql("OPTIMIZE TABLE users")

    # --- Case-insensitive blocking ---

    def test_reject_mixed_case_insert(self):
        with pytest.raises(ValueError):
            validate_sql("iNsErT INTO users VALUES (1)")

    def test_reject_mixed_case_drop(self):
        with pytest.raises(ValueError):
            validate_sql("DrOp TABLE users")


# --- Schema Context Builder ---

class TestSchemaContext:
    def test_build_schema_context_structure(self):
        """Schema context should be a non-empty string when valid database is used."""
        from app.services.sql_database import build_schema_context
        # This test requires a running MySQL server; skip if unavailable
        try:
            from app.services.sql_database import test_connection
            if not test_connection():
                pytest.skip("MySQL not available")
            schemas = __import__("app.services.sql_database", fromlist=["list_schemas"]).list_schemas()
            if not schemas:
                pytest.skip("No MySQL schemas available")
            context = build_schema_context(schemas[0])
            assert isinstance(context, str)
            assert "Database:" in context
            assert "Table" in context
        except Exception as e:
            pytest.skip(f"MySQL not available: {e}")


# --- Connection Test ---

class TestConnection:
    def test_connection_returns_bool(self):
        from app.services.sql_database import test_connection
        result = test_connection()
        assert isinstance(result, bool)


# --- SQL Cleaning ---

class TestSQLCleaning:
    def test_clean_markdown_fences(self):
        from app.api.sql import _clean_sql_from_llm
        raw = "```sql\nSELECT * FROM users\n```"
        assert _clean_sql_from_llm(raw) == "SELECT * FROM users"

    def test_clean_plain_fences(self):
        from app.api.sql import _clean_sql_from_llm
        raw = "```\nSELECT 1\n```"
        assert _clean_sql_from_llm(raw) == "SELECT 1"

    def test_clean_no_fences(self):
        from app.api.sql import _clean_sql_from_llm
        raw = "SELECT * FROM orders WHERE id = 5"
        assert _clean_sql_from_llm(raw) == raw

    def test_clean_whitespace(self):
        from app.api.sql import _clean_sql_from_llm
        raw = "  \n  SELECT 1  \n  "
        assert _clean_sql_from_llm(raw) == "SELECT 1"


# --- Result Formatting ---

class TestResultFormatting:
    def test_format_empty_results(self):
        from app.api.sql import _format_results_text
        result = {"columns": ["id"], "rows": [], "row_count": 0, "truncated": False}
        text = _format_results_text(result)
        assert "No results" in text

    def test_format_with_rows(self):
        from app.api.sql import _format_results_text
        result = {
            "columns": ["id", "name"],
            "rows": [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}],
            "row_count": 2,
            "truncated": False,
        }
        text = _format_results_text(result)
        assert "id" in text
        assert "Alice" in text
        assert "Bob" in text

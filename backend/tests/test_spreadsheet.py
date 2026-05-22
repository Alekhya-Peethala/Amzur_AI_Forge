"""Tests for spreadsheet query feature: CSV/Excel parsing, Google Sheets, agent, API endpoints."""

import io
import pytest
from unittest.mock import patch, MagicMock
import pandas as pd

from app.services.sheets_service import (
    extract_spreadsheet_id,
    load_csv_as_dataframe,
    load_excel_as_dataframe,
)
from app.services.spreadsheet_agent import run_spreadsheet_query


# --- extract_spreadsheet_id ---

class TestExtractSpreadsheetId:
    def test_standard_url(self):
        url = "https://docs.google.com/spreadsheets/d/1aBcDeFgHiJkLmNoPqRsTuVwXyZ/edit"
        assert extract_spreadsheet_id(url) == "1aBcDeFgHiJkLmNoPqRsTuVwXyZ"

    def test_url_with_gid(self):
        url = "https://docs.google.com/spreadsheets/d/1aBcDeFgHiJkLmNoPqRsTuVwXyZ/edit#gid=0"
        assert extract_spreadsheet_id(url) == "1aBcDeFgHiJkLmNoPqRsTuVwXyZ"

    def test_url_with_trailing_slash(self):
        url = "https://docs.google.com/spreadsheets/d/1aBcDeFgHiJkLmNoPqRsTuVwXyZ/"
        assert extract_spreadsheet_id(url) == "1aBcDeFgHiJkLmNoPqRsTuVwXyZ"

    def test_bare_id(self):
        result = extract_spreadsheet_id("1aBcDeFgHiJkLmNoPqRsTuVwXyZ")
        assert result == "1aBcDeFgHiJkLmNoPqRsTuVwXyZ"

    def test_invalid_url_raises(self):
        with pytest.raises(ValueError, match="extract"):
            extract_spreadsheet_id("https://example.com/not-a-sheet")


# --- load_csv_as_dataframe ---

class TestLoadCSV:
    def test_basic_csv(self):
        csv_data = b"name,age,city\nAlice,30,NYC\nBob,25,LA\n"
        df = load_csv_as_dataframe(csv_data, "test.csv")
        assert len(df) == 2
        assert list(df.columns) == ["name", "age", "city"]
        assert df.iloc[0]["name"] == "Alice"

    def test_csv_with_headers_and_spaces(self):
        csv_data = b"name, age, city\nAlice, 30, NYC\n"
        df = load_csv_as_dataframe(csv_data, "test.csv")
        assert len(df) == 1

    def test_empty_csv_raises(self):
        with pytest.raises(ValueError, match="empty|no data"):
            load_csv_as_dataframe(b"", "empty.csv")

    def test_csv_single_column(self):
        csv_data = b"values\n10\n20\n30\n"
        df = load_csv_as_dataframe(csv_data, "single.csv")
        assert len(df) == 3
        assert len(df.columns) == 1


# --- load_excel_as_dataframe ---

class TestLoadExcel:
    def _make_xlsx_bytes(self, df):
        buf = io.BytesIO()
        df.to_excel(buf, index=False, engine="openpyxl")
        return buf.getvalue()

    def test_basic_excel(self):
        src = pd.DataFrame({"product": ["A", "B"], "price": [10, 20]})
        raw = self._make_xlsx_bytes(src)
        df = load_excel_as_dataframe(raw, "test.xlsx")
        assert len(df) == 2
        assert list(df.columns) == ["product", "price"]

    def test_excel_preserves_types(self):
        src = pd.DataFrame({"x": [1, 2, 3], "y": [1.5, 2.5, 3.5]})
        raw = self._make_xlsx_bytes(src)
        df = load_excel_as_dataframe(raw, "types.xlsx")
        assert df["x"].dtype in ("int64", "float64")

    def test_excel_empty_raises(self):
        src = pd.DataFrame()
        raw = self._make_xlsx_bytes(src)
        with pytest.raises(ValueError):
            load_excel_as_dataframe(raw, "empty.xlsx")


# --- run_spreadsheet_query (mocked LLM) ---

class TestSpreadsheetAgent:
    @patch("app.services.spreadsheet_agent.create_pandas_dataframe_agent")
    def test_returns_answer_and_code(self, mock_create_agent):
        df = pd.DataFrame({"sales": [100, 200, 300]})
        mock_agent = MagicMock()
        mock_agent.invoke.return_value = {
            "output": "Total sales is 600",
            "intermediate_steps": [
                (MagicMock(tool_input="df['sales'].sum()"), "600")
            ],
        }
        mock_create_agent.return_value = mock_agent

        result = run_spreadsheet_query(df, "What is total sales?")
        assert result["answer"] == "Total sales is 600"
        assert "sum()" in result["code"]

    @patch("app.services.spreadsheet_agent.create_pandas_dataframe_agent")
    def test_empty_question_raises(self, mock_create_agent):
        df = pd.DataFrame({"a": [1]})
        with pytest.raises(ValueError, match="empty"):
            run_spreadsheet_query(df, "   ")

    @patch("app.services.spreadsheet_agent.create_pandas_dataframe_agent")
    def test_no_intermediate_steps(self, mock_create_agent):
        df = pd.DataFrame({"x": [1, 2]})
        mock_agent = MagicMock()
        mock_agent.invoke.return_value = {
            "output": "Result is 2",
            "intermediate_steps": [],
        }
        mock_create_agent.return_value = mock_agent

        result = run_spreadsheet_query(df, "max of x?")
        assert result["answer"] == "Result is 2"
        assert result["code"] is None or result["code"] == ""


# --- API Endpoint Tests ---

class TestSpreadsheetAPI:
    """Tests for the spreadsheet API router using FastAPI TestClient."""

    @pytest.fixture(autouse=True)
    def setup_client(self):
        from unittest.mock import AsyncMock
        from fastapi.testclient import TestClient
        from app.main import app
        from app.services.auth import get_current_user
        from app.models import User

        fake_user = MagicMock(spec=User)
        fake_user.id = "00000000-0000-0000-0000-000000000001"
        fake_user.email = "testuser@amzur.com"

        async def mock_get_current_user():
            return fake_user

        app.dependency_overrides[get_current_user] = mock_get_current_user
        self.client = TestClient(app)
        # Clear sessions between tests
        from app.api.spreadsheet import _df_sessions
        _df_sessions.clear()
        yield
        app.dependency_overrides.clear()

    def _auth_cookie(self):
        pass  # unused, auth is mocked via dependency_overrides

    def test_upload_csv(self):
        csv_bytes = b"name,score\nAlice,90\nBob,85\n"
        resp = self.client.post(
            "/api/spreadsheet/upload",
            files={"file": ("data.csv", csv_bytes, "text/csv")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["rows"] == 2
        assert data["columns"] == 2
        assert "name" in data["column_names"]
        assert len(data["preview"]) == 2
        assert data["source"]  # session_id

    def test_upload_xlsx(self):
        df = pd.DataFrame({"item": ["X", "Y"], "qty": [10, 20]})
        buf = io.BytesIO()
        df.to_excel(buf, index=False, engine="openpyxl")
        xlsx_bytes = buf.getvalue()

        resp = self.client.post(
            "/api/spreadsheet/upload",
            files={"file": ("data.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["rows"] == 2
        assert "item" in data["column_names"]

    def test_upload_unsupported_type(self):
        resp = self.client.post(
            "/api/spreadsheet/upload",
            files={"file": ("data.json", b'{"a":1}', "application/json")},
        )
        assert resp.status_code == 415

    def test_upload_empty_file(self):
        resp = self.client.post(
            "/api/spreadsheet/upload",
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert resp.status_code == 400

    def test_upload_requires_auth(self):
        from fastapi.testclient import TestClient
        from app.main import app
        # Use a fresh client without dependency overrides
        app.dependency_overrides.clear()
        unauth_client = TestClient(app)
        resp = unauth_client.post(
            "/api/spreadsheet/upload",
            files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")},
        )
        assert resp.status_code == 401

    @patch("app.api.spreadsheet.run_spreadsheet_query")
    def test_query_endpoint(self, mock_query):
        mock_query.return_value = {"answer": "42", "code": "df.sum()"}

        # First upload a CSV to get a session_id
        csv_bytes = b"val\n10\n20\n12\n"
        upload_resp = self.client.post(
            "/api/spreadsheet/upload",
            files={"file": ("d.csv", csv_bytes, "text/csv")},
        )
        session_id = upload_resp.json()["source"]

        resp = self.client.post(
            "/api/spreadsheet/query",
            json={"question": "sum?", "session_id": session_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["answer"] == "42"
        assert data["code"] == "df.sum()"

    def test_query_invalid_session(self):
        resp = self.client.post(
            "/api/spreadsheet/query",
            json={"question": "sum?", "session_id": "nonexistent"},
        )
        assert resp.status_code == 404

    def test_query_empty_question(self):
        csv_bytes = b"val\n1\n"
        upload_resp = self.client.post(
            "/api/spreadsheet/upload",
            files={"file": ("d.csv", csv_bytes, "text/csv")},
        )
        session_id = upload_resp.json()["source"]

        resp = self.client.post(
            "/api/spreadsheet/query",
            json={"question": "   ", "session_id": session_id},
        )
        assert resp.status_code == 400

    def test_query_requires_auth(self):
        from fastapi.testclient import TestClient
        from app.main import app
        app.dependency_overrides.clear()
        unauth_client = TestClient(app)
        resp = unauth_client.post(
            "/api/spreadsheet/query",
            json={"question": "test", "session_id": "abc"},
        )
        assert resp.status_code == 401

    @patch("app.api.spreadsheet.load_sheet_as_dataframe")
    def test_load_google_sheet(self, mock_load):
        mock_load.return_value = pd.DataFrame({"col": [1, 2, 3]})

        resp = self.client.post(
            "/api/spreadsheet/load-sheet",
            json={"url": "https://docs.google.com/spreadsheets/d/abc123/edit"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["rows"] == 3
        assert "col" in data["column_names"]

    def test_load_sheet_requires_auth(self):
        from fastapi.testclient import TestClient
        from app.main import app
        app.dependency_overrides.clear()
        unauth_client = TestClient(app)
        resp = unauth_client.post(
            "/api/spreadsheet/load-sheet",
            json={"url": "https://docs.google.com/spreadsheets/d/abc123/edit"},
        )
        assert resp.status_code == 401

    @patch("app.api.spreadsheet.load_sheet_as_dataframe")
    def test_load_sheet_permission_error(self, mock_load):
        mock_load.side_effect = PermissionError("No access")

        resp = self.client.post(
            "/api/spreadsheet/load-sheet",
            json={"url": "https://docs.google.com/spreadsheets/d/abc123/edit"},
        )
        assert resp.status_code == 403

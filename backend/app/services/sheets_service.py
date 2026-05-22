"""Google Sheets and CSV/Excel loading service."""

import io
import json
import logging
import re
from typing import Optional

import pandas as pd

from app.config import settings

logger = logging.getLogger(__name__)

# Regex to extract spreadsheet ID from Google Sheets URLs
_SHEET_ID_PATTERN = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")

# Scopes required for read-only access to Google Sheets
_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]


def _load_service_account_dict() -> dict:
    """Load and parse the Google service account credentials.

    Supports two approaches:
    1. GOOGLE_SERVICE_ACCOUNT_JSON — inline JSON string in .env
    2. GOOGLE_SERVICE_ACCOUNT_JSON_FILE — path to a .json key file
    """
    # Approach 1: File path takes precedence if both are set
    file_path = settings.GOOGLE_SERVICE_ACCOUNT_JSON_FILE
    if file_path:
        import pathlib
        p = pathlib.Path(file_path)
        if not p.exists():
            raise ValueError(
                f"GOOGLE_SERVICE_ACCOUNT_JSON_FILE path does not exist: {file_path}"
            )
        try:
            raw = p.read_text(encoding="utf-8")
            creds = json.loads(raw)
            logger.info("Loaded service account credentials from file: %s", file_path)
            _validate_service_account_dict(creds)
            return creds
        except json.JSONDecodeError as e:
            raise ValueError(
                f"Service account key file is not valid JSON: {e}"
            ) from e

    # Approach 2: Inline JSON string
    raw = settings.GOOGLE_SERVICE_ACCOUNT_JSON
    if not raw:
        raise ValueError(
            "Google Sheets credentials not configured. Set either "
            "GOOGLE_SERVICE_ACCOUNT_JSON (inline JSON) or "
            "GOOGLE_SERVICE_ACCOUNT_JSON_FILE (path to .json key file) in .env."
        )

    # Strip whitespace and surrounding quotes that some .env parsers leave
    raw = raw.strip()
    if (raw.startswith("'") and raw.endswith("'")) or \
       (raw.startswith('"') and raw.endswith('"')):
        raw = raw[1:-1]

    # Truncate for safe error logging (never log full key)
    preview = raw[:50] + "..." + raw[-50:] if len(raw) > 110 else raw[:50]

    try:
        creds = json.loads(raw)
    except json.JSONDecodeError as e:
        logger.error(
            "Failed to parse GOOGLE_SERVICE_ACCOUNT_JSON: %s  "
            "(starts with: %s)",
            e, preview,
        )
        raise ValueError(
            f"Invalid GOOGLE_SERVICE_ACCOUNT_JSON: {e}. "
            "Ensure the .env value is a single-line JSON string with no trailing data. "
            "Alternatively, set GOOGLE_SERVICE_ACCOUNT_JSON_FILE to the path of your "
            ".json key file."
        ) from e

    _validate_service_account_dict(creds)
    logger.info("Parsed inline service account credentials for: %s", creds.get("client_email", "unknown"))
    return creds


def _validate_service_account_dict(creds: dict) -> None:
    """Validate that the parsed credentials contain required fields."""
    required = ["type", "project_id", "private_key", "client_email", "token_uri"]
    missing = [f for f in required if f not in creds]
    if missing:
        raise ValueError(
            f"Service account JSON is missing required fields: {', '.join(missing)}. "
            "Ensure you are using a complete Google service account key file."
        )
    if creds.get("type") != "service_account":
        raise ValueError(
            f"Expected type='service_account', got type='{creds.get('type')}'. "
            "Use a service account key, not an OAuth client credential."
        )


def _get_gspread_client():
    """Create a gspread client from the service account credentials."""
    import gspread

    creds_dict = _load_service_account_dict()

    try:
        client = gspread.service_account_from_dict(creds_dict, scopes=_SCOPES)
    except Exception as e:
        logger.error("gspread authentication failed: %s", e)
        raise ValueError(
            f"Google Sheets authentication failed. Check service account credentials: {e}"
        ) from e

    logger.debug("gspread client authenticated: %s", creds_dict.get("client_email"))
    return client


def extract_spreadsheet_id(url: str) -> str:
    """Extract the spreadsheet ID from a Google Sheets URL or bare ID."""
    match = _SHEET_ID_PATTERN.search(url)
    if match:
        return match.group(1)
    # Accept bare IDs (alphanumeric, hyphens, underscores, length >= 10)
    stripped = url.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]{10,}", stripped):
        return stripped
    raise ValueError(
        "Could not extract spreadsheet ID. Expected a Google Sheets URL or bare ID."
    )


def load_sheet_as_dataframe(
    url: str,
    worksheet_index: int = 0,
) -> pd.DataFrame:
    """Load a Google Sheet into a Pandas DataFrame.

    Args:
        url: Full Google Sheets URL.
        worksheet_index: Which worksheet tab to load (0-based).

    Returns:
        DataFrame with the sheet data.

    Raises:
        ValueError: Invalid URL, missing credentials, or empty sheet.
        PermissionError: Sheet not shared with service account.
        RuntimeError: Network or API errors.
    """
    spreadsheet_id = extract_spreadsheet_id(url)
    logger.info("Loading Google Sheet: id=%s, worksheet=%d", spreadsheet_id, worksheet_index)

    import gspread

    try:
        gc = _get_gspread_client()
        logger.debug("gspread client authenticated successfully")
    except ValueError:
        raise  # credential errors already have good messages

    try:
        spreadsheet = gc.open_by_key(spreadsheet_id)
        logger.debug("Opened spreadsheet: %s", spreadsheet.title)
    except gspread.exceptions.SpreadsheetNotFound as e:
        logger.warning("Spreadsheet not found: %s", spreadsheet_id)
        raise ValueError(
            "Spreadsheet not found. Check the URL and ensure the sheet is shared with: "
            f"{_get_service_account_email()}"
        ) from e
    except gspread.exceptions.APIError as e:
        status = getattr(e, "response", None)
        status_code = status.status_code if status else None
        logger.error("Google Sheets API error (status=%s): %s", status_code, e)
        if status_code == 403:
            raise PermissionError(
                "Cannot access this sheet. Share it with the service account email: "
                f"{_get_service_account_email()}"
            ) from e
        if status_code == 404:
            raise ValueError(
                "Spreadsheet not found. Check the URL and ensure the sheet is shared with: "
                f"{_get_service_account_email()}"
            ) from e
        raise RuntimeError(f"Google Sheets API error: {e}") from e
    except Exception as e:
        logger.error("Unexpected error opening spreadsheet %s: %s (%s)", spreadsheet_id, e, type(e).__name__)
        raise RuntimeError(f"Failed to connect to Google Sheets: {type(e).__name__}: {e}") from e

    try:
        worksheet = spreadsheet.get_worksheet(worksheet_index)
        if worksheet is None:
            raise ValueError(f"Worksheet index {worksheet_index} does not exist.")
        logger.debug("Accessed worksheet index %d: %s", worksheet_index, worksheet.title)
    except gspread.exceptions.APIError as e:
        logger.error("Error accessing worksheet %d: %s", worksheet_index, e)
        raise RuntimeError(f"Error accessing worksheet: {e}") from e

    try:
        records = worksheet.get_all_records()
    except Exception as e:
        logger.warning("get_all_records failed, falling back to get_all_values: %s", e)
        records = None

    if not records:
        try:
            values = worksheet.get_all_values()
        except Exception as e:
            logger.error("Failed to fetch sheet data: %s", e)
            raise RuntimeError(f"Failed to fetch data from sheet: {e}") from e
        if len(values) <= 1:
            raise ValueError("The sheet is empty or contains only headers.")
        df = pd.DataFrame(values[1:], columns=values[0])
    else:
        df = pd.DataFrame(records)

    if df.empty:
        raise ValueError("No data found in the sheet.")

    logger.info("Loaded Google Sheet %s: %d rows, %d columns", spreadsheet_id, len(df), len(df.columns))
    return df


def load_csv_as_dataframe(file_bytes: bytes, file_name: str) -> pd.DataFrame:
    """Parse CSV bytes into a Pandas DataFrame."""
    try:
        df = pd.read_csv(io.BytesIO(file_bytes))
    except Exception as e:
        raise ValueError(f"Failed to parse CSV file '{file_name}': {e}") from e

    if df.empty:
        raise ValueError(f"CSV file '{file_name}' is empty.")

    logger.info("Loaded CSV %s: %d rows, %d columns", file_name, len(df), len(df.columns))
    return df


def load_excel_as_dataframe(
    file_bytes: bytes,
    file_name: str,
    sheet_name: Optional[str | int] = 0,
) -> pd.DataFrame:
    """Parse Excel (.xlsx) bytes into a Pandas DataFrame."""
    try:
        df = pd.read_excel(io.BytesIO(file_bytes), sheet_name=sheet_name, engine="openpyxl")
    except Exception as e:
        raise ValueError(f"Failed to parse Excel file '{file_name}': {e}") from e

    if df.empty:
        raise ValueError(f"Excel file '{file_name}' is empty.")

    logger.info("Loaded Excel %s: %d rows, %d columns", file_name, len(df), len(df.columns))
    return df


def _get_service_account_email() -> str:
    """Extract service account email from credentials."""
    try:
        creds = _load_service_account_dict()
        return creds.get("client_email", "<unknown>")
    except Exception:
        # Fallback for error messages when creds can't be loaded
        raw = settings.GOOGLE_SERVICE_ACCOUNT_JSON
        if not raw:
            return "<not configured>"
        try:
            return json.loads(raw.strip()).get("client_email", "<unknown>")
        except Exception:
            return "<check credentials>"

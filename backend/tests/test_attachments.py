"""Tests for attachment service: validation, classification, text extraction."""

import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.attachments import (
    ALL_ALLOWED_MIMES,
    ALLOWED_MIME_TYPES,
    EXT_TO_TYPE,
    _sanitize_filename,
    classify_attachment,
    extract_text_from_bytes,
    validate_upload,
)


class TestSanitizeFilename:
    def test_normal_filename(self):
        assert _sanitize_filename("report.pdf") == "report.pdf"

    def test_unsafe_characters_replaced(self):
        result = _sanitize_filename("my file (1).pdf")
        assert " " not in result
        assert "(" not in result
        assert result.endswith(".pdf")

    def test_empty_string(self):
        assert _sanitize_filename("") == "attachment"

    def test_long_name_truncated(self):
        long_name = "a" * 300 + ".txt"
        result = _sanitize_filename(long_name)
        assert len(result) <= 200


class TestClassifyAttachment:
    def test_image_by_mime(self):
        assert classify_attachment("image/png", "photo.png") == "image"

    def test_video_by_mime(self):
        assert classify_attachment("video/mp4", "clip.mp4") == "video"

    def test_csv_by_mime(self):
        assert classify_attachment("text/csv", "data.csv") == "table"

    def test_code_by_mime(self):
        assert classify_attachment("text/x-python", "script.py") == "code"

    def test_fallback_to_extension(self):
        assert classify_attachment("application/octet-stream", "main.py") == "code"

    def test_xlsx_by_extension(self):
        assert classify_attachment("application/octet-stream", "data.xlsx") == "table"

    def test_unknown_defaults_to_code(self):
        assert classify_attachment("application/octet-stream", "unknown.xyz") == "code"


class TestValidateUpload:
    def test_valid_image(self):
        file = MagicMock()
        file.content_type = "image/png"
        file.filename = "photo.png"
        # Should not raise
        validate_upload(file, 1024)

    def test_too_large_raises(self):
        file = MagicMock()
        file.content_type = "image/png"
        file.filename = "photo.png"
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            validate_upload(file, 100 * 1024 * 1024)  # 100MB
        assert exc_info.value.status_code == 413

    def test_unsupported_type_raises(self):
        file = MagicMock()
        file.content_type = "application/x-executable"
        file.filename = "program.exe"
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            validate_upload(file, 1024)
        assert exc_info.value.status_code == 415

    def test_allowed_by_extension_even_if_mime_unknown(self):
        file = MagicMock()
        file.content_type = "application/octet-stream"
        file.filename = "script.py"
        # Should not raise — .py is in EXT_TO_TYPE
        validate_upload(file, 1024)


class TestExtractText:
    def test_text_file_extraction(self):
        data = b"print('hello')"
        result = extract_text_from_bytes(data, "text/x-python", "code")
        assert result == "print('hello')"

    def test_csv_extraction(self):
        data = b"name,age\nAlice,30\nBob,25"
        result = extract_text_from_bytes(data, "text/csv", "table")
        assert "Alice" in result

    def test_image_returns_none(self):
        data = b"\x89PNG"
        result = extract_text_from_bytes(data, "image/png", "image")
        assert result is None

    def test_empty_data_returns_empty(self):
        result = extract_text_from_bytes(b"", "text/plain", "code")
        assert result == ""


class TestAllowedMimeTypes:
    def test_images_present(self):
        assert "image/png" in ALL_ALLOWED_MIMES
        assert "image/jpeg" in ALL_ALLOWED_MIMES

    def test_videos_present(self):
        assert "video/mp4" in ALL_ALLOWED_MIMES

    def test_csv_present(self):
        assert "text/csv" in ALL_ALLOWED_MIMES

    def test_code_types_present(self):
        assert "text/x-python" in ALL_ALLOWED_MIMES
        assert "application/json" in ALL_ALLOWED_MIMES

    def test_pdf_present(self):
        assert "application/pdf" in ALL_ALLOWED_MIMES


class TestExtToType:
    def test_python(self):
        assert EXT_TO_TYPE[".py"] == "code"

    def test_csv(self):
        assert EXT_TO_TYPE[".csv"] == "table"

    def test_png(self):
        assert EXT_TO_TYPE[".png"] == "image"

    def test_mp4(self):
        assert EXT_TO_TYPE[".mp4"] == "video"

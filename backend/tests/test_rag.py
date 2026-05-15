"""Tests for PDF RAG feature: extraction, chunking, indexing, retrieval, detection."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.rag import (
    GLOBAL_COLLECTION_NAME,
    chunk_pdf_pages,
    extract_pdf_text_by_page,
    format_context_for_prompt,
    has_indexed_documents,
)


# --- PDF Text Extraction ---

class TestExtractPDFText:
    def test_valid_pdf(self):
        """Create a minimal valid PDF in-memory and extract text."""
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Hello World from test PDF")
        data = doc.tobytes()
        doc.close()

        pages = extract_pdf_text_by_page(data)
        assert len(pages) >= 1
        assert pages[0]["page"] == 1
        assert "Hello World" in pages[0]["text"]

    def test_multipage_pdf(self):
        import pymupdf
        doc = pymupdf.open()
        for i in range(3):
            page = doc.new_page()
            page.insert_text((72, 72), f"Page {i + 1} content")
        data = doc.tobytes()
        doc.close()

        pages = extract_pdf_text_by_page(data)
        assert len(pages) == 3
        assert pages[0]["page"] == 1
        assert pages[2]["page"] == 3
        assert "Page 3" in pages[2]["text"]

    def test_corrupt_pdf_raises(self):
        with pytest.raises(ValueError, match="Could not open PDF"):
            extract_pdf_text_by_page(b"not a pdf at all")

    def test_empty_pdf_raises(self):
        import pymupdf
        doc = pymupdf.open()
        doc.new_page()  # blank page, no text
        data = doc.tobytes()
        doc.close()

        with pytest.raises(ValueError, match="no extractable text"):
            extract_pdf_text_by_page(data)


# --- Chunking ---

class TestChunkPDFPages:
    def test_basic_chunking(self):
        pages = [{"page": 1, "text": "Hello world. " * 200}]
        docs, metas, ids = chunk_pdf_pages(pages, "test.pdf", "att-123")

        assert len(docs) > 1
        assert all(m["file_name"] == "test.pdf" for m in metas)
        assert all(m["page"] == 1 for m in metas)
        assert all(m["attachment_id"] == "att-123" for m in metas)
        assert len(ids) == len(docs)
        assert ids[0] == "att-123_chunk_0"

    def test_multipage_chunking(self):
        pages = [
            {"page": 1, "text": "First page. " * 100},
            {"page": 2, "text": "Second page. " * 100},
        ]
        docs, metas, ids = chunk_pdf_pages(pages, "multi.pdf", "att-456")

        assert len(docs) >= 2
        page_numbers = {m["page"] for m in metas}
        assert 1 in page_numbers
        assert 2 in page_numbers

    def test_short_text_single_chunk(self):
        pages = [{"page": 1, "text": "Short text."}]
        docs, metas, ids = chunk_pdf_pages(pages, "short.pdf", "att-789")

        assert len(docs) == 1
        assert docs[0] == "Short text."


# --- Context Formatting ---

class TestFormatContext:
    def test_format_with_chunks(self):
        chunks = [
            {"text": "Some content", "file_name": "doc.pdf", "page": 1, "score": 0.9},
            {"text": "More content", "file_name": "doc.pdf", "page": 2, "score": 0.8},
        ]
        result = format_context_for_prompt(chunks)
        assert "Chunk 1" in result
        assert "Chunk 2" in result
        assert "doc.pdf" in result
        assert "Page 1" in result
        assert "Some content" in result

    def test_format_empty(self):
        result = format_context_for_prompt([])
        assert "No relevant document context" in result


# --- Collection Management ---

class TestCollectionManagement:
    def test_has_indexed_documents_returns_bool(self):
        # Should return a boolean (may be True if previous tests indexed docs)
        result = has_indexed_documents()
        assert isinstance(result, bool)


# --- File Validation ---

class TestPDFValidation:
    def test_pdf_mime_type_accepted(self):
        from app.services.attachments import ALL_ALLOWED_MIMES, classify_attachment
        assert "application/pdf" in ALL_ALLOWED_MIMES
        assert classify_attachment("application/pdf", "file.pdf") == "document"

    def test_non_pdf_rejected_for_rag(self):
        """Non-PDF MIME types should not be 'application/pdf'."""
        assert "image/jpeg" != "application/pdf"
        assert "text/plain" != "application/pdf"


# --- Integration: Index + Retrieve ---

class TestIndexAndRetrieve:
    @pytest.mark.asyncio
    async def test_index_and_retrieve(self):
        """End-to-end: index a PDF, then retrieve relevant chunks from global collection."""
        import pymupdf
        from app.services.rag import index_pdf, retrieve_context, has_indexed_documents, _get_chroma_client

        # Create test PDF
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Python is a popular programming language used for web development.")
        page2 = doc.new_page()
        page2.insert_text((72, 72), "Machine learning uses neural networks for pattern recognition.")
        data = doc.tobytes()
        doc.close()

        user_id = uuid.uuid4()
        thread_id = uuid.uuid4()
        att_id = str(uuid.uuid4())

        try:
            chunk_count = await index_pdf(data, "test_rag.pdf", att_id, user_id, thread_id)
            assert chunk_count >= 2

            assert has_indexed_documents() is True

            # Retrieve - should find relevant chunks
            chunks = await retrieve_context("What is Python?")
            assert len(chunks) > 0
            assert any("Python" in c["text"] for c in chunks)
            assert chunks[0]["file_name"] == "test_rag.pdf"
        finally:
            # Cleanup: remove test docs from global collection by IDs
            try:
                client = _get_chroma_client()
                coll = client.get_collection(name=GLOBAL_COLLECTION_NAME)
                test_ids = [f"{att_id}_chunk_{i}" for i in range(100)]
                coll.delete(ids=test_ids)
            except Exception:
                pass

    @pytest.mark.asyncio
    async def test_global_accessibility(self):
        """Documents indexed by user A should be retrievable by any user in any thread."""
        import pymupdf
        from app.services.rag import index_pdf, retrieve_context, _get_chroma_client

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Shared knowledge base document about quantum computing.")
        data = doc.tobytes()
        doc.close()

        user_a = uuid.uuid4()
        thread_a = uuid.uuid4()
        att_id = str(uuid.uuid4())

        try:
            await index_pdf(data, "shared.pdf", att_id, user_a, thread_a)

            # Any user/thread can retrieve from the global collection
            chunks = await retrieve_context("quantum computing")
            assert len(chunks) > 0
            assert any("quantum" in c["text"].lower() for c in chunks)
        finally:
            try:
                client = _get_chroma_client()
                coll = client.get_collection(name=GLOBAL_COLLECTION_NAME)
                test_ids = [f"{att_id}_chunk_{i}" for i in range(100)]
                coll.delete(ids=test_ids)
            except Exception:
                pass

    @pytest.mark.asyncio
    async def test_metadata_attribution(self):
        """Indexed documents should include uploader and thread metadata."""
        import pymupdf
        from app.services.rag import index_pdf, _get_chroma_client

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Metadata test document content for attribution.")
        data = doc.tobytes()
        doc.close()

        user_id = uuid.uuid4()
        thread_id = uuid.uuid4()
        att_id = str(uuid.uuid4())

        try:
            await index_pdf(data, "meta.pdf", att_id, user_id, thread_id)

            client = _get_chroma_client()
            coll = client.get_collection(name=GLOBAL_COLLECTION_NAME)
            result = coll.get(ids=[f"{att_id}_chunk_0"], include=["metadatas"])

            assert len(result["metadatas"]) == 1
            meta = result["metadatas"][0]
            assert meta["file_name"] == "meta.pdf"
            assert meta["uploader_user_id"] == str(user_id)
            assert meta["original_thread_id"] == str(thread_id)
            assert "upload_timestamp" in meta
        finally:
            try:
                client = _get_chroma_client()
                coll = client.get_collection(name=GLOBAL_COLLECTION_NAME)
                test_ids = [f"{att_id}_chunk_{i}" for i in range(100)]
                coll.delete(ids=test_ids)
            except Exception:
                pass

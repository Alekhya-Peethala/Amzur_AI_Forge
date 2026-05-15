"""RAG service: PDF ingestion, ChromaDB indexing, and retrieval."""

import uuid
from datetime import datetime, timezone

import chromadb
import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.ai.llm import embeddings
from app.config import settings

# Single shared collection for all users and threads
GLOBAL_COLLECTION_NAME = "rag_global_kb"

# Persistent ChromaDB client (singleton)
_chroma_client: chromadb.ClientAPI | None = None


def _get_chroma_client() -> chromadb.ClientAPI:
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)
    return _chroma_client


def extract_pdf_text_by_page(data: bytes) -> list[dict]:
    """Extract text from PDF bytes, returning a list of {page, text} dicts.

    Raises ValueError for corrupt/encrypted PDFs.
    """
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Could not open PDF: {exc}") from exc

    if doc.is_encrypted:
        doc.close()
        raise ValueError("Encrypted PDFs are not supported. Please provide an unencrypted file.")

    pages = []
    for i, page in enumerate(doc):
        text = page.get_text().strip()
        if text:
            pages.append({"page": i + 1, "text": text})
    doc.close()

    if not pages:
        raise ValueError("PDF contains no extractable text (may be image-only).")

    return pages


def chunk_pdf_pages(
    pages: list[dict],
    file_name: str,
    attachment_id: str,
    user_id: uuid.UUID | None = None,
    thread_id: uuid.UUID | None = None,
) -> tuple[list[str], list[dict], list[str]]:
    """Split PDF page text into chunks with metadata.

    Returns (documents, metadatas, ids) ready for ChromaDB upsert.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.RAG_CHUNK_SIZE,
        chunk_overlap=settings.RAG_CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    documents: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []
    chunk_idx = 0
    upload_ts = datetime.now(timezone.utc).isoformat()

    for page_info in pages:
        chunks = splitter.split_text(page_info["text"])
        for chunk in chunks:
            documents.append(chunk)
            meta = {
                "file_name": file_name,
                "page": page_info["page"],
                "attachment_id": attachment_id,
                "chunk_index": chunk_idx,
                "upload_timestamp": upload_ts,
            }
            if user_id is not None:
                meta["uploader_user_id"] = str(user_id)
            if thread_id is not None:
                meta["original_thread_id"] = str(thread_id)
            metadatas.append(meta)
            ids.append(f"{attachment_id}_chunk_{chunk_idx}")
            chunk_idx += 1

    return documents, metadatas, ids


async def index_pdf(
    data: bytes,
    file_name: str,
    attachment_id: str,
    user_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> int:
    """Extract, chunk, embed, and index a PDF into the global ChromaDB collection.

    Returns the number of chunks indexed.
    Raises ValueError for corrupt/empty PDFs.
    """
    pages = extract_pdf_text_by_page(data)
    documents, metadatas, ids = chunk_pdf_pages(
        pages, file_name, attachment_id,
        user_id=user_id, thread_id=thread_id,
    )

    if not documents:
        raise ValueError("No text chunks could be extracted from the PDF.")

    # Generate embeddings via LiteLLM proxy
    vectors = await embeddings.aembed_documents(documents)

    # Upsert into the shared global ChromaDB collection
    client = _get_chroma_client()
    collection = client.get_or_create_collection(
        name=GLOBAL_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=vectors,
        metadatas=metadatas,
    )

    return len(documents)


async def retrieve_context(
    query: str,
    top_k: int | None = None,
) -> list[dict]:
    """Retrieve relevant chunks from the global ChromaDB collection.

    Returns list of {text, file_name, page, score} dicts, sorted by relevance.
    Returns empty list if no collection or no results.
    """
    k = top_k or settings.RAG_TOP_K
    client = _get_chroma_client()

    try:
        collection = client.get_collection(name=GLOBAL_COLLECTION_NAME)
    except Exception:
        return []

    if collection.count() == 0:
        return []

    # Embed the query via LiteLLM proxy
    query_vector = await embeddings.aembed_query(query)

    results = collection.query(
        query_embeddings=[query_vector],
        n_results=min(k, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    chunks = []
    if results and results["documents"] and results["documents"][0]:
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            chunks.append({
                "text": doc,
                "file_name": meta.get("file_name", "unknown"),
                "page": meta.get("page", 0),
                "score": 1 - dist,  # cosine distance to similarity
            })

    return chunks


def format_context_for_prompt(chunks: list[dict]) -> str:
    """Format retrieved chunks into a text block for the RAG prompt."""
    if not chunks:
        return "No relevant document context found."

    parts = []
    for i, chunk in enumerate(chunks, 1):
        source = f"[Source: {chunk['file_name']}, Page {chunk['page']}]"
        parts.append(f"--- Chunk {i} {source} ---\n{chunk['text']}")

    return "\n\n".join(parts)


def has_indexed_documents() -> bool:
    """Check if the global ChromaDB collection has any indexed documents."""
    client = _get_chroma_client()
    try:
        collection = client.get_collection(name=GLOBAL_COLLECTION_NAME)
        return collection.count() > 0
    except Exception:
        return False

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import chromadb
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import BaseModel, Field, ValidationError
from pypdf import PdfReader
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
DATA_DIR = Path(os.getenv("DOCAGENT_DATA_DIR", ROOT / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
WEB_DIR = ROOT / "web"
DB_PATH = DATA_DIR / "docagent.sqlite3"
CHROMA_DIR = DATA_DIR / "chroma"
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "30")) * 1024 * 1024
COLLECTION_NAME = "docagent_pages"


class ExtractedFields(BaseModel):
    doc_type: Literal["invoice", "resume", "contract", "other"]
    fields: dict[str, Any] = Field(default_factory=dict)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    document_ids: list[str] | None = None


def connect_db() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_storage() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect_db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                page_count INTEGER NOT NULL,
                text_content TEXT NOT NULL,
                storage_key TEXT,
                storage_backend TEXT NOT NULL DEFAULT 'local',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS extractions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                doc_type TEXT NOT NULL,
                fields_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def get_collection() -> Any:
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def s3_client() -> Any | None:
    if not os.getenv("AWS_S3_BUCKET"):
        return None
    try:
        import boto3

        return boto3.client("s3", region_name=os.getenv("AWS_REGION") or None)
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="S3 is configured but boto3 is not installed") from exc


def stored_document(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "filename": row["filename"],
        "page_count": row["page_count"],
        "storage_backend": row["storage_backend"],
        "created_at": row["created_at"],
        "has_extraction": row["has_extraction"],
    }


def index_pages(document_id: str, filename: str, pages: list[tuple[int, str]]) -> int:
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=160)
    chunk_texts: list[str] = []
    metadatas: list[dict[str, Any]] = []
    ids: list[str] = []
    for page_number, page_text in pages:
        if not page_text.strip():
            continue
        for chunk_number, chunk in enumerate(splitter.split_text(page_text)):
            chunk_texts.append(chunk)
            metadatas.append({"document_id": document_id, "filename": filename, "page": page_number})
            ids.append(f"{document_id}:{page_number}:{chunk_number}")
    if chunk_texts:
        get_collection().add(ids=ids, documents=chunk_texts, metadatas=metadatas)
    return len(chunk_texts)


def detect_doc_type(text: str) -> Literal["invoice", "resume", "contract", "other"]:
    lowered = text.lower()
    if any(token in lowered for token in ("invoice number", "invoice no", "bill to", "amount due")):
        return "invoice"
    if any(token in lowered for token in ("employment agreement", "hereby agree", "effective date", "this agreement")):
        return "contract"
    if any(token in lowered for token in ("curriculum vitae", "professional experience", "work experience", "education")):
        return "resume"
    return "other"


def fallback_extract(text: str) -> ExtractedFields:
    doc_type = detect_doc_type(text)
    fields: dict[str, Any] = {}
    email = re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, re.IGNORECASE)
    phone = re.search(r"(?:\+?\d[\d ().-]{7,}\d)", text)
    if email:
        fields["email"] = email.group(0)
    if phone:
        fields["phone"] = phone.group(0).strip()

    if doc_type == "invoice":
        patterns = {
            "invoice_number": r"(?:invoice\s*(?:number|no\.?|#))\s*[:#-]?\s*([A-Z0-9-]+)",
            "invoice_date": r"(?:invoice\s*date|date)\s*[:#-]?\s*([A-Z0-9, /.-]+)",
            "due_date": r"(?:due\s*date|payment\s*due)\s*[:#-]?\s*([A-Z0-9, /.-]+)",
            "total": r"(?:total\s*due|amount\s*due|grand\s*total|total)\s*[: ]*\s*([\$€£]?\s?[\d,]+\.\d{2})",
        }
        for name, pattern in patterns.items():
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                fields[name] = match.group(1).strip()
    elif doc_type == "resume":
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if first_line and len(first_line) < 80:
            fields["name"] = first_line
        skills = re.search(r"(?:skills|technologies)\s*[:\n]\s*([^\n]+(?:\n[^\n]+){0,3})", text, re.IGNORECASE)
        if skills:
            fields["skills"] = [item.strip(" ,;•-") for item in re.split(r"[,;\n]", skills.group(1)) if item.strip(" ,;•-")]
    elif doc_type == "contract":
        date_match = re.search(r"(?:effective date|dated)\s*[:on-]?\s*([A-Z0-9, /.-]+)", text, re.IGNORECASE)
        if date_match:
            fields["effective_date"] = date_match.group(1).strip()

    return ExtractedFields(doc_type=doc_type, fields=fields)


def extract_with_llm(text: str) -> tuple[ExtractedFields, str]:
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        return fallback_extract(text), "fallback"

    from langchain_google_genai import ChatGoogleGenerativeAI

    model = ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        google_api_key=api_key,
        temperature=0,
    )
    prompt = f"""Extract key fields from this document. Return only a JSON object with exactly these top-level keys:
{{"doc_type":"invoice|resume|contract|other","fields":{{}}}}
Use concise snake_case field names. Use null when a requested value is not present; do not infer missing facts.

DOCUMENT TEXT:
{text[:45000]}"""
    response = model.invoke(prompt)
    raw = response.content if isinstance(response.content, str) else "".join(
        item.get("text", "") for item in response.content if isinstance(item, dict)
    )
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
    try:
        return ExtractedFields.model_validate_json(raw), "gemini"
    except (ValidationError, ValueError) as exc:
        raise RuntimeError("The model response did not match the extraction schema") from exc


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_storage()
    get_collection()
    yield


app = FastAPI(title="DocAgent", version="1.0.0", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")


@app.get("/")
def home() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "storage": "s3" if os.getenv("AWS_S3_BUCKET") else "local",
        "llm": "gemini" if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") else "fallback",
    }


@app.get("/api/documents")
def list_documents() -> list[dict[str, Any]]:
    with connect_db() as connection:
        rows = connection.execute(
            """SELECT d.*, EXISTS(SELECT 1 FROM extractions e WHERE e.document_id = d.id) AS has_extraction
               FROM documents d ORDER BY d.created_at DESC"""
        ).fetchall()
    collection = get_collection()
    documents = []
    for row in rows:
        document = stored_document(row)
        document["indexed_chunks"] = len(
            collection.get(where={"document_id": document["id"]}, include=["metadatas"])["ids"]
        )
        documents.append(document)
    return documents


@app.post("/api/documents", status_code=201)
async def upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = Path(file.filename or "document.pdf").name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF file")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"PDF exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    try:
        reader = PdfReader(BytesIO(content))
        pages = [(number, page.extract_text() or "") for number, page in enumerate(reader.pages, start=1)]
    except Exception as exc:
        raise HTTPException(status_code=400, detail="This PDF could not be read") from exc
    if not pages:
        raise HTTPException(status_code=400, detail="The PDF has no pages")

    document_id = str(uuid.uuid4())
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._") or "document.pdf"
    local_path = UPLOAD_DIR / f"{document_id}_{safe_name}"
    local_path.write_bytes(content)
    storage_backend = "local"
    storage_key = None
    bucket = os.getenv("AWS_S3_BUCKET")
    if bucket:
        storage_key = f"docagent/{document_id}/{safe_name}"
        try:
            client = s3_client()
            client.upload_file(str(local_path), bucket, storage_key)
            storage_backend = "s3"
        except Exception as exc:
            local_path.unlink(missing_ok=True)
            raise HTTPException(status_code=502, detail="Could not store the PDF in the configured S3 bucket") from exc

    try:
        indexed_chunks = index_pages(document_id, filename, pages)
        with connect_db() as connection:
            connection.execute(
                "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?)",
                (document_id, filename, len(pages), "\n\n".join(text for _, text in pages), storage_key, storage_backend, utc_now()),
            )
    except Exception as exc:
        with suppress(Exception):
            get_collection().delete(where={"document_id": document_id})
        with suppress(Exception):
            if storage_backend == "s3" and storage_key and bucket:
                s3_client().delete_object(Bucket=bucket, Key=storage_key)
        local_path.unlink(missing_ok=True)
        raise HTTPException(status_code=503, detail="PDF indexing failed. Check the local embedding setup and retry.") from exc

    return {
        "id": document_id,
        "filename": filename,
        "page_count": len(pages),
        "indexed_chunks": indexed_chunks,
        "storage_backend": storage_backend,
        "has_text": any(text.strip() for _, text in pages),
    }


@app.post("/api/documents/{document_id}/reindex")
def reindex_document(document_id: str) -> dict[str, Any]:
    with connect_db() as connection:
        row = connection.execute("SELECT filename FROM documents WHERE id = ?", (document_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    path = next(UPLOAD_DIR.glob(f"{document_id}_*"), None)
    if path is None:
        raise HTTPException(status_code=404, detail="Local PDF copy not found")
    try:
        reader = PdfReader(path)
        pages = [(number, page.extract_text() or "") for number, page in enumerate(reader.pages, start=1)]
        collection = get_collection()
        collection.delete(where={"document_id": document_id})
        indexed_chunks = index_pages(document_id, row["filename"], pages)
    except Exception as exc:
        with suppress(Exception):
            get_collection().delete(where={"document_id": document_id})
        raise HTTPException(status_code=503, detail="PDF reindexing failed. Check the local embedding setup and retry.") from exc
    return {"document_id": document_id, "indexed_chunks": indexed_chunks}


@app.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: str) -> None:
    with connect_db() as connection:
        row = connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Document not found")
        if row["storage_backend"] == "s3" and row["storage_key"] and os.getenv("AWS_S3_BUCKET"):
            s3_client().delete_object(Bucket=os.getenv("AWS_S3_BUCKET"), Key=row["storage_key"])
        get_collection().delete(where={"document_id": document_id})
        with suppress(FileNotFoundError, StopIteration):
            next(UPLOAD_DIR.glob(f"{document_id}_*")).unlink()
        connection.execute("DELETE FROM documents WHERE id = ?", (document_id,))


@app.post("/api/documents/{document_id}/extract")
def extract_document(document_id: str) -> dict[str, Any]:
    with connect_db() as connection:
        row = connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if not row["text_content"].strip():
        raise HTTPException(status_code=422, detail="No selectable text found. Scanned PDFs need OCR before extraction.")
    try:
        result, method = extract_with_llm(row["text_content"])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    payload = result.model_dump()
    payload["method"] = method
    with connect_db() as connection:
        connection.execute(
            "INSERT INTO extractions (document_id, doc_type, fields_json, created_at) VALUES (?, ?, ?, ?)",
            (document_id, result.doc_type, json.dumps(result.fields), utc_now()),
        )
    return payload


@app.get("/api/documents/{document_id}/extraction")
def get_extraction(document_id: str) -> dict[str, Any]:
    with connect_db() as connection:
        row = connection.execute(
            """SELECT e.* FROM extractions e JOIN documents d ON d.id = e.document_id
               WHERE e.document_id = ? ORDER BY e.id DESC LIMIT 1""",
            (document_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No extraction found")
    return {
        "doc_type": row["doc_type"],
        "fields": json.loads(row["fields_json"]),
        "created_at": row["created_at"],
    }


def answer_with_llm(question: str, context: str) -> str | None:
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        google_api_key=api_key,
        temperature=0,
    )
    response = model.invoke(
        "Answer only from the supplied excerpts. Cite every factual claim using the exact bracketed source label, "
        "for example [invoice.pdf, p. 2]. Say when the documents do not contain the answer.\n\n"
        f"EXCERPTS:\n{context}\n\nQUESTION: {question}"
    )
    return response.content if isinstance(response.content, str) else str(response.content)


@app.post("/api/ask")
def ask_question(request: Question) -> dict[str, Any]:
    with connect_db() as connection:
        count = connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    if not count:
        raise HTTPException(status_code=400, detail="Upload a document before asking a question")
    collection = get_collection()
    if collection.count() == 0:
        return {
            "answer": "No indexed passages were found. Reindex the PDF if it contains selectable text; scanned PDFs need OCR first.",
            "sources": [],
        }
    where: dict[str, Any] | None = None
    if request.document_ids:
        where = {"document_id": {"$in": request.document_ids}}
    result = collection.query(
        query_texts=[request.question],
        n_results=min(5, collection.count()),
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    documents = result.get("documents", [[]])[0]
    metadatas = result.get("metadatas", [[]])[0]
    distances = result.get("distances", [[]])[0]
    sources: list[dict[str, Any]] = []
    context_parts: list[str] = []
    seen: set[tuple[str, str, int]] = set()
    for text, metadata, distance in zip(documents, metadatas, distances):
        if not text or not metadata:
            continue
        page = int(metadata["page"])
        filename = str(metadata["filename"])
        document_id = str(metadata["document_id"])
        context_parts.append(f"[{filename}, p. {page}]\n{text}")
        source_key = (document_id, filename, page)
        if source_key not in seen:
            sources.append({"document_id": document_id, "filename": filename, "page": page, "relevance": round(1 - float(distance), 3)})
            seen.add(source_key)
    if not context_parts:
        return {"answer": "No relevant passages found in the selected documents.", "sources": []}
    context = "\n\n".join(context_parts)
    try:
        answer = answer_with_llm(request.question, context)
    except Exception:
        answer = None
    if answer is None:
        excerpts = "\n\n".join(f"• {part}" for part in context_parts[:3])
        answer = f"I found these relevant passages. Add a Gemini API key for a synthesized answer:\n\n{excerpts}"
    return {"answer": answer, "sources": sources}


@app.get("/api/documents/{document_id}/download")
def download_document(document_id: str) -> FileResponse:
    with connect_db() as connection:
        row = connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    path = next(UPLOAD_DIR.glob(f"{document_id}_*"), None)
    if path is None:
        raise HTTPException(status_code=404, detail="Local PDF copy not found")
    return FileResponse(path, media_type="application/pdf", filename=row["filename"], content_disposition_type="inline")
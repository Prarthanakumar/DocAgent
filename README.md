# DocAgent

DocAgent is a document Q&A and information-extraction app for PDF invoices, resumes, and contracts. The Streamlit interface talks to a FastAPI backend that extracts page text, indexes passages in ChromaDB, answers questions with page citations, and saves structured extractions in SQLite.

## Workflow

1. Upload one or more PDFs in the Streamlit Library. FastAPI extracts text page by page, splits it into chunks, and indexes it in ChromaDB. The PDF and document metadata are stored locally by default.
2. Open **Ask documents**, choose one file or all files, and ask a question. ChromaDB retrieves relevant passages. Gemini synthesizes an answer when configured; otherwise DocAgent returns the retrieved passages with citations.
3. Choose **Extract fields** on a document. Gemini or the local fallback produces invoice, resume, or contract fields, Pydantic validates the result, and SQLite stores it. View or download the result as JSON.
4. Use **Reindex** to rebuild a document's missing Chroma index. **Remove** deletes its PDF, vectors, and saved extractions.

## Stack

- Python 3.11+, Streamlit, FastAPI, Pydantic
- ChromaDB with local embeddings and LangChain text splitting
- Gemini via LangChain when `GOOGLE_API_KEY` is configured
- SQLite for document metadata and extraction history
- Local PDF storage by default; optional AWS S3 storage

## Setup (Windows PowerShell)

Run from the project root. Python 3.11 or newer is recommended.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and set `GOOGLE_API_KEY` to enable Gemini answers and extraction. Keep the key in `.env`, not `.env.example`; `.env` is excluded from Git. Without a key, local retrieval and rule-based extraction remain available.

If PowerShell blocks activation, allow it for the current terminal and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Run

Start the FastAPI backend in the first terminal:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --env-file .env
```

Start the Streamlit frontend in a second terminal:

```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run streamlit_app.py
```

Open <http://127.0.0.1:8501>. FastAPI runs at <http://127.0.0.1:8000>; interactive API documentation is at <http://127.0.0.1:8000/docs>. The Streamlit sidebar reports whether the backend loaded Gemini or is using fallback mode.

## Configuration and data

| Setting | Purpose | Default |
| --- | --- | --- |
| `GOOGLE_API_KEY` | Gemini answers and extraction | unset |
| `GEMINI_MODEL` | Gemini model name | `gemini-3.8-flash` |
| `AWS_S3_BUCKET` | Enable S3 PDF storage | unset (local storage) |
| `AWS_REGION` | S3 region | `us-east-1` |
| `DOCAGENT_DATA_DIR` | SQLite, ChromaDB, and upload location | `./data` |
| `DOCAGENT_API_URL` | FastAPI base URL used by Streamlit | `http://127.0.0.1:8000` |
| `MAX_UPLOAD_MB` | Maximum PDF upload size | `30` |

ChromaDB uses a local embedding model; the first indexing run may download it. Tokenizers is version-constrained for compatibility with Chroma's default embedder. To enable S3, set `AWS_S3_BUCKET` and `AWS_REGION`, then configure credentials through the standard AWS profile or IAM role chain. The app keeps a local PDF copy for citations and downloads.

PDFs without selectable text need OCR before indexing; OCR is not included. If a document has no indexed chunks, use **Reindex** in the Library after fixing the embedding setup.

## Tests

With the virtual environment active:

```powershell
python -m pytest -q
```

## API

- `POST /api/documents` — upload and index a PDF.
- `GET /api/documents` — list documents, extraction status, and indexed chunk counts.
- `POST /api/documents/{id}/reindex` — rebuild a document's vector index.
- `POST /api/ask` — ask a question; optionally pass `document_ids` to scope retrieval.
- `POST /api/documents/{id}/extract` and `GET /api/documents/{id}/extraction` — create or fetch structured fields.
- `GET /api/documents/{id}/download` — open or download the source PDF.
- `DELETE /api/documents/{id}` — remove the document and its derived data.

This starter is intended for local development. Add authentication, authorization, rate limiting, encryption, and monitoring before exposing it to untrusted networks or using it with sensitive production documents.
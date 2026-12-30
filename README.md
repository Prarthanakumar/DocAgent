# 📄 DocAgent

**Ask questions about PDF invoices, resumes and contracts, and turn them into structured data.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB) ![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688) ![Streamlit](https://img.shields.io/badge/Streamlit-frontend-FF4B4B) ![ChromaDB](https://img.shields.io/badge/ChromaDB-vector%20store-6E56CF) ![Gemini](https://img.shields.io/badge/Gemini-optional-4285F4)

[Features](#-features) · [Workflow](#-workflow) · [Quick start](#-quick-start) · [Configuration](#-configuration) · [API](#-api)

## ✨ Features

| Feature | What it does |
|---|---|
| 💬 Document Q&A | Searches one or all files and cites the pages |
| 🧾 Field extraction | Produces validated invoice, resume or contract fields as JSON |
| 🗄️ History | Saves metadata and extractions in SQLite |
| 🔁 Fallback mode | Local retrieval and rule-based extraction without an API key |
| ☁️ Storage | Local by default, optional AWS S3 |

## 🔄 Workflow

```mermaid
flowchart TD
    U([👤 User]) --> UI[Streamlit UI] --> API[FastAPI backend]

    API -->|Upload| P[Extract page text] --> C[Split into chunks] --> V[(ChromaDB)]
    API -->|Ask| Q[Retrieve passages] --> A{Gemini configured?}
    V --> Q
    A -->|Yes| G[Answer with citations]
    A -->|No| R[Passages with citations]
    API -->|Extract| E[Gemini or local fallback] --> Y[Pydantic validation] --> S[(SQLite)]
```

## 🚀 Quick start

**Requires:** Python 3.11+ and Windows PowerShell. Run from the project root.

### 1. Install

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

If activation is blocked, run this and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### 2. Add your key (optional)

Set `GOOGLE_API_KEY` in `.env` to enable Gemini. Never put it in `.env.example`; `.env` is excluded from Git.

### 3. Run

Terminal 1, backend:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload --env-file .env
```

Terminal 2, frontend:

```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run streamlit_app.py
```

| Service | Address |
|---|---|
| App | http://127.0.0.1:8501 |
| API | http://127.0.0.1:8000 |
| API docs | http://127.0.0.1:8000/docs |

The sidebar shows whether Gemini or fallback mode is active.

## 🧭 How to use

1. **Upload** PDFs in the Library.
2. **Ask documents:** choose one file or all, then ask a question.
3. **Extract fields**, then view or download the JSON.
4. **Reindex** rebuilds a missing index. **Remove** deletes the PDF, vectors and extractions.

## ⚙️ Configuration

| Setting | Purpose | Default |
|---|---|---|
| `GOOGLE_API_KEY` | Gemini answers and extraction | unset |
| `GEMINI_MODEL` | Gemini model name | `gemini-3.8-flash` |
| `AWS_S3_BUCKET` | Enables S3 PDF storage | unset (local) |
| `AWS_REGION` | S3 region | `us-east-1` |
| `DOCAGENT_DATA_DIR` | SQLite, ChromaDB and uploads | `./data` |
| `DOCAGENT_API_URL` | Backend URL used by Streamlit | `http://127.0.0.1:8000` |
| `MAX_UPLOAD_MB` | Upload size limit | `30` |

For S3, set the bucket and region and use a standard AWS profile or IAM role. A local PDF copy is kept for citations and downloads.

## 🔌 API

| Method | Endpoint | Action |
|---|---|---|
| `POST` | `/api/documents` | Upload and index a PDF |
| `GET` | `/api/documents` | List documents, extraction status and chunk counts |
| `POST` | `/api/documents/{id}/reindex` | Rebuild the index |
| `POST` | `/api/ask` | Ask a question (optional `document_ids`) |
| `POST` | `/api/documents/{id}/extract` | Create an extraction |
| `GET` | `/api/documents/{id}/extraction` | Fetch an extraction |
| `GET` | `/api/documents/{id}/download` | Get the source PDF |
| `DELETE` | `/api/documents/{id}` | Delete the document and its data |

## 🧪 Tests

```powershell
python -m pytest -q
```

## ⚠️ Limitations

- OCR is not included, so scanned PDFs need OCR before indexing.
- The first indexing run may download the local embedding model.
- Tokenizers is version-constrained for Chroma compatibility.
- Intended for local development. Add authentication, authorization, rate limiting, encryption and monitoring before exposing it or using sensitive documents.

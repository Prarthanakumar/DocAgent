from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
API_BASE = os.getenv("DOCAGENT_API_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT = 90

st.set_page_config(
    page_title="DocAgent | Document intelligence",
    page_icon="D",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700&family=Fraunces:opsz,wght@9..144,500;9..144,600&display=swap');
    :root { --ink:#1b201b; --paper:#f6f7f3; --muted:#788078; --line:#e4e7e0; --lime:#d3f566; --coral:#ee765c; }
    html, body, [class*="css"] { font-family:'DM Sans','Trebuchet MS',sans-serif; }
    .stApp { background:var(--paper); color:var(--ink); }
    [data-testid="stSidebar"] { background:#19211d; border-right:0; }
    [data-testid="stSidebar"] * { color:#eef2eb; }
    [data-testid="stSidebar"] [data-testid="stRadio"] label { padding:7px 9px; border-radius:4px; }
    [data-testid="stSidebar"] [data-testid="stRadio"] label:hover { background:#29332c; }
    .brand { display:flex; align-items:center; gap:10px; padding:8px 0 26px; color:#f4f6f0; font-size:20px; font-weight:700; }
    .brand-mark { display:inline-flex; height:21px; align-items:end; gap:2px; padding:3px; border:1px solid #576054; border-radius:5px; }
    .brand-mark i { display:block; width:4px; border-radius:2px 2px 0 0; background:var(--lime); }
    .brand-mark i:nth-child(1) { height:6px; }.brand-mark i:nth-child(2) { height:11px; }.brand-mark i:nth-child(3) { height:8px; }
    .brand-period,.heading-period { color:#a6cc32; }
    .eyebrow { margin:0 0 10px; color:#7d857c; font:10px 'DM Mono',Consolas,monospace; }
    h1 { margin:0; color:var(--ink); font:500 42px/1.08 'Fraunces',Georgia,serif; letter-spacing:0; }
    .subtitle { margin:9px 0 26px; color:#777f76; font-size:13px; }
    .section-title { margin:28px 0 12px; color:#242a24; font:500 23px 'Fraunces',Georgia,serif; }
    .stButton > button, .stDownloadButton > button, .stLinkButton > a { min-height:38px; border:1px solid #dce1d8; border-radius:4px; background:white; color:#252b25; font-weight:600; }
    .stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover { border-color:#a6bd71; color:#222922; }
    .stButton > button[kind="primaryFormSubmit"], .stFormSubmitButton > button { border-color:#c4e84c; background:var(--lime); color:#1b201b; }
    .stTextArea textarea, .stTextInput input, .stSelectbox [data-baseweb="select"] > div { border-color:#e1e6dd; border-radius:4px; background:#fff; }
    [data-testid="stMetric"] { padding:11px 14px; border:1px solid var(--line); border-radius:4px; background:#fff; }
    [data-testid="stMetricLabel"] { color:#788078; font:10px 'DM Mono',Consolas,monospace; }
    [data-testid="stMetricValue"] { color:#1b201b; font:500 25px 'Fraunces',Georgia,serif; }
    [data-testid="stFileUploader"] section { border:1px dashed #cbd2c7; border-radius:5px; background:#f9faf7; }
    [data-testid="stExpander"] { border-color:var(--line); border-radius:4px; background:#fff; }
    .doc-meta { color:#7c847b; font-size:11px; }
    .footer { margin-top:30px; padding-top:14px; border-top:1px solid var(--line); color:#949b92; font:9px 'DM Mono',Consolas,monospace; }
    [data-testid="stAlert"] { border-radius:4px; }
    @media (max-width:700px) { h1 { font-size:34px; } }
    </style>
    """,
    unsafe_allow_html=True,
)


def api_request(method: str, path: str, **kwargs: Any) -> Any:
    timeout = kwargs.pop("timeout", REQUEST_TIMEOUT)
    response = requests.request(
        method,
        f"{API_BASE}{path}",
        timeout=timeout,
        **kwargs,
    )
    if not response.ok:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise RuntimeError(str(detail))
    if response.status_code == 204:
        return None
    return response.json()


def fetch_documents() -> list[dict[str, Any]]:
    return api_request("GET", "/api/documents")


def show_brand() -> None:
    st.markdown(
        '<div class="brand"><span class="brand-mark"><i></i><i></i><i></i></span>'
        '<span>docagent<span class="brand-period">.</span></span></div>',
        unsafe_allow_html=True,
    )


def format_date(value: str) -> str:
    return value[:10] if value else ""


def show_library(documents: list[dict[str, Any]]) -> None:
    st.markdown('<p class="eyebrow">DOCUMENT INTELLIGENCE</p>', unsafe_allow_html=True)
    st.markdown('<h1>Your library<span class="heading-period">.</span></h1>', unsafe_allow_html=True)
    st.markdown('<p class="subtitle">One place for the details hidden in your documents.</p>', unsafe_allow_html=True)

    total_pages = sum(document["page_count"] for document in documents)
    extracted = sum(bool(document["has_extraction"]) for document in documents)
    metric_columns = st.columns(3)
    metric_columns[0].metric("DOCUMENTS", len(documents))
    metric_columns[1].metric("TOTAL PAGES", total_pages)
    metric_columns[2].metric("EXTRACTED", extracted)

    st.markdown('<h2 class="section-title">Add documents</h2>', unsafe_allow_html=True)
    with st.form("upload-form", clear_on_submit=True):
        files = st.file_uploader(
            "Drop PDFs here or browse files",
            type=["pdf"],
            accept_multiple_files=True,
            help="PDF files only. Upload limit is controlled by MAX_UPLOAD_MB.",
        )
        submitted = st.form_submit_button("Upload and index", type="primary", use_container_width=True)
    if submitted:
        if not files:
            st.warning("Choose at least one PDF to upload.")
        else:
            successes = 0
            progress = st.progress(0, text="Preparing PDFs…")
            for index, uploaded_file in enumerate(files):
                try:
                    result = api_request(
                        "POST",
                        "/api/documents",
                        files={"file": (uploaded_file.name, uploaded_file.getvalue(), "application/pdf")},
                    )
                    successes += 1
                    if not result.get("has_text"):
                        st.warning(f"{uploaded_file.name} has no selectable text. OCR is needed for scanned PDFs.")
                except (RuntimeError, requests.RequestException) as error:
                    st.error(f"{uploaded_file.name}: {error}")
                progress.progress((index + 1) / len(files), text=f"Indexed {index + 1} of {len(files)} PDFs")
            progress.empty()
            if successes:
                st.success(f"Indexed {successes} PDF{'s' if successes != 1 else ''}.")
                st.rerun()

    st.markdown('<h2 class="section-title">Recent documents</h2>', unsafe_allow_html=True)
    if not documents:
        with st.container(border=True):
            st.markdown("### A clean slate.")
            st.caption("Upload your first PDF to search it, ask questions, and extract its key fields.")
        return

    for document in documents:
        with st.container(border=True):
            info, index_column, extract_column, remove_column = st.columns([5.5, 1.4, 1.5, 1.2], vertical_alignment="center")
            info.markdown(f"**{document['filename']}**")
            info.markdown(
                f"<span class='doc-meta'>{document['page_count']} pages · {format_date(document['created_at'])}"
                f" · {document.get('indexed_chunks', 0)} indexed chunks"
                f" · {'Extracted' if document['has_extraction'] else 'Ready to extract'}</span>",
                unsafe_allow_html=True,
            )
            if document.get("indexed_chunks", 0) == 0:
                if index_column.button("Reindex", key=f"reindex-{document['id']}", use_container_width=True):
                    with st.spinner(f"Indexing {document['filename']}…"):
                        try:
                            result = api_request("POST", f"/api/documents/{document['id']}/reindex")
                            st.success(f"Indexed {result['indexed_chunks']} passages.")
                            st.rerun()
                        except (RuntimeError, requests.RequestException) as error:
                            st.error(str(error))
            extract_label = "Re-extract" if document["has_extraction"] else "Extract fields"
            if extract_column.button(extract_label, key=f"extract-{document['id']}", use_container_width=True):
                with st.spinner(f"Extracting fields from {document['filename']}…"):
                    try:
                        extracted = api_request("POST", f"/api/documents/{document['id']}/extract")
                        st.session_state["latest_extraction"] = {
                            "document_id": document["id"],
                            "payload": extracted,
                        }
                        st.success(f"Extracted {len(extracted.get('fields', {}))} fields using {extracted['method']}.")
                        st.rerun()
                    except (RuntimeError, requests.RequestException) as error:
                        st.error(str(error))
            if remove_column.button("Remove", key=f"remove-{document['id']}", use_container_width=True):
                try:
                    api_request("DELETE", f"/api/documents/{document['id']}")
                    st.session_state.pop("latest_extraction", None)
                    st.success(f"Removed {document['filename']}.")
                    st.rerun()
                except (RuntimeError, requests.RequestException) as error:
                    st.error(str(error))

            cached = st.session_state.get("latest_extraction", {})
            if cached.get("document_id") == document["id"]:
                payload = cached["payload"]
                with st.expander(f"Latest extraction · {payload['doc_type'].title()}", expanded=True):
                    st.json(payload["fields"])
                    st.download_button(
                        "Download JSON",
                        data=json.dumps(payload, indent=2),
                        file_name=f"{Path(document['filename']).stem}-extraction.json",
                        mime="application/json",
                        key=f"download-{document['id']}",
                    )
            elif document["has_extraction"]:
                with st.expander("View saved extraction"):
                    try:
                        payload = api_request("GET", f"/api/documents/{document['id']}/extraction")
                        st.json(payload["fields"])
                        st.download_button(
                            "Download JSON",
                            data=json.dumps(payload, indent=2),
                            file_name=f"{Path(document['filename']).stem}-extraction.json",
                            mime="application/json",
                            key=f"saved-download-{document['id']}",
                        )
                    except (RuntimeError, requests.RequestException) as error:
                        st.error(str(error))


def show_ask(documents: list[dict[str, Any]]) -> None:
    st.markdown('<p class="eyebrow">GROUNDED IN YOUR FILES</p>', unsafe_allow_html=True)
    st.markdown('<h1>Ask anything<span class="heading-period">.</span></h1>', unsafe_allow_html=True)
    st.markdown('<p class="subtitle">Answers come with page-level sources, so you can verify every detail.</p>', unsafe_allow_html=True)
    if not documents:
        st.info("Upload a PDF in Library before asking a question.")
        return

    document_choices = {"All documents": None}
    document_choices.update({document["filename"]: document["id"] for document in documents})
    with st.form("question-form"):
        question = st.text_area(
            "Your question",
            placeholder="What is the payment due date on the Acme invoice?",
            height=112,
        )
        selected_document = st.selectbox("Search in", list(document_choices))
        submitted = st.form_submit_button("Ask documents", type="primary")

    if submitted:
        if len(question.strip()) < 2:
            st.warning("Write a question first.")
        else:
            with st.spinner("Searching your documents…"):
                try:
                    document_id = document_choices[selected_document]
                    payload = api_request(
                        "POST",
                        "/api/ask",
                        json={
                            "question": question.strip(),
                            "document_ids": [document_id] if document_id else None,
                        },
                    )
                    st.session_state["latest_answer"] = payload
                except (RuntimeError, requests.RequestException) as error:
                    st.error(str(error))

    answer = st.session_state.get("latest_answer")
    if answer:
        st.markdown('<h2 class="section-title">Answer</h2>', unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(answer["answer"])
        sources = answer.get("sources", [])
        if sources:
            st.markdown("**Source pages**")
            source_columns = st.columns(min(3, len(sources)))
            for index, source in enumerate(sources):
                document = next((item for item in documents if item["id"] == source["document_id"]), None)
                if document:
                    source_columns[index % len(source_columns)].link_button(
                        f"p. {source['page']} · {source['filename']}",
                        f"{API_BASE}/api/documents/{document['id']}/download#page={source['page']}",
                        use_container_width=True,
                    )


def main() -> None:
    show_brand()
    st.sidebar.markdown("<span style='color:#9aa49a;font:10px monospace'>WORKSPACE</span>", unsafe_allow_html=True)
    page = st.sidebar.radio("Workspace", ["Library", "Ask documents"], label_visibility="collapsed")
    st.sidebar.divider()
    st.sidebar.caption("PRIVATE BY DEFAULT")
    st.sidebar.caption("Your documents stay yours.")

    try:
        health = api_request("GET", "/api/health", timeout=4)
        documents = fetch_documents()
    except (RuntimeError, requests.RequestException) as error:
        st.error(f"DocAgent API is unavailable at {API_BASE}. Start the FastAPI backend first.\n\n{error}")
        st.stop()

    st.sidebar.success("S3 storage" if health.get("storage") == "s3" else "Local storage")
    st.sidebar.info("Gemini connected" if health.get("llm") == "gemini" else "Gemini key not loaded · using fallback")
    if page == "Library":
        show_library(documents)
    else:
        show_ask(documents)
    st.markdown(
        '<div class="footer">DOCAGENT / DOCUMENT INTELLIGENCE <span style="float:right">Built for the details that matter.</span></div>',
        unsafe_allow_html=True,
    )


main()
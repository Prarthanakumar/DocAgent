from main import ExtractedFields, extract_with_llm, fallback_extract


def test_invoice_fallback_extracts_common_fields() -> None:
    result = fallback_extract(
        "ACME SERVICES\nInvoice Number: INV-204\nInvoice Date: 2026-10-03\n"
        "Due Date: 2026-10-25\nAmount Due: $1,234.50\nContact: billing@acme.test"
    )

    assert result.doc_type == "invoice"
    assert result.fields["invoice_number"] == "INV-204"
    assert result.fields["due_date"] == "2026-10-25"
    assert result.fields["total"] == "$1,234.50"
    assert result.fields["email"] == "billing@acme.test"


def test_resume_fallback_extracts_skills() -> None:
    result = fallback_extract("Jordan Lee\nProfessional Experience\nSkills: Python, FastAPI, SQL")

    assert result.doc_type == "resume"
    assert result.fields["name"] == "Jordan Lee"
    assert result.fields["skills"] == ["Python", "FastAPI", "SQL"]


def test_extraction_uses_fallback_without_api_key(monkeypatch) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    result, method = extract_with_llm("This agreement is between two parties.")

    assert method == "fallback"
    assert result.doc_type == "contract"


def test_extraction_schema_rejects_unknown_document_type() -> None:
    try:
        ExtractedFields.model_validate({"doc_type": "spreadsheet", "fields": {}})
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid document types should fail Pydantic validation")
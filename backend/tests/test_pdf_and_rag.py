import uuid

from app.database import SessionLocal
from app.models import AnonymousSession, Document, DocumentChunk
from app.services.appeal_gen import export_appeal_pdf
from app.services.chunker import chunk_pages
from app.services.pdf_processor import process_pdf
from app.services.rag import compute_rrf
from app.services.analyzer import verify_citation_against_chunks
from tests.conftest import make_sample_pdf


def test_pdf_extraction_classification_and_chunking():
    policy_pdf = make_sample_pdf([
        "POLICY WORDING AND TERMS AND CONDITIONS",
        "Policy No: POL-99887766",
        "SECTION 4 EXCLUSIONS AND WAITING PERIODS",
        "4.1 Pre-Existing Diseases shall have a waiting period of 36 months from policy inception.",
        "4.2 Emergency hospitalization due to sudden acute illness is covered from Day 1.",
    ])
    res = process_pdf(policy_pdf, "my_policy.pdf")
    assert res.page_count == 1
    assert res.document_type == "policy"
    assert res.extracted_metadata.get("policy_number") == "POL-99887766"

    chunks = chunk_pages(res.pages, max_chars=250, overlap_chars=40)
    assert len(chunks) >= 1
    assert any(c.clause_number in ("4.1", "4.2") for c in chunks)

    rej_pdf = make_sample_pdf([
        "CLAIM REPUDIATION LETTER",
        "Claim No: CLM-445566",
        "Reason for Rejection: Claim is not payable under Clause 4.1 pre-existing disease waiting period.",
        "You may approach our Grievance Redressal Officer or Insurance Ombudsman.",
    ])
    rej_res = process_pdf(rej_pdf, "rejection.pdf")
    assert rej_res.document_type == "rejection_letter"
    assert rej_res.extracted_metadata.get("claim_number") == "CLM-445566"


def test_rrf_ranking_combines_semantic_and_keyword():
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    scores = compute_rrf(semantic_ids=[a, b, c], keyword_ids=[b, c, a], k=60)
    # b is rank 2 semantic + rank 1 keyword -> highest combined score
    assert scores[b] > scores[c]
    assert scores[b] > scores[a]


def test_independent_citation_verification(client):
    sess_resp = client.post("/api/session")
    assert sess_resp.status_code == 201
    sid = uuid.UUID(sess_resp.json()["session_id"])

    case_resp = client.post("/api/cases", json={"title": "Citation Case", "insurance_type": "health"})
    case_id = uuid.UUID(case_resp.json()["case_id"])

    db = SessionLocal()
    try:
        user_id = db.query(AnonymousSession).filter(AnonymousSession.session_id == sid).first().owner_id
        doc_id = uuid.uuid4()
        doc = Document(
            document_id=doc_id,
            case_id=case_id,
            user_id=user_id,
            document_type="policy",
            storage_backend="local",
            file_size_bytes=1024,
            original_filename="policy.pdf",
            processing_status="completed",
            page_count=2,
        )
        db.add(doc)
        db.flush()
        db.add(
            DocumentChunk(
                document_id=doc_id,
                case_id=case_id,
                user_id=user_id,
                page_number=2,
                section_heading="EXCLUSIONS",
                clause_number="4.2",
                chunk_index=0,
                extracted_text="4.2 Emergency hospitalization due to sudden acute illness is covered from Day 1.",
            )
        )
        db.commit()

        ok, cid, _ = verify_citation_against_chunks(
            db, user_id, case_id, str(doc_id), 2, "Emergency hospitalization due to sudden acute illness is covered from Day 1"
        )
        assert ok is True
        assert cid is not None

        bad, _, _ = verify_citation_against_chunks(
            db, user_id, case_id, str(doc_id), 2, "This fabricated clause does not exist anywhere in the policy."
        )
        assert bad is False
    finally:
        db.close()


def test_upload_rejects_invalid_pdf(client):
    assert client.post("/api/session").status_code == 201
    case_id = client.post("/api/cases", json={"title": "Bad Upload", "insurance_type": "health"}).json()["case_id"]

    resp = client.post(
        "/api/documents/upload",
        data={"case_id": case_id},
        files={"file": ("not_a_pdf.pdf", b"PLAIN_TEXT_NOT_PDF", "application/pdf")},
    )
    assert resp.status_code == 400


def test_reportlab_appeal_pdf_export():
    pdf_bytes = export_appeal_pdf(
        subject_line="Appeal for Claim #CLM-123",
        letter_body="Dear Grievance Redressal Officer,\n\nPlease reconsider our claim under Clause 4.2.",
        attachment_checklist=["Policy Copy", "Discharge Summary"],
        review_status="draft_requires_review",
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 500

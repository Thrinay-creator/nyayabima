import io
import json
import re
from xml.sax.saxutils import escape

from pydantic import BaseModel, Field, ValidationError
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.models import Analysis, Citation, ClaimCase
from app.services.ai import AIProviderManager, ai_manager
from app.services.ai.privacy import redact_pii
from app.services.analyzer import LANGUAGE_NAMES, _extract_json_block


class AppealDraftOutput(BaseModel):
    subject_line: str
    letter_body: str
    attachment_checklist: list[str] = Field(default_factory=list)


def generate_appeal_draft(
    case: ClaimCase,
    analysis: Analysis,
    citations: list[Citation],
    language: str = "en",
    policyholder_name: str | None = None,
    policyholder_address: str | None = None,
    allowed_providers: set[str] | None = None,
    manager: AIProviderManager | None = None,
) -> AppealDraftOutput:
    """Generate a formal, evidence-backed appeal letter using AIProviderManager."""
    active_manager = manager or ai_manager
    verified_cits = [c for c in citations if c.verified] or citations
    cit_lines = "\n".join(
        f"- Page {c.page_number}, Clause {c.clause_number or 'N/A'}: \"{redact_pii(c.source_text[:280])}\" (Claim: {redact_pii(c.associated_claim)})"
        for c in verified_cits[:8]
    )
    lang_label = LANGUAGE_NAMES.get(language, "English")

    system_prompt = (
        "You are NyayaBima, drafting a formal, respectful insurance claim appeal letter to an Indian insurer's "
        "Grievance Redressal Officer (GRO). Rely ONLY on the verified analysis and citations provided. "
        "Do not invent facts, policy clauses, or legal guarantees. "
        f"Write the letter in {lang_label}, keeping exact English policy clause references intact. "
        "Respond strictly with JSON: {\"subject_line\": str, \"letter_body\": str, \"attachment_checklist\": [str]}."
    )
    user_prompt = (
        f"Case Title: {case.title}\n"
        f"Insurance Type: {case.insurance_type}\n"
        f"Insurer: {case.insurer_name or '[Insurer Name]'}\n"
        f"Policy Number: {case.policy_number or '[Policy Number]'}\n"
        f"Claim Number: {case.claim_number or '[Claim Number]'}\n"
        f"Policyholder Name: {policyholder_name or '[Policyholder Name]'}\n"
        f"Policyholder Address: {policyholder_address or '[Policyholder Address]'}\n\n"
        f"Stated Rejection Reason: {redact_pii(analysis.rejection_reason or 'Not specified')}\n"
        f"Summary: {redact_pii(analysis.plain_language_summary or '')}\n"
        f"Missing Information to Address: {json.dumps(analysis.missing_information)}\n\n"
        f"Verified Policy Citations:\n{cit_lines or 'No verified citations available.'}\n\n"
        "Include a clear note at the end that this draft requires policyholder review before submission."
    )

    ai_resp = active_manager.generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        allowed_providers=allowed_providers,
    )
    try:
        return AppealDraftOutput.model_validate(_extract_json_block(ai_resp.content))
    except (json.JSONDecodeError, ValidationError):
        repair_resp = active_manager.generate_structured(
            system_prompt=system_prompt,
            user_prompt=f"Convert this into valid JSON with keys subject_line, letter_body, attachment_checklist:\n{ai_resp.content}",
            allowed_providers=allowed_providers,
        )
        return AppealDraftOutput.model_validate(_extract_json_block(repair_resp.content))


def export_appeal_pdf(
    subject_line: str,
    letter_body: str,
    attachment_checklist: list[str],
    review_status: str,
) -> bytes:
    """Render an appeal letter to PDF using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=subject_line[:100],
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AppealSubject",
        parent=styles["Heading2"],
        fontSize=13,
        leading=17,
        spaceAfter=10,
    )
    body_style = ParagraphStyle(
        "AppealBody",
        parent=styles["Normal"],
        fontSize=10.5,
        leading=15,
        spaceAfter=8,
    )
    note_style = ParagraphStyle(
        "AppealNote",
        parent=styles["Italic"],
        fontSize=9,
        leading=12,
        spaceAfter=10,
    )

    story = []
    if review_status != "reviewed_by_user":
        story.append(
            Paragraph(
                "DRAFT NOTICE: Please review, verify all dates and policy numbers, and sign before submitting.",
                note_style,
            )
        )
    story.append(Paragraph(f"Subject: {escape(subject_line)}", title_style))
    story.append(Spacer(1, 4 * mm))

    for para in re.split(r"\n{2,}", letter_body.strip()):
        safe_para = escape(para).replace("\n", "<br/>")
        story.append(Paragraph(safe_para, body_style))

    if attachment_checklist:
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph("<b>Recommended Attachment Checklist:</b>", body_style))
        for item in attachment_checklist:
            story.append(Paragraph(f"&bull; {escape(item)}", body_style))

    doc.build(story)
    return buffer.getvalue()

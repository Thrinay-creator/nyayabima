from app.models import Analysis, ClaimCase
from app.schemas import EscalationChecklistOut, EscalationStep


def build_escalation_checklist(case: ClaimCase, latest_analysis: Analysis | None) -> EscalationChecklistOut:
    """Build India-specific grievance & Ombudsman escalation checklist."""
    missing = list(latest_analysis.missing_information) if latest_analysis else []
    base_docs = [
        "Signed appeal letter citing policy clauses and claim number",
        "Copy of the insurance policy schedule and policy wording",
        "Copy of the insurer's claim rejection / repudiation letter",
        "All hospital/repair bills, discharge summary, and diagnostic reports (as applicable)",
    ]
    if missing:
        base_docs.extend([f"Additional evidence to address gap: {m}" for m in missing[:4]])

    steps = [
        EscalationStep(
            step_number=1,
            stage="Insurer Internal Grievance (GRO)",
            title="Submit Written Appeal to the Insurer's Grievance Redressal Officer",
            description=(
                "Send your evidence-backed appeal letter and supporting documents to the insurer's "
                "Grievance Redressal Officer (GRO) via their official grievance email or portal, and retain the acknowledgment number."
            ),
            timeline="Insurer must acknowledge within 3 working days and resolve within 15 days (IRDAI Protection of Policyholders' Interests Regulations).",
            official_channel="Insurer's designated Grievance Redressal Officer (GRO) email / branch / online portal",
            eligibility_and_limits="Available for all policyholders as the mandatory first escalation step before approaching IRDAI or the Ombudsman.",
            required_documents=base_docs,
            attention_flag="Keep proof of submission date and complaint reference number; 30 days of non-resolution unlocks Ombudsman eligibility.",
        ),
        EscalationStep(
            step_number=2,
            stage="IRDAI Bima Bharosa (IGMS)",
            title="Escalate Unresolved Complaint to IRDAI Bima Bharosa",
            description=(
                "If the insurer does not respond within 15 days or provides an unsatisfactory reply, "
                "register your complaint on IRDAI's Integrated Grievance Management System (Bima Bharosa)."
            ),
            timeline="File after 15 days of GRO submission without resolution, or immediately upon unsatisfactory GRO reply.",
            official_channel="https://bimabharosa.irdai.gov.in | Toll-free: 155255 or 1800 4254 732 | complaints@irdai.gov.in",
            eligibility_and_limits="Free government portal for tracking insurer compliance; IRDAI facilitates resolution but does not adjudicate monetary awards.",
            required_documents=[
                "GRO complaint reference number and submission proof",
                "Copy of GRO response (if received)",
                "Policy & rejection letter copies",
            ],
            attention_flag=None,
        ),
        EscalationStep(
            step_number=3,
            stage="Insurance Ombudsman",
            title="File Complaint with the Jurisdictional Insurance Ombudsman",
            description=(
                "If your claim remains unresolved for 30 days after approaching the insurer, or you are "
                "dissatisfied with the final GRO decision, file a free complaint with the Insurance Ombudsman."
            ),
            timeline="Must be filed within 1 year from the date of the insurer's final rejection/order.",
            official_channel="Council for Insurance Ombudsmen: https://www.cioins.co.in (Form VI-A / online portal)",
            eligibility_and_limits=(
                "Pecuniary jurisdiction up to Rs. 50 lakh (including claim + compensation). "
                "Applies to individual/personal lines policies; matter must not be pending before any court, consumer forum, or arbitrator."
            ),
            required_documents=[
                "Form VI-A / Ombudsman complaint form",
                "Copy of representation to insurer and insurer's final reply (or proof 30 days elapsed)",
                "Policy copy, rejection letter, and supporting medical/claim records",
            ],
            attention_flag="Strict 1-year limitation period from final rejection date.",
        ),
    ]

    return EscalationChecklistOut(
        case_id=case.case_id,
        insurance_type=case.insurance_type,
        insurer_name=case.insurer_name,
        steps=steps,
    )

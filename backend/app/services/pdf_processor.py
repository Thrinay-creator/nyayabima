from dataclasses import dataclass, field
import io
import re

import pymupdf  # PyMuPDF
from PIL import Image
import pytesseract

from app.config import settings

if settings.TESSERACT_CMD:
    pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD


@dataclass
class PageText:
    page_number: int
    text: str
    ocr_used: bool = False


@dataclass
class ExtractionResult:
    pages: list[PageText]
    page_count: int
    ocr_used: bool
    document_type: str
    classification_confidence: float
    needs_type_confirmation: bool
    extracted_metadata: dict = field(default_factory=dict)


class PDFProcessingError(Exception):
    """Raised when a PDF is corrupted, password-protected, or unreadable."""


def check_ocr_health() -> dict:
    """Verify Tesseract executable and configured OCR language packs at runtime."""
    configured_langs = [l.strip() for l in settings.OCR_LANGUAGES.split("+") if l.strip()]
    try:
        version = str(pytesseract.get_tesseract_version())
        installed_langs = pytesseract.get_languages(config="")
        missing_langs = [l for l in configured_langs if l not in installed_langs]
        return {
            "available": True,
            "version": version,
            "configured_languages": configured_langs,
            "installed_languages": installed_langs,
            "missing_languages": missing_langs,
            "error": f"Missing OCR language packs: {', '.join(missing_langs)}" if missing_langs else None,
        }
    except Exception as exc:
        return {
            "available": False,
            "version": None,
            "configured_languages": configured_langs,
            "installed_languages": [],
            "missing_languages": configured_langs,
            "error": f"Tesseract OCR not available ({exc}). Install tesseract-ocr with eng, hin, tel packs.",
        }


def _try_ocr_page(page: pymupdf.Page, lang: str | None = None) -> tuple[str, str | None]:
    """Render a PyMuPDF page and run Tesseract OCR."""
    target_lang = lang or settings.OCR_LANGUAGES or "eng"
    try:
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img, lang=target_lang)
        return text.strip(), None
    except Exception as exc:
        return "", f"Tesseract OCR unavailable or failed for '{target_lang}': {exc}"


def extract_pdf_pages(raw_bytes: bytes) -> tuple[list[PageText], bool, list[str]]:
    """Extract text from each PDF page, falling back to Tesseract OCR for scanned pages."""
    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFProcessingError(f"Corrupted or unreadable PDF: {exc}") from exc

    if doc.needs_pass:
        doc.close()
        raise PDFProcessingError(
            "This PDF is password-protected. Please upload an unlocked copy."
        )

    if doc.page_count == 0:
        doc.close()
        raise PDFProcessingError("This PDF contains zero pages.")

    pages: list[PageText] = []
    any_ocr = False
    ocr_warnings: list[str] = []

    for idx in range(doc.page_count):
        page = doc.load_page(idx)
        text = page.get_text("text").strip()
        used_ocr = False
        if len(text) < 40:
            ocr_text, warn = _try_ocr_page(page)
            if warn:
                ocr_warnings.append(f"Page {idx + 1}: {warn}")
            if len(ocr_text) > len(text):
                text = ocr_text
                used_ocr = True
                any_ocr = True
        pages.append(PageText(page_number=idx + 1, text=text, ocr_used=used_ocr))

    doc.close()

    total_chars = sum(len(p.text) for p in pages)
    if total_chars < 20:
        hint = " Install Tesseract OCR for scanned PDFs." if ocr_warnings else ""
        raise PDFProcessingError(
            f"No readable text could be extracted from this PDF.{hint}"
        )

    return pages, any_ocr, ocr_warnings


def classify_document(full_text: str, filename: str = "") -> tuple[str, float, bool]:
    """Classify PDF as 'policy', 'rejection_letter', or 'unknown' with confidence."""
    sample = (full_text[:12000] + " " + filename).lower()

    rejection_signals = [
        "repudiat", "reject", "denial", "declined", "claim is not payable",
        "unable to admit", "claim number", "claim no", "reason for rejection",
        "grievance redressal", "ombudsman", "disallowed", "non-payable",
    ]
    policy_signals = [
        "policy wording", "terms and conditions", "definitions", "exclusions",
        "waiting period", "sum insured", "schedule of benefits", "pre-existing",
        "coverage", "grace period", "endorsement", "clause", "sub-limit",
    ]

    rej_hits = sum(1 for kw in rejection_signals if kw in sample)
    pol_hits = sum(1 for kw in policy_signals if kw in sample)

    if rej_hits == 0 and pol_hits == 0:
        return "unknown", 0.35, True

    total = rej_hits + pol_hits
    if rej_hits > pol_hits:
        conf = round(min(0.98, 0.55 + (rej_hits - pol_hits) / max(total, 1) * 0.4), 2)
        return "rejection_letter", conf, conf < 0.7
    if pol_hits > rej_hits:
        conf = round(min(0.98, 0.55 + (pol_hits - rej_hits) / max(total, 1) * 0.4), 2)
        return "policy", conf, conf < 0.7

    return "unknown", 0.5, True


def extract_metadata(full_text: str) -> dict:
    """Extract common Indian insurance identifiers via regex heuristics."""
    meta: dict[str, str | list[str]] = {}

    policy_match = re.search(
        r"policy\s*(?:no\.?|number)\s*[:\-]?\s*([A-Z0-9/\-]{5,30})",
        full_text,
        re.IGNORECASE,
    )
    if policy_match:
        meta["policy_number"] = policy_match.group(1).strip()

    claim_match = re.search(
        r"claim\s*(?:no\.?|number|id)\s*[:\-]?\s*([A-Z0-9/\-]{5,30})",
        full_text,
        re.IGNORECASE,
    )
    if claim_match:
        meta["claim_number"] = claim_match.group(1).strip()

    date_match = re.search(
        r"(?:date\s*of\s*rejection|repudiation\s*date|dated)\s*[:\-]?\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
        full_text,
        re.IGNORECASE,
    )
    if date_match:
        meta["rejection_date"] = date_match.group(1).strip()

    reason_match = re.search(
        r"(?:reason\s*for\s*(?:rejection|repudiation|denial)|grounds\s*of\s*rejection)\s*[:\-]?\s*(.{15,350})",
        full_text,
        re.IGNORECASE,
    )
    if reason_match:
        meta["rejection_reason_snippet"] = " ".join(reason_match.group(1).split())

    return meta


def process_pdf(raw_bytes: bytes, filename: str, requested_type: str | None = None) -> ExtractionResult:
    """Full PDF extraction, OCR fallback, classification, and metadata extraction."""
    pages, ocr_used, ocr_warnings = extract_pdf_pages(raw_bytes)
    full_text = "\n\n".join(p.text for p in pages)

    detected_type, conf, needs_conf = classify_document(full_text, filename)
    if requested_type in ("policy", "rejection_letter", "supporting_doc"):
        doc_type = requested_type
        # Still flag if requested type strongly contradicts detected type
        if detected_type != "unknown" and detected_type != requested_type and conf >= 0.8:
            needs_conf = True
        else:
            needs_conf = False
    else:
        doc_type = detected_type

    metadata = extract_metadata(full_text)
    if ocr_warnings:
        metadata["ocr_warnings"] = ocr_warnings[:5]

    return ExtractionResult(
        pages=pages,
        page_count=len(pages),
        ocr_used=ocr_used,
        document_type=doc_type,
        classification_confidence=conf,
        needs_type_confirmation=needs_conf,
        extracted_metadata=metadata,
    )

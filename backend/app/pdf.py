"""Print-ready prescription PDF, generated locally with ReportLab.

No paid service and no network call — the PDF is rendered on approval and
written next to the case's media, with the relative path stored in
`cases.pdf_url`.

Gujarati: ReportLab's built-in Type1 fonts are Latin-1 only, so any Gujarati
text (patient names, advice typed in Gujarati) would silently render as black
boxes. `_register_unicode_font()` looks for a Noto Sans Gujarati / Devanagari
TTF in the usual system locations and registers it when present; otherwise we
fall back to Helvetica and transliterate nothing — non-Latin characters are
replaced by '?' rather than drawn as tofu, and `pdf_font_warning()` reports
which happened so the UI can tell the user to install the font.
"""
from __future__ import annotations

import logging
import os
from datetime import date
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

log = logging.getLogger(__name__)

UNICODE_FONT_NAME = "NotoIndic"

# Checked in order. Bundling a font would bloat the repo and the licences vary,
# so we use whatever the host already has.
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansGujarati-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/lohit-gujarati/Lohit-Gujarati.ttf",
    "/Library/Fonts/NotoSansGujarati-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Gujarati Sangam MN.ttc",
    "/System/Library/Fonts/Supplemental/Kohinoor Gujarati.ttc",
    os.path.join(os.path.dirname(__file__), "fonts", "NotoSansGujarati-Regular.ttf"),
]

_font_state: Optional[str] = None  # None = not probed yet


def _register_unicode_font() -> Optional[str]:
    """Return the registered font name, or None if no Indic font is available."""
    global _font_state
    if _font_state is not None:
        return _font_state or None
    for path in FONT_CANDIDATES:
        if not os.path.exists(path):
            continue
        try:
            # .ttc collections need an explicit face index.
            if path.endswith(".ttc"):
                pdfmetrics.registerFont(TTFont(UNICODE_FONT_NAME, path, subfontIndex=0))
            else:
                pdfmetrics.registerFont(TTFont(UNICODE_FONT_NAME, path))
            _font_state = UNICODE_FONT_NAME
            return UNICODE_FONT_NAME
        except Exception:
            log.warning("Could not register font %s", path, exc_info=True)
    _font_state = ""
    return None


def pdf_font_warning() -> Optional[str]:
    """Human-readable warning when Gujarati text will not render, else None."""
    if _register_unicode_font():
        return None
    return (
        "No Gujarati font found on the server — prescription PDFs will render "
        "non-Latin characters as '?'. Install Noto Sans Gujarati to fix."
    )


def _safe(text: Optional[str], font: Optional[str]) -> str:
    """Escape for Paragraph markup, and drop unrenderable glyphs on the fallback font."""
    value = (text or "").strip()
    if not value:
        return ""
    if font is None:
        # Helvetica is Latin-1; anything outside it draws as a black box.
        value = value.encode("latin-1", "replace").decode("latin-1")
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def prescription_pdf_path(media_dir: str, clinic_id: str, case_id: str) -> str:
    directory = os.path.join(media_dir, clinic_id, case_id)
    os.makedirs(directory, exist_ok=True)
    return os.path.join(directory, "prescription.pdf")


def render_prescription_pdf(
    *,
    path: str,
    clinic,
    patient,
    case,
    doctor,
    items: list,
    general_advice: Optional[str],
    next_visit_date: Optional[date] = None,
) -> str:
    """Write the prescription PDF to `path` and return it."""
    font = _register_unicode_font()
    base_font = font or "Helvetica"
    bold_font = font or "Helvetica-Bold"

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "body", parent=styles["Normal"], fontName=base_font, fontSize=9.5, leading=13
    )
    small = ParagraphStyle("small", parent=body, fontSize=8, textColor=colors.HexColor("#555555"))
    h_clinic = ParagraphStyle(
        "clinic", parent=body, fontName=bold_font, fontSize=16, leading=19
    )
    h_section = ParagraphStyle(
        "section", parent=body, fontName=bold_font, fontSize=10.5, spaceBefore=8, spaceAfter=3
    )

    doc = SimpleDocTemplate(
        path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=15 * mm, bottomMargin=18 * mm,
        title=f"Prescription {case.case_number or case.id}",
        author=getattr(clinic, "name", "") or "Clinic",
    )

    flow = []

    # --- Letterhead -------------------------------------------------------
    flow.append(Paragraph(_safe(clinic.name, font), h_clinic))
    contact = ", ".join(
        p for p in [
            _safe(clinic.address, font), _safe(clinic.city, font), _safe(clinic.pincode, font)
        ] if p
    )
    if contact:
        flow.append(Paragraph(contact, small))
    line2 = " | ".join(
        p for p in [
            f"Ph: {_safe(clinic.phone, font)}" if clinic.phone else "",
            f"Reg. No: {_safe(clinic.registration_no, font)}" if clinic.registration_no else "",
        ] if p
    )
    if line2:
        flow.append(Paragraph(line2, small))
    flow.append(Spacer(1, 5))
    flow.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#1f6f5c")))
    flow.append(Spacer(1, 7))

    # --- Patient / case block --------------------------------------------
    patient_name = _safe(f"{patient.first_name} {patient.last_name or ''}".strip(), font)
    age_sex = " / ".join(
        p for p in [
            f"{patient.age_years} yrs" if patient.age_years else "",
            (patient.gender or "").title(),
        ] if p
    )
    finalized = case.finalized_at.date() if case.finalized_at else date.today()
    meta = [
        [Paragraph(f"<b>Patient:</b> {patient_name}", body),
         Paragraph(f"<b>Case No:</b> {_safe(case.case_number or '—', font)}", body)],
        [Paragraph(f"<b>Age / Sex:</b> {_safe(age_sex or '—', font)}", body),
         Paragraph(f"<b>Date:</b> {finalized.strftime('%d %b %Y')}", body)],
        [Paragraph(f"<b>Patient ID:</b> {_safe(patient.patient_code, font)}", body),
         Paragraph(f"<b>Visit:</b> {'Follow-up' if case.case_type == 'followup' else 'New'}", body)],
    ]
    meta_table = Table(meta, colWidths=[95 * mm, 79 * mm])
    meta_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
    ]))
    flow.append(meta_table)
    flow.append(Spacer(1, 6))

    if case.chief_complaint_summary:
        flow.append(Paragraph("Chief complaint", h_section))
        flow.append(Paragraph(_safe(case.chief_complaint_summary, font), body))

    # --- Rx ---------------------------------------------------------------
    flow.append(Paragraph("Rx", h_section))
    if items:
        head = ["#", "Remedy", "Potency", "Dose / Form", "Frequency", "Duration"]
        rows = [[Paragraph(f"<b>{h}</b>", body) for h in head]]
        for i, item in enumerate(items, start=1):
            rows.append([
                Paragraph(str(i), body),
                Paragraph(_safe(item.remedy_name, font), body),
                Paragraph(_safe(item.potency, font) or "—", body),
                Paragraph(
                    _safe(" ".join(x for x in [item.dose_form or "", item.quantity or ""] if x), font)
                    or "—", body),
                Paragraph(_safe(item.frequency, font) or "—", body),
                Paragraph(_safe(item.duration, font) or "—", body),
            ])
        table = Table(rows, colWidths=[8 * mm, 48 * mm, 20 * mm, 34 * mm, 34 * mm, 30 * mm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef5f3")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        flow.append(table)
        notes = [i for i in items if i.instructions]
        if notes:
            flow.append(Spacer(1, 4))
            for item in notes:
                flow.append(Paragraph(
                    f"<b>{_safe(item.remedy_name, font)}:</b> {_safe(item.instructions, font)}",
                    small,
                ))
    else:
        flow.append(Paragraph("No remedy prescribed.", body))

    if general_advice:
        flow.append(Paragraph("General advice", h_section))
        flow.append(Paragraph(_safe(general_advice, font).replace("\n", "<br/>"), body))

    if next_visit_date:
        flow.append(Spacer(1, 8))
        flow.append(Paragraph(
            f"<b>Next visit:</b> {next_visit_date.strftime('%d %b %Y')}", body
        ))

    # --- Signature --------------------------------------------------------
    flow.append(Spacer(1, 20))
    sig_lines = [_safe(doctor.name, font) if doctor else ""]
    if doctor and doctor.qualification:
        sig_lines.append(_safe(doctor.qualification, font))
    if doctor and doctor.council_reg_no:
        sig_lines.append(f"Reg. No: {_safe(doctor.council_reg_no, font)}")
    sig = Table(
        [[Paragraph("<br/>".join(p for p in sig_lines if p), body)]],
        colWidths=[70 * mm], hAlign="RIGHT",
    )
    sig.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 0.6, colors.HexColor("#666666")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    flow.append(sig)

    def _footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(base_font, 7)
        canvas.setFillColor(colors.HexColor("#888888"))
        canvas.drawString(
            18 * mm, 10 * mm,
            "Computer-generated prescription. Homeopathic medicines are "
            "prescriber-specific; do not repeat without consulting the clinic.",
        )
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(flow, onFirstPage=_footer, onLaterPages=_footer)
    return path

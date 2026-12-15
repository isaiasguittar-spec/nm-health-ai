import io
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

BRAND_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo-full.png"


def _draw_pdf_brand_logo(c: canvas.Canvas, width: float, height: float) -> None:
    if BRAND_LOGO_PATH.exists():
        try:
            c.drawImage(
                str(BRAND_LOGO_PATH),
                width - 5.4 * cm,
                height - 1.95 * cm,
                width=3.8 * cm,
                height=0.88 * cm,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            pass

from app.core.config import settings
from app.core.security import generate_secure_token, record_audit, utc_now
from app.core.storage import storage
from app.models.domain import (
    Appointment,
    Clinic,
    Encounter,
    FollowUpPlan,
    Patient,
    Prescription,
    PrescriptionItem,
    SecureLink,
    User,
)
from app.schemas.api import EncounterFinalizeIn, PrescriptionCreateIn
from app.services.scheduling import get_primary_phone


def _render_exam_request_pdf(
    *,
    clinic: Clinic,
    doctor: User,
    patient: Patient,
    requested_exams: List[str],
    indication: Optional[str],
    follow_up: Optional[FollowUpPlan],
) -> bytes:
    """Generate a clean, printable A4 medical Exam Request (Solicitação de Exames / SADT) PDF."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Header
    c.setFillColor(colors.HexColor("#0B415D"))
    c.rect(0, height - 2.8 * cm, width, 2.8 * cm, fill=1, stroke=0)
    _draw_pdf_brand_logo(c, width, height)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(1.8 * cm, height - 1.3 * cm, clinic.name)
    c.setFont("Helvetica", 9.5)
    c.drawString(
        1.8 * cm,
        height - 2.0 * cm,
        f"{doctor.full_name}  •  {doctor.crm or ''}  •  {doctor.specialty or ''}",
    )

    y = height - 3.9 * cm
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 14)
    c.drawString(1.8 * cm, y, "Solicitação de Exames Complementares")
    y -= 0.7 * cm

    c.setFont("Helvetica", 10)
    c.setFillColor(colors.HexColor("#334155"))
    c.drawString(
        1.8 * cm,
        y,
        f"Paciente: {patient.full_name}   |   Nasc.: {patient.birth_date.strftime('%d/%m/%Y')}   |   Data: {datetime.now().strftime('%d/%m/%Y')}",
    )
    y -= 0.45 * cm
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.line(1.8 * cm, y, width - 1.8 * cm, y)
    y -= 0.9 * cm

    if indication:
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.roundRect(1.8 * cm, y - 0.9 * cm, width - 3.6 * cm, 1.45 * cm, 6, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F4C5C"))
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(2.2 * cm, y + 0.1 * cm, "Indicação Clínica / Hipótese:")
        c.setFillColor(colors.HexColor("#1E293B"))
        c.setFont("Helvetica", 9.5)
        c.drawString(2.2 * cm, y - 0.45 * cm, indication.strip()[:105])
        y -= 1.8 * cm

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(1.8 * cm, y, "Solicito a realização dos exames abaixo:")
    y -= 0.75 * cm

    for idx, exam_name in enumerate(requested_exams, start=1):
        if y < 4.5 * cm:
            c.showPage()
            y = height - 2.5 * cm
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.roundRect(1.8 * cm, y - 0.35 * cm, width - 3.6 * cm, 0.85 * cm, 4, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F4C5C"))
        c.setFont("Helvetica-Bold", 10)
        c.drawString(2.2 * cm, y, f"[  ]  {idx}. {exam_name[:95]}")
        y -= 1.05 * cm

    y -= 0.5 * cm
    if follow_up:
        c.setFillColor(colors.HexColor("#ECFEFF"))
        c.roundRect(1.8 * cm, y - 0.8 * cm, width - 3.6 * cm, 1.3 * cm, 6, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#155E75"))
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(
            2.2 * cm,
            y,
            f"Retorno previsto: {follow_up.target_date.strftime('%d/%m/%Y')} — envie os resultados pelo WhatsApp da clínica assim que ficarem prontos!",
        )

    # Signature line
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.line(5.5 * cm, 3.2 * cm, width - 5.5 * cm, 3.2 * cm)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(width / 2, 2.65 * cm, doctor.full_name)
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawCentredString(width / 2, 2.2 * cm, f"{doctor.crm or ''}  •  {doctor.specialty or ''}")
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(colors.HexColor("#64748B"))
    c.drawString(
        1.8 * cm,
        1.2 * cm,
        "Guia gerada no NM Health AI sob supervisão médica. Em produção, solicitações utilizam assinatura digital ICP-Brasil.",
    )
    c.showPage()
    c.save()
    return buffer.getvalue()


def _render_prescription_pdf(
    *,
    clinic: Clinic,
    doctor: User,
    patient: Patient,
    prescription: Prescription,
    items: List[PrescriptionItem],
    follow_up: Optional[FollowUpPlan],
) -> bytes:
    """Generate a clean, patient-friendly detailed prescription & care schedule PDF."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Header
    c.setFillColor(colors.HexColor("#0B415D"))
    c.rect(0, height - 2.8 * cm, width, 2.8 * cm, fill=1, stroke=0)
    _draw_pdf_brand_logo(c, width, height)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(1.8 * cm, height - 1.3 * cm, clinic.name)
    c.setFont("Helvetica", 9.5)
    c.drawString(1.8 * cm, height - 2.0 * cm, f"{doctor.full_name}  •  {doctor.crm or ''}  •  {doctor.specialty or ''}")

    y = height - 3.9 * cm
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 13)
    c.drawString(1.8 * cm, y, prescription.title)
    y -= 0.7 * cm

    c.setFont("Helvetica", 10)
    c.setFillColor(colors.HexColor("#334155"))
    c.drawString(1.8 * cm, y, f"Paciente: {patient.full_name}   |   Emissão: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    y -= 0.45 * cm
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.line(1.8 * cm, y, width - 1.8 * cm, y)
    y -= 0.9 * cm

    for idx, item in enumerate(items, start=1):
        if y < 5.0 * cm:
            c.showPage()
            y = height - 2.5 * cm

        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.roundRect(1.8 * cm, y - 2.1 * cm, width - 3.6 * cm, 2.6 * cm, 6, fill=1, stroke=0)

        c.setFillColor(colors.HexColor("#0F4C5C"))
        c.setFont("Helvetica-Bold", 11)
        c.drawString(2.2 * cm, y, f"{idx}. {item.medication_name} — {item.dosage} ({item.route})")

        c.setFillColor(colors.HexColor("#1E293B"))
        c.setFont("Helvetica", 9.5)
        duration_txt = f"  |  Duração: {item.duration_days} dias" if item.duration_days else "  |  Uso contínuo"
        c.drawString(2.2 * cm, y - 0.6 * cm, f"Como tomar: {item.frequency_text}{duration_txt}")
        c.drawString(
            2.2 * cm,
            y - 1.15 * cm,
            f"Horários sugeridos: {item.schedule_times_csv}   •   Refeição: {item.meal_relation}",
        )
        if item.friendly_instructions:
            c.setFillColor(colors.HexColor("#475569"))
            c.setFont("Helvetica-Oblique", 9)
            c.drawString(2.2 * cm, y - 1.7 * cm, f"Orientação: {item.friendly_instructions[:105]}")

        y -= 3.1 * cm

    if prescription.general_instructions:
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(1.8 * cm, y, "Orientações Gerais Aprovadas:")
        y -= 0.55 * cm
        c.setFont("Helvetica", 9.5)
        c.setFillColor(colors.HexColor("#334155"))
        for line in prescription.general_instructions.splitlines()[:5]:
            c.drawString(1.8 * cm, y, line[:105])
            y -= 0.45 * cm
        y -= 0.4 * cm

    if follow_up:
        c.setFillColor(colors.HexColor("#ECFEFF"))
        c.roundRect(1.8 * cm, y - 1.3 * cm, width - 3.6 * cm, 1.8 * cm, 6, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#155E75"))
        c.setFont("Helvetica-Bold", 10)
        c.drawString(
            2.2 * cm,
            y,
            f"Retorno Programado: previsto para {follow_up.target_date.strftime('%d/%m/%Y')}",
        )
        c.setFont("Helvetica", 9)
        exams_txt = follow_up.expected_exams_text or "Trazer exames recentes solicitados pelo médico."
        c.drawString(2.2 * cm, y - 0.65 * cm, f"Exames de controle: {exams_txt[:100]}")

    c.setFillColor(colors.HexColor("#64748B"))
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(
        1.8 * cm,
        1.5 * cm,
        "Plano terapêutico revisado pelo profissional. Em produção, receitas com validade em farmácia utilizam assinatura ICP-Brasil (Memed/Mevo).",
    )
    c.showPage()
    c.save()
    return buffer.getvalue()


def create_detailed_prescription(
    db: Session,
    *,
    clinic: Clinic,
    doctor: User,
    patient: Patient,
    payload: PrescriptionCreateIn,
    uploaded_pdf_bytes: Optional[bytes] = None,
) -> Tuple[Prescription, Optional[FollowUpPlan], str]:
    """Create Encounter + Prescription + Items + FollowUpPlan + SecureLink (valid 14 days)."""
    encounter = Encounter(
        clinic_id=clinic.id,
        appointment_id=payload.appointment_id,
        doctor_id=doctor.id,
        patient_id=patient.id,
        chief_complaint=payload.chief_complaint,
        clinical_notes=payload.clinical_notes,
        patient_orientations=payload.general_instructions,
        status="finalized",
    )
    db.add(encounter)
    db.flush()

    if payload.appointment_id:
        appt = db.get(Appointment, payload.appointment_id)
        if appt and appt.clinic_id == clinic.id:
            appt.status = "completed"

    prescription = Prescription(
        clinic_id=clinic.id,
        encounter_id=encounter.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        title=payload.title,
        external_provider=payload.external_provider,
        external_prescription_id=payload.external_prescription_id,
        general_instructions=payload.general_instructions,
    )
    db.add(prescription)
    db.flush()

    orm_items: List[PrescriptionItem] = []
    for item_in in payload.items:
        item = PrescriptionItem(
            clinic_id=clinic.id,
            prescription_id=prescription.id,
            medication_name=item_in.medication_name,
            dosage=item_in.dosage,
            route=item_in.route,
            frequency_text=item_in.frequency_text,
            schedule_times_csv=", ".join(item_in.schedule_times) if item_in.schedule_times else "08:00",
            meal_relation=item_in.meal_relation,
            duration_days=item_in.duration_days,
            friendly_instructions=item_in.friendly_instructions,
        )
        db.add(item)
        orm_items.append(item)

    follow_up: Optional[FollowUpPlan] = None
    if payload.follow_up_days and payload.follow_up_days > 0:
        follow_up = FollowUpPlan(
            clinic_id=clinic.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            origin_encounter_id=encounter.id,
            target_date=date.today() + timedelta(days=payload.follow_up_days),
            notify_days_before=10,
            expected_exams_text=payload.follow_up_exams_text,
            status="scheduled_wait",
        )
        db.add(follow_up)

    db.flush()

    pdf_bytes = uploaded_pdf_bytes or _render_prescription_pdf(
        clinic=clinic,
        doctor=doctor,
        patient=patient,
        prescription=prescription,
        items=orm_items,
        follow_up=follow_up,
    )
    storage_key, _, _ = storage.save_bytes(
        clinic_id=clinic.id,
        patient_id=patient.id,
        doc_id=f"rx_{prescription.id}",
        extension="pdf",
        content=pdf_bytes,
        mime_type="application/pdf",
    )
    prescription.pdf_storage_key = storage_key

    raw_token, token_hash = generate_secure_token()
    secure_link = SecureLink(
        clinic_id=clinic.id,
        patient_id=patient.id,
        resource_type="prescription_pack",
        resource_id=prescription.id,
        token_hash=token_hash,
        expires_at=utc_now() + timedelta(days=14),
    )
    db.add(secure_link)

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="user",
        actor_id=doctor.id,
        action="issue_prescription",
        resource_type="prescription",
        resource_id=prescription.id,
    )
    db.flush()

    link_url = f"{settings.frontend_base_url.rstrip('/')}/p/{raw_token}"
    return prescription, follow_up, link_url


def finalize_encounter_workflow(
    db: Session,
    *,
    clinic: Clinic,
    doctor: User,
    patient: Patient,
    encounter: Encounter,
    payload: EncounterFinalizeIn,
) -> Tuple[Encounter, Optional[Prescription], Optional[FollowUpPlan], Optional[str]]:
    """Finalize an in-progress consultation: notes, exam request PDF, optional prescription PDF, follow-up & 2FA link."""
    cleaned_exams = [e.strip() for e in payload.requested_exams if e and e.strip()]

    if payload.appointment_id and not encounter.appointment_id:
        encounter.appointment_id = payload.appointment_id
    encounter.chief_complaint = payload.chief_complaint or encounter.chief_complaint
    encounter.clinical_notes = payload.clinical_notes
    encounter.assessment_plan = payload.assessment_plan
    encounter.patient_orientations = payload.patient_orientations
    encounter.requested_exams_json = json.dumps(cleaned_exams, ensure_ascii=False) if cleaned_exams else None
    encounter.exam_request_indication = payload.exam_request_indication
    encounter.status = "finalized"
    encounter.finished_at = utc_now()

    if encounter.appointment_id:
        appt = db.get(Appointment, encounter.appointment_id)
        if appt and appt.clinic_id == clinic.id:
            appt.status = "completed"

    follow_up: Optional[FollowUpPlan] = None
    if payload.follow_up_days and payload.follow_up_days > 0:
        exams_summary = payload.follow_up_exams_text or (", ".join(cleaned_exams) if cleaned_exams else None)
        follow_up = FollowUpPlan(
            clinic_id=clinic.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            origin_encounter_id=encounter.id,
            target_date=date.today() + timedelta(days=payload.follow_up_days),
            notify_days_before=10,
            expected_exams_text=exams_summary,
            status="scheduled_wait",
        )
        db.add(follow_up)

    db.flush()

    if cleaned_exams:
        exam_pdf = _render_exam_request_pdf(
            clinic=clinic,
            doctor=doctor,
            patient=patient,
            requested_exams=cleaned_exams,
            indication=payload.exam_request_indication or payload.assessment_plan or payload.chief_complaint,
            follow_up=follow_up,
        )
        exam_key, _, _ = storage.save_bytes(
            clinic_id=clinic.id,
            patient_id=patient.id,
            doc_id=f"exam_req_{encounter.id}",
            extension="pdf",
            content=exam_pdf,
            mime_type="application/pdf",
        )
        encounter.exam_request_pdf_storage_key = exam_key

    prescription: Optional[Prescription] = None
    if payload.prescription_items:
        prescription = Prescription(
            clinic_id=clinic.id,
            encounter_id=encounter.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            title=payload.prescription_title or "Prescrição e Plano Terapêutico",
            external_provider=payload.external_provider,
            external_prescription_id=payload.external_prescription_id,
            general_instructions=payload.patient_orientations,
        )
        db.add(prescription)
        db.flush()

        orm_items: List[PrescriptionItem] = []
        for item_in in payload.prescription_items:
            item = PrescriptionItem(
                clinic_id=clinic.id,
                prescription_id=prescription.id,
                medication_name=item_in.medication_name,
                dosage=item_in.dosage,
                route=item_in.route,
                frequency_text=item_in.frequency_text,
                schedule_times_csv=", ".join(item_in.schedule_times) if item_in.schedule_times else "08:00",
                meal_relation=item_in.meal_relation,
                duration_days=item_in.duration_days,
                friendly_instructions=item_in.friendly_instructions,
            )
            db.add(item)
            orm_items.append(item)

        db.flush()
        rx_pdf = _render_prescription_pdf(
            clinic=clinic,
            doctor=doctor,
            patient=patient,
            prescription=prescription,
            items=orm_items,
            follow_up=follow_up,
        )
        rx_key, _, _ = storage.save_bytes(
            clinic_id=clinic.id,
            patient_id=patient.id,
            doc_id=f"rx_{prescription.id}",
            extension="pdf",
            content=rx_pdf,
            mime_type="application/pdf",
        )
        prescription.pdf_storage_key = rx_key

    link_url: Optional[str] = None
    if prescription or cleaned_exams or payload.patient_orientations:
        raw_token, token_hash = generate_secure_token()
        secure_link = SecureLink(
            clinic_id=clinic.id,
            patient_id=patient.id,
            resource_type="prescription_pack" if prescription else "encounter_pack",
            resource_id=prescription.id if prescription else encounter.id,
            token_hash=token_hash,
            expires_at=utc_now() + timedelta(days=14),
        )
        db.add(secure_link)
        link_url = f"{settings.frontend_base_url.rstrip('/')}/p/{raw_token}"

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="user",
        actor_id=doctor.id,
        action="finalize_encounter",
        resource_type="encounter",
        resource_id=encounter.id,
    )
    db.flush()
    return encounter, prescription, follow_up, link_url


def get_patient_phone_or_fallback(db: Session, patient_id: str) -> Optional[str]:
    return get_primary_phone(db, patient_id)

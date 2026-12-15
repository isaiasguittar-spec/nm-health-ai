import json
from datetime import timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthContext,
    check_patient_access,
    require_clinic_member,
    require_doctor,
)
from app.core.database import get_db
from app.core.security import record_audit, utc_now
from app.core.storage import storage
from app.models.domain import Appointment, Encounter, Patient, Prescription, User
from app.schemas.api import EncounterFinalizeIn, EncounterOut, EncounterStartIn
from app.services.prescription_service import (
    finalize_encounter_workflow,
    get_patient_phone_or_fallback,
)
from app.services.whatsapp_engine import save_outbound_message

router = APIRouter(prefix="/api/encounters", tags=["Atendimento Clínico"])


def build_encounter_out(
    db: Session,
    enc: Encounter,
    *,
    secure_link_url: Optional[str] = None,
) -> EncounterOut:
    doctor = db.get(User, enc.doctor_id)
    rx = db.scalar(select(Prescription).where(Prescription.encounter_id == enc.id).limit(1))
    exams: list[str] = []
    if enc.requested_exams_json:
        try:
            parsed = json.loads(enc.requested_exams_json)
            if isinstance(parsed, list):
                exams = [str(x) for x in parsed]
        except Exception:
            exams = []

    duration_min: Optional[int] = None
    if enc.started_at and enc.finished_at:
        s_at = enc.started_at if enc.started_at.tzinfo else enc.started_at.replace(tzinfo=timezone.utc)
        f_at = enc.finished_at if enc.finished_at.tzinfo else enc.finished_at.replace(tzinfo=timezone.utc)
        duration_min = max(1, int((f_at - s_at).total_seconds() // 60))

    return EncounterOut(
        id=enc.id,
        patient_id=enc.patient_id,
        appointment_id=enc.appointment_id,
        doctor_id=enc.doctor_id,
        doctor_name=doctor.full_name if doctor else "Médico",
        doctor_crm=(doctor.crm or "") if doctor else "",
        chief_complaint=enc.chief_complaint,
        clinical_notes=enc.clinical_notes,
        assessment_plan=enc.assessment_plan,
        patient_orientations=enc.patient_orientations,
        requested_exams=exams,
        exam_request_indication=enc.exam_request_indication,
        exam_request_pdf_url=f"/api/encounters/{enc.id}/exam-request-pdf" if enc.exam_request_pdf_storage_key else None,
        prescription_id=rx.id if rx else None,
        prescription_pdf_url=f"/api/prescriptions/{rx.id}/pdf" if (rx and rx.pdf_storage_key) else None,
        secure_link_url=secure_link_url,
        status=enc.status,
        started_at=enc.started_at,
        finished_at=enc.finished_at,
        duration_minutes=duration_min,
        created_at=enc.created_at,
    )


@router.post("/start", response_model=EncounterOut)
def start_encounter(
    payload: EncounterStartIn,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    """Start (or resume) an in-progress medical consultation for a patient."""
    check_patient_access(db, auth, payload.patient_id)
    patient = db.get(Patient, payload.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Paciente não encontrado.")

    existing = db.scalar(
        select(Encounter)
        .where(
            Encounter.clinic_id == auth.clinic.id,
            Encounter.patient_id == patient.id,
            Encounter.doctor_id == auth.doctor.id,
            Encounter.status == "in_progress",
        )
        .order_by(Encounter.started_at.desc())
        .limit(1)
    )
    if existing:
        if payload.appointment_id and not existing.appointment_id:
            existing.appointment_id = payload.appointment_id
            db.commit()
        return build_encounter_out(db, existing)

    target_appt_id = payload.appointment_id
    if target_appt_id:
        appt = db.get(Appointment, target_appt_id)
        if not appt or appt.clinic_id != auth.clinic.id or appt.patient_id != patient.id:
            target_appt_id = None
        elif appt.status in ("scheduled", "confirmed"):
            appt.status = "checked_in"
    else:
        # Auto-link next active appointment for this patient if one exists
        active_appt = db.scalar(
            select(Appointment)
            .where(
                Appointment.clinic_id == auth.clinic.id,
                Appointment.patient_id == patient.id,
                Appointment.status.in_(["checked_in", "confirmed", "scheduled"]),
            )
            .order_by(Appointment.starts_at.asc())
            .limit(1)
        )
        if active_appt:
            target_appt_id = active_appt.id
            if active_appt.status in ("scheduled", "confirmed"):
                active_appt.status = "checked_in"

    enc = Encounter(
        clinic_id=auth.clinic.id,
        appointment_id=target_appt_id,
        doctor_id=auth.doctor.id,
        patient_id=patient.id,
        chief_complaint=payload.chief_complaint,
        status="in_progress",
        started_at=utc_now(),
    )
    db.add(enc)
    db.flush()

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="start_encounter",
        resource_type="encounter",
        resource_id=enc.id,
    )
    db.commit()
    return build_encounter_out(db, enc)


@router.post("/{encounter_id}/finalize", response_model=EncounterOut)
def finalize_encounter(
    encounter_id: str,
    payload: EncounterFinalizeIn,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    """Finalize consultation: save SOAP evolution, issue prescription/exam request PDFs, follow-up & WhatsApp link."""
    enc = db.get(Encounter, encounter_id)
    if not enc or enc.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Atendimento não encontrado.")
    check_patient_access(db, auth, enc.patient_id)
    patient = db.get(Patient, enc.patient_id)
    assert patient is not None

    enc, rx, follow_up, secure_link_url = finalize_encounter_workflow(
        db,
        clinic=auth.clinic,
        doctor=auth.doctor,
        patient=patient,
        encounter=enc,
        payload=payload,
    )

    if payload.send_whatsapp_link and secure_link_url:
        phone = get_patient_phone_or_fallback(db, patient.id)
        if phone:
            parts: list[str] = []
            if rx:
                parts.append("receita detalhada")
            if payload.requested_exams:
                parts.append("pedido de exames")
            if payload.patient_orientations:
                parts.append("orientações da consulta")
            docs_label = ", ".join(parts) if parts else "documentos da consulta"

            fu_text = (
                f"\nRetorno previsto para {follow_up.target_date.strftime('%d/%m/%Y')} — enviaremos lembrete automático antes da data."
                if follow_up
                else ""
            )
            save_outbound_message(
                db,
                clinic_id=auth.clinic.id,
                phone_e164=phone,
                patient_id=patient.id,
                message_type="template",
                body_text=(
                    f"Resumo Pós-Consulta — {auth.clinic.name}\n\n"
                    f"O(a) {auth.doctor.full_name} finalizou o atendimento de {patient.full_name} e liberou: {docs_label}.\n\n"
                    f"Por privacidade (LGPD), acesse pelo link protegido abaixo informando a data de nascimento do paciente:\n"
                    f"{secure_link_url}{fu_text}"
                ),
            )

    db.commit()
    return build_encounter_out(db, enc, secure_link_url=secure_link_url)


@router.delete("/{encounter_id}")
def cancel_in_progress_encounter(
    encounter_id: str,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    enc = db.get(Encounter, encounter_id)
    if not enc or enc.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Atendimento não encontrado.")
    check_patient_access(db, auth, enc.patient_id)
    if enc.status != "in_progress":
        raise HTTPException(status_code=400, detail="Apenas atendimentos em andamento podem ser descartados.")
    db.delete(enc)
    db.commit()
    return {"cancelled": True}


@router.get("/{encounter_id}/exam-request-pdf")
def download_exam_request_pdf(
    encounter_id: str,
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    enc = db.get(Encounter, encounter_id)
    if not enc or enc.clinic_id != auth.clinic.id or not enc.exam_request_pdf_storage_key:
        raise HTTPException(status_code=404, detail="PDF do pedido de exames não encontrado.")
    check_patient_access(db, auth, enc.patient_id)

    pdf_bytes = storage.read_bytes(enc.exam_request_pdf_storage_key)
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="download_exam_request_pdf",
        resource_type="encounter",
        resource_id=enc.id,
    )
    db.commit()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="pedido_exames_{enc.id[:8]}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )

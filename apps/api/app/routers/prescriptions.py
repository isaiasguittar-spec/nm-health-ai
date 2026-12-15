from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, check_patient_access, require_doctor
from app.core.database import get_db
from app.core.security import record_audit
from app.core.storage import storage
from app.models.domain import Patient, Prescription, PrescriptionItem
from app.schemas.api import PrescriptionCreateIn, PrescriptionItemOut, PrescriptionOut
from app.services.prescription_service import (
    create_detailed_prescription,
    get_patient_phone_or_fallback,
)
from app.services.whatsapp_engine import save_outbound_message

router = APIRouter(prefix="/api/prescriptions", tags=["Prescrição Detalhada"])


@router.post("", response_model=PrescriptionOut)
def issue_prescription(
    payload: PrescriptionCreateIn,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    check_patient_access(db, auth, payload.patient_id)
    patient = db.get(Patient, payload.patient_id)
    assert patient is not None

    rx, follow_up, secure_link_url = create_detailed_prescription(
        db,
        clinic=auth.clinic,
        doctor=auth.doctor,
        patient=patient,
        payload=payload,
    )

    if payload.send_whatsapp_link:
        phone = get_patient_phone_or_fallback(db, patient.id)
        if phone:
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
                    f"Orientações e Prescrição Detalhada — {auth.clinic.name}\n\n"
                    f"O(a) {auth.doctor.full_name} liberou o plano de horários e orientações de {patient.full_name}.\n\n"
                    f"Por privacidade (LGPD), acesse pelo link protegido abaixo informando a data de nascimento do paciente:\n"
                    f"{secure_link_url}{fu_text}"
                ),
            )

    db.commit()

    items = db.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)).all()
    return PrescriptionOut(
        id=rx.id,
        encounter_id=rx.encounter_id,
        patient_id=rx.patient_id,
        doctor_name=auth.doctor.full_name,
        doctor_crm=auth.doctor.crm or "",
        title=rx.title,
        external_provider=rx.external_provider,
        external_prescription_id=rx.external_prescription_id,
        general_instructions=rx.general_instructions,
        approved_at=rx.approved_at,
        items=[
            PrescriptionItemOut(
                id=it.id,
                medication_name=it.medication_name,
                dosage=it.dosage,
                route=it.route,
                frequency_text=it.frequency_text,
                schedule_times=[t.strip() for t in it.schedule_times_csv.split(",") if t.strip()],
                meal_relation=it.meal_relation,
                duration_days=it.duration_days,
                friendly_instructions=it.friendly_instructions,
            )
            for it in items
        ],
        secure_link_url=secure_link_url,
        pdf_url=f"/api/prescriptions/{rx.id}/pdf" if rx.pdf_storage_key else None,
    )


@router.get("/{prescription_id}/pdf")
def download_prescription_pdf(
    prescription_id: str,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    rx = db.get(Prescription, prescription_id)
    if not rx or rx.clinic_id != auth.clinic.id or not rx.pdf_storage_key:
        raise HTTPException(status_code=404, detail="PDF da prescrição não encontrado.")
    check_patient_access(db, auth, rx.patient_id)

    pdf_bytes = storage.read_bytes(rx.pdf_storage_key)
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="download_prescription_pdf",
        resource_type="prescription",
        resource_id=rx.id,
    )
    db.commit()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="prescricao_{rx.id[:8]}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )

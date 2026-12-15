import json
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_token, record_audit, utc_now
from app.core.storage import storage
from app.models.domain import (
    Clinic,
    Encounter,
    FollowUpPlan,
    Patient,
    Prescription,
    PrescriptionItem,
    SecureLink,
    User,
)
from app.schemas.api import (
    FollowUpOut,
    PrescriptionItemOut,
    PrescriptionOut,
    SecureLinkMetaOut,
    SecureLinkPayloadOut,
    SecureLinkVerifyIn,
)

router = APIRouter(prefix="/api/public/links", tags=["Link Seguro do Paciente"])


def _parse_birth_date(raw: str) -> date | None:
    cleaned = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _load_valid_link(db: Session, token: str) -> SecureLink:
    link = db.scalar(select(SecureLink).where(SecureLink.token_hash == hash_token(token)))
    if not link or link.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Link inválido ou revogado.")
    exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    if exp < utc_now():
        raise HTTPException(status_code=410, detail="Este link seguro expirou. Solicite um novo à clínica.")
    return link


def _resolve_link_targets(db: Session, link: SecureLink) -> tuple[Optional[Prescription], Optional[Encounter]]:
    if link.resource_type == "encounter_pack":
        enc = db.get(Encounter, link.resource_id)
        rx = (
            db.scalar(select(Prescription).where(Prescription.encounter_id == enc.id).limit(1))
            if enc
            else None
        )
        return rx, enc
    rx = db.get(Prescription, link.resource_id)
    enc = db.get(Encounter, rx.encounter_id) if rx else None
    return rx, enc


def _parse_exams_list(enc: Optional[Encounter]) -> list[str]:
    if not enc or not enc.requested_exams_json:
        return []
    try:
        parsed = json.loads(enc.requested_exams_json)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


@router.get("/{token}", response_model=SecureLinkMetaOut)
def get_link_meta(token: str, db: Session = Depends(get_db)):
    link = _load_valid_link(db, token)
    clinic = db.get(Clinic, link.clinic_id)
    patient = db.get(Patient, link.patient_id)
    rx, enc = _resolve_link_targets(db, link)
    doc_id = rx.doctor_id if rx else (enc.doctor_id if enc else None)
    doctor = db.get(User, doc_id) if doc_id else None

    return SecureLinkMetaOut(
        valid=True,
        clinic_name=clinic.name if clinic else "Clínica",
        doctor_name=doctor.full_name if doctor else "Médico",
        patient_first_name=(patient.full_name.split()[0] if patient else "Paciente"),
        expires_at=link.expires_at,
        locked=link.failed_attempts >= link.max_failed_attempts,
    )


@router.post("/{token}/verify", response_model=SecureLinkPayloadOut)
def verify_and_unlock_link(
    token: str,
    payload: SecureLinkVerifyIn,
    request: Request,
    db: Session = Depends(get_db),
):
    link = _load_valid_link(db, token)
    if link.failed_attempts >= link.max_failed_attempts:
        raise HTTPException(status_code=423, detail="Link bloqueado após excesso de tentativas. Solicite novo acesso.")

    patient = db.get(Patient, link.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Paciente não encontrado.")

    provided_date = _parse_birth_date(payload.birth_date)
    if not provided_date or provided_date != patient.birth_date:
        link.failed_attempts += 1
        db.commit()
        remaining = max(0, link.max_failed_attempts - link.failed_attempts)
        raise HTTPException(
            status_code=403,
            detail=f"Data de nascimento não confere. Tentativas restantes: {remaining}.",
        )

    rx, enc = _resolve_link_targets(db, link)
    if not rx and not enc:
        raise HTTPException(status_code=404, detail="Documentos da consulta não encontrados.")

    clinic = db.get(Clinic, link.clinic_id)
    doc_id = rx.doctor_id if rx else (enc.doctor_id if enc else None)
    doctor = db.get(User, doc_id) if doc_id else None

    rx_out: Optional[PrescriptionOut] = None
    if rx:
        items = db.scalars(select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)).all()
        rx_out = PrescriptionOut(
            id=rx.id,
            encounter_id=rx.encounter_id,
            patient_id=rx.patient_id,
            doctor_name=doctor.full_name if doctor else "Médico",
            doctor_crm=(doctor.crm or "") if doctor else "",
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
        )

    next_fu = db.scalar(
        select(FollowUpPlan)
        .where(FollowUpPlan.clinic_id == link.clinic_id, FollowUpPlan.patient_id == patient.id)
        .order_by(FollowUpPlan.target_date.desc())
        .limit(1)
    )

    link.last_accessed_at = utc_now()
    record_audit(
        db,
        clinic_id=link.clinic_id,
        actor_type="patient",
        actor_id=patient.id,
        action="unlock_secure_prescription_link",
        resource_type="prescription" if rx else "encounter",
        resource_id=rx.id if rx else (enc.id if enc else link.resource_id),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    bd_iso = patient.birth_date.isoformat()
    requested_exams = _parse_exams_list(enc)

    return SecureLinkPayloadOut(
        clinic_name=clinic.name if clinic else "Clínica",
        doctor_name=doctor.full_name if doctor else "Médico",
        doctor_crm=(doctor.crm or "") if doctor else "",
        patient_name=patient.full_name,
        prescription=rx_out,
        patient_orientations=(
            (enc.patient_orientations if enc and enc.patient_orientations else None)
            or (rx.general_instructions if rx else None)
        ),
        requested_exams=requested_exams,
        exam_request_indication=enc.exam_request_indication if enc else None,
        next_follow_up=(
            FollowUpOut(
                id=next_fu.id,
                patient_id=next_fu.patient_id,
                patient_name=patient.full_name,
                target_date=next_fu.target_date,
                notify_days_before=next_fu.notify_days_before,
                expected_exams_text=next_fu.expected_exams_text,
                status=next_fu.status,
                notified_at=next_fu.notified_at,
            )
            if next_fu
            else None
        ),
        pdf_download_url=(
            f"/api/public/links/{token}/pdf?birth_date={bd_iso}" if (rx and rx.pdf_storage_key) else None
        ),
        exam_request_pdf_url=(
            f"/api/public/links/{token}/exam-request-pdf?birth_date={bd_iso}"
            if (enc and enc.exam_request_pdf_storage_key)
            else None
        ),
    )


@router.get("/{token}/pdf")
def download_public_prescription_pdf(token: str, birth_date: str, db: Session = Depends(get_db)):
    link = _load_valid_link(db, token)
    patient = db.get(Patient, link.patient_id)
    provided = _parse_birth_date(birth_date)
    if not patient or not provided or provided != patient.birth_date:
        raise HTTPException(status_code=403, detail="Acesso não autorizado.")
    rx, _ = _resolve_link_targets(db, link)
    if not rx or not rx.pdf_storage_key:
        raise HTTPException(status_code=404, detail="PDF não disponível.")

    pdf_bytes = storage.read_bytes(rx.pdf_storage_key)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="plano_terapeutico_{rx.id[:8]}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/{token}/exam-request-pdf")
def download_public_exam_request_pdf(token: str, birth_date: str, db: Session = Depends(get_db)):
    link = _load_valid_link(db, token)
    patient = db.get(Patient, link.patient_id)
    provided = _parse_birth_date(birth_date)
    if not patient or not provided or provided != patient.birth_date:
        raise HTTPException(status_code=403, detail="Acesso não autorizado.")
    _, enc = _resolve_link_targets(db, link)
    if not enc or not enc.exam_request_pdf_storage_key:
        raise HTTPException(status_code=404, detail="Pedido de exames em PDF não disponível.")

    pdf_bytes = storage.read_bytes(enc.exam_request_pdf_storage_key)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="pedido_exames_{enc.id[:8]}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )

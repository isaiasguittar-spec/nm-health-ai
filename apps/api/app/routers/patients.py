from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthContext,
    check_patient_access,
    get_auth_context,
    require_clinic_member,
    require_doctor,
)
from app.core.database import get_db
from app.core.security import hmac_lookup_hash, record_audit, utc_now
from app.core.storage import storage
from app.models.domain import (
    Appointment,
    Encounter,
    ExamResult,
    FollowUpPlan,
    Patient,
    PatientConsent,
    PatientContact,
    PatientDocument,
    PatientVitalLog,
    Prescription,
    PrescriptionItem,
    User,
)
from app.routers.encounters import build_encounter_out
from app.schemas.api import (
    AppointmentOut,
    DocumentOut,
    ExamDeltaOut,
    ExamResultOut,
    ExamUpdateIn,
    FollowUpOut,
    PatientChartOut,
    PatientContactOut,
    PatientCreateIn,
    PatientSummaryOut,
    PatientUpdateIn,
    PreConsultBriefingOut,
    PrescriptionItemOut,
    PrescriptionOut,
    VitalLogOut,
    VitalSummaryOut,
)
from app.services.exam_parser import parse_document_bytes
from app.services.export_service import build_patient_export_zip
from app.services.scheduling import find_next_active_appointment, get_primary_phone

router = APIRouter(prefix="/api", tags=["Pacientes e Exames"])


def _mask_cpf(raw_cpf: str | None) -> str:
    digits = "".join(ch for ch in (raw_cpf or "") if ch.isdigit())
    if len(digits) == 11:
        return f"***.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return "***.***.***-**"


def _normalize_phone_e164(raw_phone: str) -> str:
    digits = "".join(ch for ch in raw_phone if ch.isdigit())
    if not digits.startswith("55") and len(digits) in (10, 11):
        digits = "55" + digits
    return f"+{digits}"


def _build_patient_summary(db: Session, clinic_id: str, patient: Patient) -> PatientSummaryOut:
    contacts = db.scalars(
        select(PatientContact).where(
            PatientContact.clinic_id == clinic_id,
            PatientContact.patient_id == patient.id,
        )
    ).all()
    doc_count = (
        db.scalar(
            select(func.count(PatientDocument.id)).where(
                PatientDocument.clinic_id == clinic_id,
                PatientDocument.patient_id == patient.id,
            )
        )
        or 0
    )
    unrev_count = (
        db.scalar(
            select(func.count(ExamResult.id)).where(
                ExamResult.clinic_id == clinic_id,
                ExamResult.patient_id == patient.id,
                ExamResult.reviewed_at.is_(None),
            )
        )
        or 0
    )
    next_appt = find_next_active_appointment(db, clinic_id, patient.id)
    primary_doc = db.get(User, patient.primary_doctor_id) if patient.primary_doctor_id else None
    return PatientSummaryOut(
        id=patient.id,
        full_name=patient.full_name,
        birth_date=patient.birth_date,
        sex=patient.sex,
        cpf_masked=patient.cpf_masked,
        primary_doctor_id=patient.primary_doctor_id,
        primary_doctor_name=primary_doc.full_name if primary_doc else None,
        allergies_text=patient.allergies_text,
        chronic_conditions_text=patient.chronic_conditions_text,
        primary_phone=contacts[0].phone_e164 if contacts else None,
        contacts=[
            PatientContactOut(
                id=c.id,
                phone_e164=c.phone_e164,
                contact_label=c.contact_label,
                relationship_type=c.relationship_type,
                whatsapp_opt_in=c.whatsapp_opt_in,
            )
            for c in contacts
        ],
        documents_count=doc_count,
        unreviewed_exams_count=unrev_count,
        next_appointment_at=next_appt.starts_at if next_appt else None,
    )


def _exam_to_out(e: ExamResult) -> ExamResultOut:
    return ExamResultOut(
        id=e.id,
        document_id=e.document_id,
        exam_date=e.exam_date,
        lab_name=e.lab_name,
        analyte_raw_name=e.analyte_raw_name,
        analyte_canonical_code=e.analyte_canonical_code,
        value_numeric=e.value_numeric,
        value_text=e.value_text,
        unit=e.unit,
        ref_raw_text=e.ref_raw_text,
        flag=e.flag,
        source_page=e.source_page,
        confidence_score=e.confidence_score,
        reviewed=e.reviewed_at is not None,
        reviewed_at=e.reviewed_at,
    )


@router.get("/patients", response_model=List[PatientSummaryOut])
def list_patients(
    doctor_id: Optional[str] = None,
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    stmt = select(Patient).where(Patient.clinic_id == auth.clinic.id)
    effective_doctor_id = auth.user.id if auth.is_restricted_doctor else doctor_id
    if effective_doctor_id:
        appt_patient_ids = select(Appointment.patient_id).where(
            Appointment.clinic_id == auth.clinic.id,
            Appointment.doctor_id == effective_doctor_id,
        )
        stmt = stmt.where(
            or_(
                Patient.primary_doctor_id == effective_doctor_id,
                Patient.id.in_(appt_patient_ids),
            )
        )
    patients = db.scalars(stmt.order_by(Patient.full_name.asc())).all()
    return [_build_patient_summary(db, auth.clinic.id, p) for p in patients]


@router.post("/patients", response_model=PatientSummaryOut)
def create_patient(
    payload: PatientCreateIn,
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    target_doctor_id = (
        auth.user.id
        if auth.is_restricted_doctor
        else (payload.primary_doctor_id or (auth.user.id if auth.is_doctor else auth.doctor.id))
    )
    if target_doctor_id:
        doc_check = db.get(User, target_doctor_id)
        if not doc_check or doc_check.clinic_id != auth.clinic.id:
            raise HTTPException(status_code=400, detail="MÃ©dico responsÃ¡vel invÃ¡lido para esta clÃ­nica.")

    patient = Patient(
        clinic_id=auth.clinic.id,
        primary_doctor_id=target_doctor_id,
        full_name=payload.full_name.strip(),
        birth_date=payload.birth_date,
        sex=payload.sex,
        cpf_masked=_mask_cpf(payload.cpf),
        cpf_hash=hmac_lookup_hash(payload.cpf) if payload.cpf else None,
        allergies_text=payload.allergies_text,
        chronic_conditions_text=payload.chronic_conditions_text,
    )
    db.add(patient)
    db.flush()

    phone = _normalize_phone_e164(payload.phone_e164)
    db.add(
        PatientContact(
            clinic_id=auth.clinic.id,
            patient_id=patient.id,
            phone_e164=phone,
            contact_label=payload.contact_label,
            relationship_type=payload.relationship_type,
            whatsapp_opt_in=True,
        )
    )
    db.add(
        PatientConsent(
            clinic_id=auth.clinic.id,
            patient_id=patient.id,
            consent_type="whatsapp_communication",
            granted=True,
            version="1.0",
            channel="portal",
        )
    )
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="create_patient",
        resource_type="patient",
        resource_id=patient.id,
    )
    db.commit()
    return _build_patient_summary(db, auth.clinic.id, patient)


@router.patch("/patients/{patient_id}", response_model=PatientSummaryOut)
def update_patient(
    patient_id: str,
    payload: PatientUpdateIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    check_patient_access(db, auth, patient_id)
    patient = db.get(Patient, patient_id)
    assert patient is not None

    if payload.full_name:
        patient.full_name = payload.full_name.strip()
    if payload.allergies_text is not None:
        patient.allergies_text = payload.allergies_text
    if payload.chronic_conditions_text is not None:
        patient.chronic_conditions_text = payload.chronic_conditions_text
    if payload.add_phone_e164:
        db.add(
            PatientContact(
                clinic_id=auth.clinic.id,
                patient_id=patient.id,
                phone_e164=_normalize_phone_e164(payload.add_phone_e164),
                contact_label=payload.add_contact_label or "Familiar",
                relationship_type=payload.add_relationship_type or "family",
                whatsapp_opt_in=True,
            )
        )
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="update_patient",
        resource_type="patient",
        resource_id=patient.id,
    )
    db.commit()
    return _build_patient_summary(db, auth.clinic.id, patient)


@router.post("/patients/{patient_id}/documents", response_model=DocumentOut)
async def upload_patient_document(
    patient_id: str,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Direct exam upload inside the portal (runs the exact same hybrid Gemini/PDF pipeline)."""
    check_patient_access(db, auth, patient_id)
    patient = db.get(Patient, patient_id)
    assert patient is not None

    content = await file.read()
    mime_type = file.content_type or "application/pdf"
    file_name = file.filename or "exame.pdf"
    ext = file_name.rsplit(".", 1)[-1] if "." in file_name else "pdf"

    next_appt = find_next_active_appointment(db, auth.clinic.id, patient.id)
    doc = PatientDocument(
        clinic_id=auth.clinic.id,
        patient_id=patient.id,
        appointment_id=next_appt.id if next_appt else None,
        source="portal_upload",
        file_name=file_name,
        mime_type=mime_type,
        size_bytes=len(content),
        sha256_hash="pending",
        storage_key="pending",
        ocr_status="processing",
    )
    db.add(doc)
    db.flush()

    try:
        storage_key, sha256, size_bytes = storage.save_bytes(
            clinic_id=auth.clinic.id,
            patient_id=patient.id,
            doc_id=doc.id,
            extension=ext,
            content=content,
            mime_type=mime_type,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))

    doc.storage_key = storage_key
    doc.sha256_hash = sha256
    doc.size_bytes = size_bytes

    page_count, items, ocr_status, summary = parse_document_bytes(content, mime_type, file_name)
    doc.page_count = page_count
    doc.ocr_status = ocr_status
    doc.extracted_summary = summary

    saved_exams: List[ExamResult] = []
    for item in items:
        ex = ExamResult(
            clinic_id=auth.clinic.id,
            patient_id=patient.id,
            document_id=doc.id,
            exam_date=item.exam_date,
            lab_name=item.lab_name,
            analyte_raw_name=item.analyte_raw_name,
            analyte_canonical_code=item.analyte_canonical_code,
            value_numeric=item.value_numeric,
            value_text=item.value_text,
            unit=item.unit,
            ref_raw_text=item.ref_raw_text,
            flag=item.flag,
            source_page=item.source_page,
            confidence_score=item.confidence_score,
        )
        db.add(ex)
        saved_exams.append(ex)

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="upload_exam_portal",
        resource_type="document",
        resource_id=doc.id,
    )
    db.commit()

    return DocumentOut(
        id=doc.id,
        patient_id=doc.patient_id,
        source=doc.source,
        file_name=doc.file_name,
        mime_type=doc.mime_type,
        size_bytes=doc.size_bytes,
        page_count=doc.page_count,
        document_type=doc.document_type,
        ocr_status=doc.ocr_status,
        extracted_summary=doc.extracted_summary,
        created_at=doc.created_at,
        preview_url=f"/api/documents/{doc.id}/file",
        exam_results=[_exam_to_out(e) for e in saved_exams],
    )


@router.get("/patients/{patient_id}/chart", response_model=PatientChartOut)
def get_patient_chart(
    patient_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    check_patient_access(db, auth, patient_id)
    patient = db.get(Patient, patient_id)
    assert patient is not None

    summary = _build_patient_summary(db, auth.clinic.id, patient)

    appts = db.scalars(
        select(Appointment)
        .where(Appointment.clinic_id == auth.clinic.id, Appointment.patient_id == patient.id)
        .order_by(Appointment.starts_at.desc())
    ).all()
    appts_out = [
        AppointmentOut(
            id=a.id,
            patient_id=patient.id,
            patient_name=patient.full_name,
            patient_phone=get_primary_phone(db, patient.id),
            doctor_id=a.doctor_id,
            doctor_name=(db.get(User, a.doctor_id).full_name if db.get(User, a.doctor_id) else auth.doctor.full_name),
            starts_at=a.starts_at,
            ends_at=a.ends_at,
            status=a.status,
            appointment_type=a.appointment_type,
            source=a.source,
            notes=a.notes if auth.is_doctor else None,
        )
        for a in appts
    ]

    docs = db.scalars(
        select(PatientDocument)
        .where(PatientDocument.clinic_id == auth.clinic.id, PatientDocument.patient_id == patient.id)
        .order_by(PatientDocument.created_at.desc())
    ).all()

    docs_out: List[DocumentOut] = []
    for d in docs:
        doc_exams = (
            db.scalars(
                select(ExamResult)
                .where(ExamResult.clinic_id == auth.clinic.id, ExamResult.document_id == d.id)
                .order_by(ExamResult.source_page.asc(), ExamResult.analyte_raw_name.asc())
            ).all()
            if auth.is_doctor
            else []
        )
        docs_out.append(
            DocumentOut(
                id=d.id,
                patient_id=d.patient_id,
                source=d.source,
                file_name=d.file_name,
                mime_type=d.mime_type,
                size_bytes=d.size_bytes,
                page_count=d.page_count,
                document_type=d.document_type,
                ocr_status=d.ocr_status,
                extracted_summary=d.extracted_summary if auth.is_doctor else "Documento recebido (detalhes clÃ­nicos restritos ao mÃ©dico).",
                created_at=d.created_at,
                preview_url=f"/api/documents/{d.id}/file",
                exam_results=[_exam_to_out(e) for e in doc_exams],
            )
        )

    all_exams = (
        db.scalars(
            select(ExamResult)
            .where(ExamResult.clinic_id == auth.clinic.id, ExamResult.patient_id == patient.id)
            .order_by(ExamResult.exam_date.desc(), ExamResult.analyte_raw_name.asc())
        ).all()
        if auth.is_doctor
        else []
    )

    rxs_out: List[PrescriptionOut] = []
    if auth.is_doctor:
        rxs = db.scalars(
            select(Prescription)
            .where(Prescription.clinic_id == auth.clinic.id, Prescription.patient_id == patient.id)
            .order_by(Prescription.approved_at.desc())
        ).all()
        for rx in rxs:
            items = db.scalars(
                select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)
            ).all()
            rxs_out.append(
                PrescriptionOut(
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
                    pdf_url=f"/api/prescriptions/{rx.id}/pdf" if rx.pdf_storage_key else None,
                )
            )

    follow_ups = db.scalars(
        select(FollowUpPlan)
        .where(FollowUpPlan.clinic_id == auth.clinic.id, FollowUpPlan.patient_id == patient.id)
        .order_by(FollowUpPlan.target_date.asc())
    ).all()
    fu_out = [
        FollowUpOut(
            id=fu.id,
            patient_id=fu.patient_id,
            patient_name=patient.full_name,
            patient_phone=get_primary_phone(db, patient.id),
            target_date=fu.target_date,
            notify_days_before=fu.notify_days_before,
            expected_exams_text=fu.expected_exams_text,
            status=fu.status,
            notified_at=fu.notified_at,
        )
        for fu in follow_ups
    ]

    vital_logs_orm = (
        db.scalars(
            select(PatientVitalLog)
            .where(PatientVitalLog.clinic_id == auth.clinic.id, PatientVitalLog.patient_id == patient.id)
            .order_by(PatientVitalLog.recorded_at.desc())
            .limit(20)
        ).all()
        if auth.is_doctor
        else []
    )
    vital_logs_out = [
        VitalLogOut(
            id=v.id,
            metric_type=v.metric_type,
            systolic=v.systolic,
            diastolic=v.diastolic,
            value_numeric=v.value_numeric,
            unit=v.unit,
            period=v.period,
            alert_flag=v.alert_flag,
            raw_message=v.raw_message,
            recorded_at=v.recorded_at,
        )
        for v in vital_logs_orm
    ]

    briefing: PreConsultBriefingOut | None = None
    if auth.is_doctor:
        # Build automatic exam deltas (previous vs latest per canonical analyte)
        by_code: dict[str, list[ExamResult]] = {}
        for ex in all_exams:
            by_code.setdefault(ex.analyte_canonical_code, []).append(ex)

        deltas: List[ExamDeltaOut] = []
        for code, rows in by_code.items():
            ordered = sorted(rows, key=lambda r: (r.exam_date, r.created_at))
            if len(ordered) >= 2:
                prev, curr = ordered[-2], ordered[-1]
                if prev.value_numeric is not None and curr.value_numeric is not None:
                    diff = round(curr.value_numeric - prev.value_numeric, 2)
                    direction = "up" if diff > 0 else ("down" if diff < 0 else "stable")
                    sign = "+" if diff > 0 else ""
                    delta_txt = f"{sign}{str(diff).replace('.', ',')} {curr.unit}".strip()
                else:
                    direction = "stable"
                    delta_txt = "alterado"
                deltas.append(
                    ExamDeltaOut(
                        analyte_canonical_code=code,
                        analyte_name=curr.analyte_raw_name,
                        unit=curr.unit,
                        previous_value=prev.value_text,
                        previous_date=prev.exam_date,
                        latest_value=curr.value_text,
                        latest_date=curr.exam_date,
                        delta_text=delta_txt,
                        direction=direction,
                        latest_flag=curr.flag,
                    )
                )

        # Vital averages summary
        bp_logs = [v for v in vital_logs_orm if v.metric_type == "blood_pressure" and v.systolic and v.diastolic]
        glu_logs = [v for v in vital_logs_orm if v.metric_type == "glucose" and v.value_numeric is not None]
        wt_logs = [v for v in vital_logs_orm if v.metric_type == "weight" and v.value_numeric is not None]

        vital_summary = VitalSummaryOut(
            bp_count=len(bp_logs),
            bp_avg_systolic=round(sum(v.systolic or 0 for v in bp_logs) / len(bp_logs)) if bp_logs else None,
            bp_avg_diastolic=round(sum(v.diastolic or 0 for v in bp_logs) / len(bp_logs)) if bp_logs else None,
            glucose_count=len(glu_logs),
            glucose_avg=round(sum(v.value_numeric or 0 for v in glu_logs) / len(glu_logs), 1) if glu_logs else None,
            weight_latest=wt_logs[0].value_numeric if wt_logs else None,
        )

        latest_meds = (
            [f"{it.medication_name} {it.dosage} ({', '.join(it.schedule_times)} - {it.meal_relation})" for it in rxs_out[0].items]
            if rxs_out
            else []
        )

        # Build 1-click structured plain-text EHR clipboard summary
        lines = [
            f"RESUMO PRÃ‰-CONSULTA â€” {patient.full_name} (Nasc. {patient.birth_date.strftime('%d/%m/%Y')})",
            f"Alergias: {patient.allergies_text or 'NÃ£o informadas'} | CondiÃ§Ãµes: {patient.chronic_conditions_text or 'NÃ£o informadas'}",
        ]
        if deltas:
            lines.append("\nEVOLUÃ‡ÃƒO DE EXAMES (COM FONTE EM PDF):")
            for d in deltas:
                arrow = "â†‘" if d.direction == "up" else ("â†“" if d.direction == "down" else "â†’")
                lines.append(
                    f"- {d.analyte_name}: {d.previous_value} ({d.previous_date.strftime('%d/%m/%Y')}) -> "
                    f"{d.latest_value} {d.unit} ({d.latest_date.strftime('%d/%m/%Y')}) [{arrow} {d.delta_text}]"
                )
        elif all_exams:
            lines.append("\nÃšLTIMOS EXAMES EXTRAÃDOS (CONFERIR FONTE):")
            for ex in all_exams[:10]:
                lines.append(
                    f"- {ex.analyte_raw_name}: {ex.value_text} {ex.unit} ({ex.exam_date.strftime('%d/%m/%Y')}, Ref: {ex.ref_raw_text})"
                )

        if vital_summary.bp_count > 0 or vital_summary.glucose_count > 0 or vital_summary.weight_latest is not None:
            lines.append("\nDIÃRIO DOMICILIAR RELATADO PELO PACIENTE (WHATSAPP):")
            if vital_summary.bp_count > 0:
                lines.append(
                    f"- PressÃ£o Arterial (mÃ©dia de {vital_summary.bp_count} medidas): {vital_summary.bp_avg_systolic}x{vital_summary.bp_avg_diastolic} mmHg"
                )
            if vital_summary.glucose_count > 0:
                lines.append(
                    f"- Glicemia Capilar (mÃ©dia de {vital_summary.glucose_count} medidas): {str(vital_summary.glucose_avg).replace('.', ',')} mg/dL"
                )
            if vital_summary.weight_latest is not None:
                lines.append(f"- Ãšltimo peso relatado: {str(vital_summary.weight_latest).replace('.', ',')} kg")

        if latest_meds:
            lines.append("\nÃšLTIMA PRESCRIÃ‡ÃƒO REGISTRADA:")
            for m_str in latest_meds:
                lines.append(f"- {m_str}")

        if fu_out:
            lines.append(f"\nRETORNO PROGRAMADO: {fu_out[0].target_date.strftime('%d/%m/%Y')} ({fu_out[0].expected_exams_text or 'sem exames especificados'})")

        briefing = PreConsultBriefingOut(
            exam_deltas=deltas,
            latest_medications=latest_meds,
            vital_summary=vital_summary,
            clipboard_text="\n".join(lines),
        )

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="view_patient_chart",
        resource_type="patient",
        resource_id=patient.id,
    )
    db.commit()

    encounters_orm = (
        db.scalars(
            select(Encounter)
            .where(Encounter.clinic_id == auth.clinic.id, Encounter.patient_id == patient.id)
            .order_by(Encounter.started_at.desc())
        ).all()
        if auth.is_doctor
        else []
    )
    encounters_out = [build_encounter_out(db, enc) for enc in encounters_orm]

    return PatientChartOut(
        patient=summary,
        appointments=appts_out,
        encounters=encounters_out,
        documents=docs_out,
        exam_timeline=[_exam_to_out(e) for e in all_exams],
        prescriptions=rxs_out,
        follow_ups=fu_out,
        vital_logs=vital_logs_out,
        briefing=briefing,
    )


@router.get("/documents/{document_id}/file")
def stream_document_file(
    document_id: str,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    doc = db.get(PatientDocument, document_id)
    if not doc or doc.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Documento nÃ£o encontrado.")
    check_patient_access(db, auth, doc.patient_id)

    try:
        content = storage.read_bytes(doc.storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Arquivo fÃ­sico nÃ£o encontrado.")

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="view_document_file",
        resource_type="document",
        resource_id=doc.id,
    )
    db.commit()

    return Response(
        content=content,
        media_type=doc.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{doc.file_name}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/exams/{exam_id}/review", response_model=ExamResultOut)
def review_exam_result(
    exam_id: str,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    exam = db.get(ExamResult, exam_id)
    if not exam or exam.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Resultado de exame nÃ£o encontrado.")
    check_patient_access(db, auth, exam.patient_id)

    exam.reviewed_by_user_id = auth.user.id
    exam.reviewed_at = utc_now()
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="approve_extracted_exam",
        resource_type="exam_result",
        resource_id=exam.id,
    )
    db.commit()
    return _exam_to_out(exam)


@router.get("/patients/{patient_id}/export-zip")
def export_patient_dossier_zip(
    patient_id: str,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    """Export full patient medical dossier (PDF + JSON + original uploaded exams) as a ZIP archive (LGPD/CFM)."""
    check_patient_access(db, auth, patient_id)
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Paciente nÃ£o encontrado.")

    zip_bytes, filename = build_patient_export_zip(db, auth.clinic, patient)
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="export_patient_dossier_zip",
        resource_type="patient",
        resource_id=patient.id,
    )
    db.commit()
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.patch("/exams/{exam_id}", response_model=ExamResultOut)
def correct_exam_result(
    exam_id: str,
    payload: ExamUpdateIn,
    auth: AuthContext = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    """Allow doctors to manually correct an OCR value/unit/flag and mark it verified."""
    exam = db.get(ExamResult, exam_id)
    if not exam or exam.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Resultado de exame nÃ£o encontrado.")
    check_patient_access(db, auth, exam.patient_id)

    if payload.value_text is not None:
        exam.value_text = payload.value_text.strip()
        try:
            exam.value_numeric = float(exam.value_text.replace(",", "."))
        except ValueError:
            pass
    if payload.value_numeric is not None:
        exam.value_numeric = payload.value_numeric
    if payload.unit is not None:
        exam.unit = payload.unit.strip()
    if payload.ref_raw_text is not None:
        exam.ref_raw_text = payload.ref_raw_text.strip()
    if payload.flag in ("normal", "high", "low", "review"):
        exam.flag = payload.flag

    exam.reviewed_by_user_id = auth.user.id
    exam.reviewed_at = utc_now()
    exam.confidence_score = 1.0

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="correct_extracted_exam",
        resource_type="exam_result",
        resource_id=exam.id,
    )
    db.commit()
    return _exam_to_out(exam)

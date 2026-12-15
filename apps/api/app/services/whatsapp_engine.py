import json
import re
import uuid
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hmac_lookup_hash, record_audit, utc_now
from app.core.storage import storage
from app.models.domain import (
    Appointment,
    AppointmentReminder,
    Clinic,
    ConversationSession,
    ExamResult,
    FollowUpPlan,
    Patient,
    PatientConsent,
    PatientContact,
    PatientDocument,
    PatientVitalLog,
    User,
    WaitlistEntry,
    WhatsAppChannel,
    WhatsAppMessage,
)
from app.services.audio_transcriber import transcribe_audio_bytes
from app.services.exam_parser import parse_document_bytes
from app.services.meta_whatsapp import meta_client
from app.services.platform_settings import decrypt_secret
from app.services.scheduling import (
    BRT,
    _as_utc,
    book_appointment,
    find_next_active_appointment,
    get_primary_phone,
    list_available_slots,
)

EMERGENCY_KEYWORDS = [
    "dor no peito",
    "falta de ar",
    "desmaio",
    "desmaiando",
    "sangramento intenso",
    "infarto",
    "avc",
    "emergencia",
    "emergência",
    "urgencia",
    "urgência",
    "convulsao",
    "convulsão",
]

CLINICAL_QUESTION_KEYWORDS = [
    "posso dobrar",
    "aumentar a dose",
    "diminuir a dose",
    "parar o remedio",
    "parar o remédio",
    "trocar o remedio",
    "trocar o remédio",
    "efeito colateral",
    "o que significa esse exame",
    "estou com diabetes",
    "qual remedio tomo",
    "qual remédio tomo",
]


def _new_wamid(prefix: str = "sim") -> str:
    return f"wamid.{prefix}.{uuid.uuid4().hex[:18]}"


def _resolve_clinic_outbound_credentials(db: Session, clinic_id: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve the clinic's official Meta phone_number_id and optional per-clinic access_token."""
    channels = db.scalars(
        select(WhatsAppChannel)
        .where(WhatsAppChannel.clinic_id == clinic_id, WhatsAppChannel.active.is_(True))
        .order_by(WhatsAppChannel.created_at.asc())
    ).all()
    if not channels:
        return None, None
    # Prefer the clinic-wide channel (default_doctor_id is None) when available
    chosen = next((ch for ch in channels if ch.default_doctor_id is None), channels[0])
    pn_id = (chosen.phone_number_id or "").strip()
    # Ignore synthetic local placeholder IDs so single-clinic global settings still work cleanly
    if pn_id.startswith("demo-") or pn_id.startswith("pn-") or pn_id.startswith("waba-"):
        pn_id = ""
    token = decrypt_secret(chosen.access_token) if chosen.access_token else None
    return (pn_id or None), (token or None)


def save_outbound_message(
    db: Session,
    *,
    clinic_id: str,
    phone_e164: str,
    body_text: str,
    patient_id: Optional[str] = None,
    message_type: str = "text",
    quick_replies: Optional[List[str]] = None,
) -> WhatsAppMessage:
    """
    Persist outbound WhatsApp message and dispatch via official Meta Cloud API when WHATSAPP_MODE=meta,
    automatically using the specific clinic's Phone Number ID (and optional WABA token).
    """
    live_wamid: Optional[str] = None
    delivery_status = "delivered"
    clinic_pn_id, clinic_token = _resolve_clinic_outbound_credentials(db, clinic_id)
    if meta_client.can_send(phone_number_id=clinic_pn_id, access_token=clinic_token):
        try:
            live_wamid = meta_client.send_message(
                to_phone_e164=phone_e164,
                body_text=body_text,
                quick_replies=quick_replies,
                phone_number_id=clinic_pn_id,
                access_token=clinic_token,
            )
            delivery_status = "sent_meta"
        except Exception:
            delivery_status = "failed_meta"

    msg = WhatsAppMessage(
        clinic_id=clinic_id,
        wamid=live_wamid or _new_wamid("out"),
        phone_e164=phone_e164,
        patient_id=patient_id,
        direction="outbound",
        message_type=message_type,
        body_text=body_text,
        quick_replies_json=json.dumps(quick_replies, ensure_ascii=False) if quick_replies else None,
        delivery_status=delivery_status,
    )
    db.add(msg)
    db.flush()
    return msg


def _get_or_create_session(db: Session, clinic_id: str, phone_e164: str) -> ConversationSession:
    session = db.scalar(
        select(ConversationSession).where(
            ConversationSession.clinic_id == clinic_id,
            ConversationSession.phone_e164 == phone_e164,
        )
    )
    if not session:
        session = ConversationSession(
            clinic_id=clinic_id,
            phone_e164=phone_e164,
            state="idle",
        )
        db.add(session)
        db.flush()
    return session


def _get_clinic_doctors(db: Session, clinic_id: str) -> List[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.clinic_id == clinic_id, User.role.in_(["owner", "doctor"]), User.active.is_(True))
            .order_by(User.full_name.asc())
        ).all()
    )


def _resolve_target_doctor(
    db: Session,
    clinic_id: str,
    session: ConversationSession,
    patient: Optional[Patient],
    fallback_doctor: User,
) -> User:
    if session.selected_doctor_id:
        d = db.get(User, session.selected_doctor_id)
        if d and d.clinic_id == clinic_id and d.active:
            return d
    if patient and patient.primary_doctor_id:
        d = db.get(User, patient.primary_doctor_id)
        if d and d.clinic_id == clinic_id and d.active:
            return d
    return fallback_doctor


def _ask_choose_doctor(
    db: Session,
    *,
    clinic: Clinic,
    session: ConversationSession,
    patient: Patient,
    phone_e164: str,
    inbound: WhatsAppMessage,
    next_action: str = "booking",
    appt_type: str = "consulta",
    intro_prefix: str = "",
) -> List[WhatsAppMessage]:
    doctors = _get_clinic_doctors(db, clinic.id)
    candidates = [
        {
            "id": d.id,
            "name": d.full_name,
            "label": f"{d.full_name} ({d.specialty or 'Clínica'})",
        }
        for d in doctors
    ]
    session.state = "choose_doctor"
    session.active_patient_id = patient.id
    session.context_json = json.dumps(
        {"next_action": next_action, "appt_type": appt_type, "doctors": candidates},
        ensure_ascii=False,
    )
    lines = "\n".join(f"{idx + 1}. {c['label']}" for idx, c in enumerate(candidates))
    reply = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone_e164,
        patient_id=patient.id,
        body_text=(
            f"{intro_prefix}Com qual médico da {clinic.name} você deseja falar ou agendar?\n\n"
            f"{lines}\n\nEscolha uma opção abaixo:"
        ),
        quick_replies=[c["label"] for c in candidates],
    )
    db.commit()
    return [inbound, reply]


def _get_patients_for_phone(db: Session, clinic_id: str, phone_e164: str) -> List[Patient]:
    contacts = db.scalars(
        select(PatientContact).where(
            PatientContact.clinic_id == clinic_id,
            PatientContact.phone_e164 == phone_e164,
        )
    ).all()
    if not contacts:
        return []
    patient_ids = [c.patient_id for c in contacts]
    return list(
        db.scalars(select(Patient).where(Patient.id.in_(patient_ids)).order_by(Patient.full_name.asc())).all()
    )


def _ingest_exam_for_patient(
    db: Session,
    *,
    clinic: Clinic,
    patient: Patient,
    file_name: str,
    mime_type: str,
    content: bytes,
    source_wamid: str,
    doctor_id: Optional[str] = None,
) -> Tuple[PatientDocument, int, int]:
    """Store private exam file, run parser, link to next appointment & doctor, and record audit."""
    next_appt = find_next_active_appointment(db, clinic.id, patient.id)
    ext = file_name.rsplit(".", 1)[-1] if "." in file_name else ("pdf" if mime_type == "application/pdf" else "jpg")
    doc = PatientDocument(
        clinic_id=clinic.id,
        patient_id=patient.id,
        doctor_id=doctor_id or (next_appt.doctor_id if next_appt else patient.primary_doctor_id),
        appointment_id=next_appt.id if next_appt else None,
        source="whatsapp",
        source_wamid=source_wamid,
        file_name=file_name,
        mime_type=mime_type,
        size_bytes=len(content),
        sha256_hash="pending",
        storage_key="pending",
        ocr_status="processing",
    )
    db.add(doc)
    db.flush()

    storage_key, sha256, size_bytes = storage.save_bytes(
        clinic_id=clinic.id,
        patient_id=patient.id,
        doc_id=doc.id,
        extension=ext,
        content=content,
        mime_type=mime_type,
    )
    doc.storage_key = storage_key
    doc.sha256_hash = sha256
    doc.size_bytes = size_bytes

    page_count, items, ocr_status, summary = parse_document_bytes(content, mime_type, file_name)
    doc.page_count = page_count
    doc.ocr_status = ocr_status
    doc.extracted_summary = summary

    altered_count = 0
    for item in items:
        if item.flag in ("high", "low"):
            altered_count += 1
        db.add(
            ExamResult(
                clinic_id=clinic.id,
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
        )

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="patient",
        actor_id=patient.id,
        action="ingest_exam_whatsapp",
        resource_type="document",
        resource_id=doc.id,
    )
    db.flush()
    return doc, len(items), altered_count


def handle_inbound_media(
    db: Session,
    *,
    clinic: Clinic,
    doctor: User,
    phone_e164: str,
    file_name: str,
    mime_type: str,
    content: bytes,
    caption: str = "",
) -> List[WhatsAppMessage]:
    """Process an exam PDF or photo sent by the patient via WhatsApp."""
    session = _get_or_create_session(db, clinic.id, phone_e164)
    patients = _get_patients_for_phone(db, clinic.id, phone_e164)
    in_wamid = _new_wamid("media")

    inbound = WhatsAppMessage(
        clinic_id=clinic.id,
        wamid=in_wamid,
        phone_e164=phone_e164,
        patient_id=session.active_patient_id or (patients[0].id if len(patients) == 1 else None),
        direction="inbound",
        message_type="document" if mime_type == "application/pdf" else "image",
        body_text=caption or f"Arquivo enviado: {file_name}",
    )
    db.add(inbound)
    db.flush()

    if not patients:
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            body_text=(
                "Recebi seu arquivo, mas este número ainda não está vinculado a um cadastro na clínica. "
                "Transferi para nossa secretária finalizar o vínculo com segurança."
            ),
        )
        session.state = "human_handoff"
        session.handoff_reason = "Número sem cadastro enviou documento"
        db.commit()
        return [inbound, reply]

    # Shared family phone disambiguation
    target_patient: Optional[Patient] = None
    if len(patients) == 1:
        target_patient = patients[0]
    elif session.active_patient_id:
        target_patient = next((p for p in patients if p.id == session.active_patient_id), None)

    if target_patient is None:
        # Hold file temporarily in private staging keyed under clinic/pending
        temp_id = uuid.uuid4().hex[:12]
        ext = file_name.rsplit(".", 1)[-1] if "." in file_name else "pdf"
        temp_key, _, _ = storage.save_bytes(
            clinic_id=clinic.id,
            patient_id="_pending_disambiguation",
            doc_id=temp_id,
            extension=ext,
            content=content,
            mime_type=mime_type,
        )
        session.state = "awaiting_patient_disambiguation"
        session.context_json = json.dumps(
            {
                "pending_action": "attach_exam",
                "temp_key": temp_key,
                "file_name": file_name,
                "mime_type": mime_type,
                "source_wamid": in_wamid,
                "candidates": [{"id": p.id, "name": p.full_name} for p in patients],
            },
            ensure_ascii=False,
        )
        options = [p.full_name for p in patients]
        lines = "\n".join(f"{idx + 1}. {name}" for idx, name in enumerate(options))
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            body_text=(
                f"Recebi o arquivo '{file_name}'. Como este WhatsApp está vinculado a mais de um paciente, "
                f"confirme para qual ficha devo anexar:\n\n{lines}"
            ),
            quick_replies=options,
        )
        db.commit()
        return [inbound, reply]

    next_appt = find_next_active_appointment(db, clinic.id, target_patient.id)
    target_doc = (
        db.get(User, next_appt.doctor_id)
        if next_appt
        else _resolve_target_doctor(db, clinic.id, session, target_patient, doctor)
    ) or doctor

    doc, extracted_count, _ = _ingest_exam_for_patient(
        db,
        clinic=clinic,
        patient=target_patient,
        file_name=file_name,
        mime_type=mime_type,
        content=content,
        source_wamid=in_wamid,
        doctor_id=target_doc.id,
    )
    inbound.patient_id = target_patient.id
    inbound.attachment_document_id = doc.id

    appt_context_note = ""
    if next_appt:
        dt_brt = _as_utc(next_appt.starts_at).astimezone(BRT)
        appt_context_note = f" antes da sua consulta em {dt_brt.strftime('%d/%m às %H:%M')}"

    if extracted_count > 0:
        msg_text = (
            f"Exame '{file_name}' recebido e vinculado com segurança à ficha de {target_patient.full_name}! "
            f"Nosso sistema organizou {extracted_count} resultados para {target_doc.full_name} conferir{appt_context_note}.\n\n"
            f"(Por privacidade LGPD, a interpretação clínica é feita exclusivamente pelo médico durante o atendimento.)"
        )
    else:
        msg_text = (
            f"Arquivo '{file_name}' recebido e anexado com segurança à ficha de {target_patient.full_name} "
            f"para {target_doc.full_name}{appt_context_note}."
        )

    post_exam_buttons = (
        ["Reagendar consulta", "Tudo certo, obrigado"]
        if next_appt
        else ["Agendar consulta", "Tudo certo, obrigado"]
    )
    reply = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone_e164,
        patient_id=target_patient.id,
        body_text=msg_text,
        quick_replies=post_exam_buttons,
    )
    db.commit()
    return [inbound, reply]


def handle_inbound_text(
    db: Session,
    *,
    clinic: Clinic,
    doctor: User,
    phone_e164: str,
    text: str,
    wamid: Optional[str] = None,
    message_type: str = "text",
    display_body: Optional[str] = None,
) -> List[WhatsAppMessage]:
    """
    Hybrid state machine + controlled scheduling tools + strict clinical/emergency guardrail.
    """
    clean_text = text.strip()
    lower = clean_text.lower()
    in_wamid = wamid or _new_wamid("in")

    # Idempotency check on wamid
    existing_msg = db.scalar(select(WhatsAppMessage).where(WhatsAppMessage.wamid == in_wamid))
    if existing_msg:
        return [existing_msg]

    session = _get_or_create_session(db, clinic.id, phone_e164)
    patients = _get_patients_for_phone(db, clinic.id, phone_e164)
    active_patient = (
        next((p for p in patients if p.id == session.active_patient_id), None)
        if session.active_patient_id
        else (patients[0] if len(patients) == 1 else None)
    )

    inbound = WhatsAppMessage(
        clinic_id=clinic.id,
        wamid=in_wamid,
        phone_e164=phone_e164,
        patient_id=active_patient.id if active_patient else None,
        direction="inbound",
        message_type=message_type,
        body_text=display_body or clean_text,
    )
    db.add(inbound)
    db.flush()

    # 1) STRICT EMERGENCY GUARDRAIL
    if any(kw in lower for kw in EMERGENCY_KEYWORDS):
        session.state = "human_handoff"
        session.handoff_reason = "Possível sintoma de emergência relatado no WhatsApp"
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            body_text=(
                "ATENÇÃO: Este canal é apenas administrativo e NÃO atende urgências ou emergências.\n\n"
                "Se você ou seu familiar estiver com sintomas graves, procure imediatamente o pronto-socorro mais próximo ou ligue 192 (SAMU).\n\n"
                "Nossa equipe humana também foi sinalizada."
            ),
        )
        db.commit()
        return [inbound, reply]

    # 2) STRICT CLINICAL QUESTION GUARDRAIL (No autonomous clinical advice)
    if any(kw in lower for kw in CLINICAL_QUESTION_KEYWORDS):
        session.state = "human_handoff"
        session.handoff_reason = "Dúvida clínica encaminhada para revisão da equipe"
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            body_text=(
                "Não posso orientar sobre doses, medicações ou interpretação de exames por este assistente automático.\n\n"
                f"Encaminhei sua mensagem para a equipe do(a) {doctor.full_name} verificar com segurança."
            ),
            quick_replies=["Agendar consulta", "Falar com secretária"],
        )
        db.commit()
        return [inbound, reply]

    # 2b) IF ALREADY IN HUMAN HANDOFF, DO NOT LET BOT HIJACK THE CONVERSATION
    # Patient messages are saved directly for the secretary/team in the Human Inbox.
    if session.state == "human_handoff":
        db.commit()
        return [inbound]

    # 2b2) UNKNOWN NUMBER MENU: EXISTING PATIENT LINKING (BY CPF) vs. NEW PATIENT SELF-REGISTRATION
    if session.state == "unknown_choose_type":
        if any(k in lower for k in ["ja sou", "já sou", "tenho cadastro", "tentar novamente", "sou cliente"]):
            session.state = "existing_lookup_cpf"
            session.context_json = None
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text=(
                    "Que bom ter você de volta! Para localizar sua ficha e vincular este número com segurança, "
                    "informe o **CPF** do paciente (11 dígitos, com ou sem pontos/traço):"
                ),
            )
            db.commit()
            return [inbound, reply]

        if any(k in lower for k in ["novo", "primeiro", "cadastrar", "cadastro"]):
            session.state = "self_reg_consent"
            session.context_json = None
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text=(
                    "Perfeito! Vamos fazer seu cadastro rápido em 2 minutos.\n\n"
                    "Antes de começar (LGPD): você autoriza o uso dos seus dados cadastrais e deste WhatsApp "
                    "para agendamentos, lembretes e recebimento de exames?"
                ),
                quick_replies=["Aceito (LGPD)", "Falar com secretária"],
            )
            db.commit()
            return [inbound, reply]

        if any(k in lower for k in ["secretaria", "secretária", "humano", "atendente"]):
            session.state = "human_handoff"
            session.handoff_reason = "Contato sem cadastro pediu atendimento humano"
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Transferi seu atendimento para nossa recepção humana. Em breve alguém da equipe responde por aqui!",
            )
            db.commit()
            return [inbound, reply]

        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            body_text="Por favor, escolha uma das opções abaixo para continuarmos:",
            quick_replies=["Já sou paciente", "Sou paciente novo", "Falar com secretária"],
        )
        db.commit()
        return [inbound, reply]

    if session.state == "existing_lookup_cpf":
        cpf_digits = "".join(ch for ch in clean_text if ch.isdigit())
        if len(cpf_digits) != 11:
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="CPF inválido. Por favor, digite os **11 dígitos do CPF** do paciente (ex.: 111.412.890-11).",
                quick_replies=["Sou paciente novo", "Falar com secretária"],
            )
            db.commit()
            return [inbound, reply]

        # Mask CPF in stored inbound message text for LGPD hygiene
        inbound.body_text = f"CPF informado: ***.{cpf_digits[3:6]}.{cpf_digits[6:9]}-{cpf_digits[9:]}"

        cpf_digest = hmac_lookup_hash(cpf_digits)
        matched = db.scalar(
            select(Patient).where(
                Patient.clinic_id == clinic.id,
                Patient.cpf_hash == cpf_digest,
            )
        )

        if not matched:
            session.state = "unknown_choose_type"
            session.context_json = None
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text=(
                    "Não encontrei nenhuma ficha cadastrada com esse CPF nesta clínica.\n\n"
                    "Você pode digitar novamente, fazer um cadastro novo ou falar com nossa secretária:"
                ),
                quick_replies=["Tentar novamente", "Sou paciente novo", "Falar com secretária"],
            )
            db.commit()
            return [inbound, reply]

        # Link new phone number to existing patient record without duplicating!
        already_linked = db.scalar(
            select(PatientContact).where(
                PatientContact.clinic_id == clinic.id,
                PatientContact.patient_id == matched.id,
                PatientContact.phone_e164 == phone_e164,
            )
        )
        if not already_linked:
            db.add(
                PatientContact(
                    clinic_id=clinic.id,
                    patient_id=matched.id,
                    phone_e164=phone_e164,
                    contact_label="Novo WhatsApp vinculado (CPF)",
                    relationship_type="self",
                    whatsapp_opt_in=True,
                )
            )
        record_audit(
            db,
            clinic_id=clinic.id,
            actor_type="patient",
            actor_id=matched.id,
            action="link_existing_patient_whatsapp",
            resource_type="patient",
            resource_id=matched.id,
        )
        inbound.patient_id = matched.id
        session.active_patient_id = matched.id
        session.selected_doctor_id = matched.primary_doctor_id
        session.state = "idle"
        session.context_json = None

        next_appt = find_next_active_appointment(db, clinic.id, matched.id)
        doc_obj = db.get(User, matched.primary_doctor_id) if matched.primary_doctor_id else doctor
        appt_txt = ""
        if next_appt:
            dt_brt = _as_utc(next_appt.starts_at).astimezone(BRT)
            appt_txt = f"\nVocê já tem uma consulta marcada para {dt_brt.strftime('%d/%m às %H:%M')}."

        buttons = (
            ["Reagendar consulta", "Enviar exame PDF", "Tudo certo, obrigado"]
            if next_appt
            else ["Agendar consulta", "Enviar exame PDF", "Tudo certo, obrigado"]
        )
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=matched.id,
            body_text=(
                f"Ficha localizada pelo CPF! Vinculamos este número com segurança ao cadastro de {matched.full_name} "
                f"(histórico preservado com {doc_obj.full_name if doc_obj else doctor.full_name}).{appt_txt}\n\n"
                "Como posso ajudar agora?"
            ),
            quick_replies=buttons,
        )
        db.commit()
        return [inbound, reply]

    # 2c) SELF-REGISTRATION FLOW FOR NEW UNKNOWN NUMBERS (LGPD -> Name -> Birth Date -> Booking)
    if session.state == "self_reg_consent":
        if any(k in lower for k in ["aceito", "sim", "concordo", "autorizo", "ok"]):
            session.state = "self_reg_name"
            session.context_json = json.dumps({"lgpd_accepted": True}, ensure_ascii=False)
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Consentimento LGPD registrado! Agora informe o **nome completo** do paciente:",
            )
            db.commit()
            return [inbound, reply]
        session.state = "human_handoff"
        session.handoff_reason = "Novo contato optou por falar com a secretária no pré-cadastro"
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            body_text="Tudo bem! Transferi seu contato para nossa recepção humana ajudar no seu cadastro.",
        )
        db.commit()
        return [inbound, reply]

    if session.state == "self_reg_name":
        if len(clean_text.split()) < 2 or len(clean_text) < 5:
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Por favor, informe **nome e sobrenome** completos do paciente (ex.: Lucas Pereira Silva).",
            )
            db.commit()
            return [inbound, reply]
        ctx = json.loads(session.context_json or "{}")
        ctx["full_name"] = clean_text.title()
        session.state = "self_reg_birth_date"
        session.context_json = json.dumps(ctx, ensure_ascii=False)
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            body_text=(
                f"Prazer, {ctx['full_name']}! Agora informe a **data de nascimento** do paciente "
                "no formato DD/MM/AAAA (ex.: 15/06/1985):"
            ),
        )
        db.commit()
        return [inbound, reply]

    if session.state == "self_reg_birth_date":
        parsed_bd = None
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                cand = datetime.strptime(clean_text, fmt).date()
                if 1900 <= cand.year <= datetime.now().year:
                    parsed_bd = cand
                    break
            except ValueError:
                continue
        if not parsed_bd:
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Não consegui reconhecer a data. Envie no formato DD/MM/AAAA (por exemplo: 15/06/1985).",
            )
            db.commit()
            return [inbound, reply]

        ctx = json.loads(session.context_json or "{}")
        full_name = ctx.get("full_name", "Novo Paciente")

        # Anti-duplication safeguard: if exact same name + birth_date already exists in this clinic, link instead of duplicating
        existing_same = next(
            (
                p
                for p in db.scalars(select(Patient).where(Patient.clinic_id == clinic.id)).all()
                if p.full_name.strip().lower() == full_name.strip().lower() and p.birth_date == parsed_bd
            ),
            None,
        )
        if existing_same:
            db.add(
                PatientContact(
                    clinic_id=clinic.id,
                    patient_id=existing_same.id,
                    phone_e164=phone_e164,
                    contact_label="Novo WhatsApp vinculado",
                    relationship_type="self",
                    whatsapp_opt_in=True,
                )
            )
            record_audit(
                db,
                clinic_id=clinic.id,
                actor_type="patient",
                actor_id=existing_same.id,
                action="link_existing_patient_whatsapp",
                resource_type="patient",
                resource_id=existing_same.id,
            )
            inbound.patient_id = existing_same.id
            session.active_patient_id = existing_same.id
            session.selected_doctor_id = existing_same.primary_doctor_id
            session.state = "idle"
            session.context_json = None
            target_doc_e = db.get(User, existing_same.primary_doctor_id) if existing_same.primary_doctor_id else doctor
            return _present_booking_slots(
                db,
                clinic,
                target_doc_e or doctor,
                session,
                existing_same,
                phone_e164,
                inbound,
                appt_type="consulta",
                intro_prefix=f"Localizei sua ficha existente de {existing_same.full_name} e vinculei este novo número sem duplicar seu cadastro!\n\n",
            )

        new_patient = Patient(
            clinic_id=clinic.id,
            full_name=full_name,
            birth_date=parsed_bd,
            sex="F",
            cpf_masked="***.***.***-**",
            allergies_text="A confirmar na primeira consulta",
            chronic_conditions_text="Auto-cadastro via WhatsApp",
        )
        db.add(new_patient)
        db.flush()

        db.add(
            PatientContact(
                clinic_id=clinic.id,
                patient_id=new_patient.id,
                phone_e164=phone_e164,
                contact_label="Próprio (Auto-cadastro WhatsApp)",
                relationship_type="self",
                whatsapp_opt_in=True,
            )
        )
        db.add(
            PatientConsent(
                clinic_id=clinic.id,
                patient_id=new_patient.id,
                consent_type="whatsapp_communication",
                granted=True,
                version="1.0",
                channel="whatsapp",
            )
        )
        record_audit(
            db,
            clinic_id=clinic.id,
            actor_type="patient",
            actor_id=new_patient.id,
            action="self_register_patient_whatsapp",
            resource_type="patient",
            resource_id=new_patient.id,
        )
        inbound.patient_id = new_patient.id
        session.active_patient_id = new_patient.id
        session.state = "idle"
        session.context_json = None
        db.flush()

        # If clinic has multiple doctors, ask the new patient which doctor/specialty they want first!
        clinic_doctors = _get_clinic_doctors(db, clinic.id)
        if len(clinic_doctors) > 1:
            return _ask_choose_doctor(
                db,
                clinic=clinic,
                session=session,
                patient=new_patient,
                phone_e164=phone_e164,
                inbound=inbound,
                next_action="booking",
                appt_type="consulta",
                intro_prefix=f"Cadastro de {new_patient.full_name} concluído com sucesso!\n\n",
            )

        # Single-doctor clinic -> assign primary doctor and immediately offer available slots!
        new_patient.primary_doctor_id = doctor.id
        session.selected_doctor_id = doctor.id
        return _present_booking_slots(
            db,
            clinic,
            doctor,
            session,
            new_patient,
            phone_e164,
            inbound,
            appt_type="consulta",
            intro_prefix=f"Cadastro de {new_patient.full_name} concluído com sucesso!\n\n",
        )

    # 2d) UNKNOWN NUMBER ENTRYPOINT -> ASK EXISTING PATIENT vs NEW PATIENT
    if not patients:
        session.state = "unknown_choose_type"
        session.context_json = None
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            body_text=(
                f"Olá! Bem-vindo(a) à {clinic.name}.\n\n"
                "Não encontrei este número de WhatsApp no nosso sistema. "
                "Você já é paciente da clínica ou é seu primeiro contato?"
            ),
            quick_replies=["Já sou paciente", "Sou paciente novo", "Falar com secretária"],
        )
        db.commit()
        return [inbound, reply]

    # 3) DISAMBIGUATION STATE (Shared family phone)
    if session.state == "awaiting_patient_disambiguation" and session.context_json:
        ctx = json.loads(session.context_json)
        candidates = ctx.get("candidates", [])
        chosen = None
        if clean_text.isdigit():
            idx = int(clean_text) - 1
            if 0 <= idx < len(candidates):
                chosen = candidates[idx]
        if not chosen:
            for c in candidates:
                if c["name"].lower() in lower or lower in c["name"].lower():
                    chosen = c
                    break

        if not chosen:
            names = [c["name"] for c in candidates]
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Não identifiquei a escolha. Por favor, selecione o nome do paciente abaixo:",
                quick_replies=names,
            )
            db.commit()
            return [inbound, reply]

        patient_obj = db.get(Patient, chosen["id"])
        session.active_patient_id = patient_obj.id if patient_obj else None
        pending_action = ctx.get("pending_action")
        session.state = "idle"
        session.context_json = None

        if pending_action == "attach_exam" and patient_obj:
            file_bytes = storage.read_bytes(ctx["temp_key"])
            next_appt_p = find_next_active_appointment(db, clinic.id, patient_obj.id)
            target_doc_p = (
                db.get(User, next_appt_p.doctor_id)
                if next_appt_p
                else _resolve_target_doctor(db, clinic.id, session, patient_obj, doctor)
            ) or doctor
            doc, extracted_count, _ = _ingest_exam_for_patient(
                db,
                clinic=clinic,
                patient=patient_obj,
                file_name=ctx["file_name"],
                mime_type=ctx["mime_type"],
                content=file_bytes,
                source_wamid=ctx["source_wamid"],
                doctor_id=target_doc_p.id,
            )
            post_buttons = (
                ["Reagendar consulta", "Tudo certo, obrigado"]
                if next_appt_p
                else ["Agendar consulta", "Tudo certo, obrigado"]
            )
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                patient_id=patient_obj.id,
                body_text=(
                    f"Perfeito! Vinculei o exame '{ctx['file_name']}' à ficha de {patient_obj.full_name} "
                    f"para {target_doc_p.full_name} ({extracted_count} resultados extraídos para conferência médica)."
                ),
                quick_replies=post_buttons,
            )
            db.commit()
            return [inbound, reply]

        if pending_action == "booking" and patient_obj:
            return _present_booking_slots(db, clinic, doctor, session, patient_obj, phone_e164, inbound)

        if pending_action == "record_vital" and patient_obj:
            return _save_vital_and_reply(
                db,
                clinic,
                doctor,
                session,
                patient_obj,
                phone_e164,
                inbound,
                ctx["vital"],
                ctx.get("raw_text", clean_text),
            )

    # 3b) CHOOSE DOCTOR STATE (Multi-doctor clinic routing)
    if session.state == "choose_doctor" and session.context_json and active_patient:
        ctx = json.loads(session.context_json)
        doctors_list = ctx.get("doctors", [])
        chosen_doc_info = None
        if clean_text.isdigit():
            idx = int(clean_text) - 1
            if 0 <= idx < len(doctors_list):
                chosen_doc_info = doctors_list[idx]
        if not chosen_doc_info:
            for d_info in doctors_list:
                if (
                    d_info["label"].lower() == lower
                    or d_info["name"].lower() in lower
                    or lower in d_info["label"].lower()
                ):
                    chosen_doc_info = d_info
                    break

        if not chosen_doc_info:
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                patient_id=active_patient.id,
                body_text="Não identifiquei o médico escolhido. Por favor, selecione uma opção abaixo:",
                quick_replies=[d["label"] for d in doctors_list],
            )
            db.commit()
            return [inbound, reply]

        chosen_doc = db.get(User, chosen_doc_info["id"]) or doctor
        session.selected_doctor_id = chosen_doc.id
        if not active_patient.primary_doctor_id:
            active_patient.primary_doctor_id = chosen_doc.id
        session.state = "idle"
        session.context_json = None

        if ctx.get("next_action") == "booking":
            return _present_booking_slots(
                db,
                clinic,
                chosen_doc,
                session,
                active_patient,
                phone_e164,
                inbound,
                appt_type=ctx.get("appt_type", "consulta"),
            )

        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id,
            body_text=(
                f"Perfeito! Seu atendimento agora está direcionado para **{chosen_doc.full_name}** "
                f"({chosen_doc.specialty or 'Clínica'}).\n\nComo posso ajudar?"
            ),
            quick_replies=["Agendar consulta", "Enviar exame PDF", "Falar com secretária"],
        )
        db.commit()
        return [inbound, reply]

    # 4) SLOT SELECTION STATE
    if session.state == "booking_choose_slot" and session.context_json and active_patient:
        ctx = json.loads(session.context_json)
        slot_doctor = db.get(User, ctx.get("doctor_id")) if ctx.get("doctor_id") else _resolve_target_doctor(db, clinic.id, session, active_patient, doctor)
        slot_doctor = slot_doctor or doctor
        offered = ctx.get("slots", [])
        chosen_slot = None
        if clean_text.isdigit():
            idx = int(clean_text) - 1
            if 0 <= idx < len(offered):
                chosen_slot = offered[idx]
        if not chosen_slot:
            for slot in offered:
                if slot["label"].lower() == lower or lower in slot["label"].lower():
                    chosen_slot = slot
                    break

        if "cancelar" in lower or "voltar" in lower:
            session.state = "idle"
            session.context_json = None
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                patient_id=active_patient.id,
                body_text="Tudo bem, cancelei o fluxo de agendamento. Como posso ajudar?",
                quick_replies=["Agendar consulta", "Confirmar próxima consulta"],
            )
            db.commit()
            return [inbound, reply]

        if chosen_slot:
            starts_at = datetime.fromisoformat(chosen_slot["starts_at"])
            reschedule_id = ctx.get("reschedule_appointment_id")
            try:
                appt = book_appointment(
                    db,
                    clinic_id=clinic.id,
                    doctor_id=slot_doctor.id,
                    patient_id=active_patient.id,
                    starts_at=starts_at,
                    appointment_type=ctx.get("appointment_type", "consulta"),
                    source="whatsapp_ai",
                )

                # If rescheduling, cancel the previous appointment and offer freed slot to waitlist!
                is_reschedule = False
                if reschedule_id:
                    old_appt = db.get(Appointment, reschedule_id)
                    if old_appt and old_appt.clinic_id == clinic.id and old_appt.id != appt.id:
                        old_start = old_appt.starts_at
                        old_appt.status = "cancelled"
                        is_reschedule = True
                        offer_freed_slot_to_waitlist(
                            db,
                            clinic=clinic,
                            doctor=slot_doctor,
                            freed_starts_at=old_start,
                            exclude_patient_id=active_patient.id,
                        )

                # If patient had a pending notified follow-up, mark it booked
                pending_fu = db.scalar(
                    select(FollowUpPlan)
                    .where(
                        FollowUpPlan.clinic_id == clinic.id,
                        FollowUpPlan.patient_id == active_patient.id,
                        FollowUpPlan.status.in_(["scheduled_wait", "notified"]),
                    )
                    .order_by(FollowUpPlan.target_date.asc())
                )
                if pending_fu and ctx.get("appointment_type") == "retorno":
                    pending_fu.status = "booked"
                    pending_fu.booked_appointment_id = appt.id

                session.state = "idle"
                session.context_json = None
                headline = (
                    f"Sua consulta foi reagendada com sucesso para {active_patient.full_name}!"
                    if is_reschedule
                    else f"Consulta agendada com sucesso para {active_patient.full_name}!"
                )
                reply = save_outbound_message(
                    db,
                    clinic_id=clinic.id,
                    phone_e164=phone_e164,
                    patient_id=active_patient.id,
                    body_text=(
                        f"{headline}\n\n"
                        f"Médico: {slot_doctor.full_name}\n"
                        f"Data/Horário: {chosen_slot['label']}\n\n"
                        "Você receberá alertas automáticos antes da consulta. Se já tiver exames recentes, "
                        "pode enviar o PDF ou foto por aqui mesmo. Qualquer dúvida, é só chamar!"
                    ),
                    quick_replies=["Enviar exame PDF", "Reagendar consulta", "Tudo certo, obrigado"],
                )
                db.commit()
                return [inbound, reply]
            except ValueError as err:
                reply = save_outbound_message(
                    db,
                    clinic_id=clinic.id,
                    phone_e164=phone_e164,
                    patient_id=active_patient.id,
                    body_text=str(err),
                )
                db.commit()
                return [inbound, reply]

    # 4b) SMART WAITLIST OFFER RESPONSE
    if session.state == "waitlist_offer" and session.context_json and active_patient:
        ctx = json.loads(session.context_json)
        entry_id = ctx.get("waitlist_entry_id")
        entry = db.get(WaitlistEntry, entry_id) if entry_id else None
        if any(kw in lower for kw in ["aceitar", "sim", "quero", "pode agendar"]):
            slot_iso = ctx.get("slot_starts_at")
            slot_label = ctx.get("slot_label", "horário liberado")
            wl_doc = db.get(User, ctx.get("doctor_id")) if ctx.get("doctor_id") else None
            wl_doc = wl_doc or (db.get(User, entry.doctor_id) if entry else None) or doctor
            try:
                starts_at = datetime.fromisoformat(slot_iso)
                appt = book_appointment(
                    db,
                    clinic_id=clinic.id,
                    doctor_id=wl_doc.id,
                    patient_id=active_patient.id,
                    starts_at=starts_at,
                    appointment_type="consulta",
                    source="waitlist_auto",
                    notes="Encaixe automático pela Lista de Espera via WhatsApp.",
                )
                appt.status = "confirmed"
                if entry:
                    entry.status = "booked"
                session.state = "idle"
                session.context_json = None
                reply = save_outbound_message(
                    db,
                    clinic_id=clinic.id,
                    phone_e164=phone_e164,
                    patient_id=active_patient.id,
                    body_text=(
                        f"Vaga garantida para {active_patient.full_name}!\n\n"
                        f"Consulta confirmada com {wl_doc.full_name} em {slot_label}.\n"
                        "Se já tiver exames recentes, pode enviar o PDF ou foto por aqui mesmo."
                    ),
                    quick_replies=["Enviar exame PDF", "Tudo certo, obrigado"],
                )
                db.commit()
                return [inbound, reply]
            except ValueError:
                if entry and entry.status == "offered":
                    entry.status = "waiting"
                session.state = "idle"
                session.context_json = None
                reply = save_outbound_message(
                    db,
                    clinic_id=clinic.id,
                    phone_e164=phone_e164,
                    patient_id=active_patient.id,
                    body_text=(
                        "Outro paciente acabou de confirmar essa vaga poucos instantes antes. "
                        "Você continua com prioridade na nossa lista de espera para a próxima liberação!"
                    ),
                    quick_replies=["Agendar consulta"],
                )
                db.commit()
                return [inbound, reply]
        else:
            if entry and entry.status == "offered":
                entry.status = "waiting"
            session.state = "idle"
            session.context_json = None
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                patient_id=active_patient.id,
                body_text="Sem problemas! Você permanece na lista de espera e avisaremos na próxima vaga disponível.",
            )
            db.commit()
            return [inbound, reply]

    # 4c) HOME VITAL DIARY CAPTURE (Blood Pressure / Capillary Glucose / Weight)
    vital_parsed = _try_parse_vital_message(clean_text)
    if vital_parsed and patients:
        target = active_patient or (patients[0] if len(patients) == 1 else None)
        if not target:
            session.state = "awaiting_patient_disambiguation"
            session.context_json = json.dumps(
                {
                    "pending_action": "record_vital",
                    "vital": vital_parsed,
                    "raw_text": clean_text,
                    "candidates": [{"id": p.id, "name": p.full_name} for p in patients],
                },
                ensure_ascii=False,
            )
            names = [p.full_name for p in patients]
            lines = "\n".join(f"{idx + 1}. {name}" for idx, name in enumerate(names))
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text=f"Recebi seu registro ({vital_parsed['display']}). Para qual paciente devo anotar no diário?\n\n{lines}",
                quick_replies=names,
            )
            db.commit()
            return [inbound, reply]
        return _save_vital_and_reply(db, clinic, doctor, session, target, phone_e164, inbound, vital_parsed, clean_text)

    # 5) INTENT ROUTING (Idle / General)
    if any(kw in lower for kw in ["tudo certo", "obrigado", "obrigada", "valeu", "encerrar", "sair", "tchau", "até logo", "ate logo"]):
        first_name = f", {active_patient.full_name.split()[0]}" if active_patient else ""
        session.state = "idle"
        session.context_json = None
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            body_text=(
                f"Perfeito{first_name}! Tudo certo por aqui. "
                "Qualquer dúvida antes da consulta ou se precisar reagendar, é só mandar uma mensagem. Até breve!"
            ),
        )
        db.commit()
        return [inbound, reply]

    if any(kw in lower for kw in ["enviar exame", "mandar exame", "anexar exame", "enviar pdf", "enviar foto"]):
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            body_text=(
                "Perfeito! Para enviar seus exames pelo WhatsApp:\n"
                "• Toque no ícone de **clipe (📎)** para anexar o PDF, ou na **câmera (📷)** para tirar uma foto nítida do laudo.\n\n"
                "Assim que você enviar aqui na conversa, o arquivo entra automaticamente na ficha do seu médico!"
            ),
        )
        db.commit()
        return [inbound, reply]

    if any(kw in lower for kw in ["trocar medico", "trocar médico", "outro medico", "outro médico", "escolher medico", "escolher médico"]):
        target_p = active_patient or patients[0]
        return _ask_choose_doctor(
            db,
            clinic=clinic,
            session=session,
            patient=target_p,
            phone_e164=phone_e164,
            inbound=inbound,
            next_action="select_only",
        )

    if any(kw in lower for kw in ["reagendar", "remarcar", "agendar", "marcar", "horario", "horário", "retorno"]):
        is_reschedule_intent = any(kw in lower for kw in ["reagendar", "remarcar"])
        appt_type = "retorno" if "retorno" in lower else "consulta"
        if len(patients) > 1 and not active_patient:
            session.state = "awaiting_patient_disambiguation"
            session.context_json = json.dumps(
                {
                    "pending_action": "booking",
                    "appointment_type": appt_type,
                    "candidates": [{"id": p.id, "name": p.full_name} for p in patients],
                },
                ensure_ascii=False,
            )
            names = [p.full_name for p in patients]
            lines = "\n".join(f"{idx + 1}. {name}" for idx, name in enumerate(names))
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text=f"Para qual paciente você gostaria de agendar?\n\n{lines}",
                quick_replies=names,
            )
            db.commit()
            return [inbound, reply]

        target_p = active_patient or patients[0]
        existing_appt = find_next_active_appointment(db, clinic.id, target_p.id) if is_reschedule_intent else None
        target_doc = (
            db.get(User, existing_appt.doctor_id)
            if existing_appt
            else _resolve_target_doctor(db, clinic.id, session, target_p, doctor)
        ) or doctor
        clinic_docs = _get_clinic_doctors(db, clinic.id)
        if not existing_appt and len(clinic_docs) > 1 and not session.selected_doctor_id and not target_p.primary_doctor_id:
            return _ask_choose_doctor(
                db,
                clinic=clinic,
                session=session,
                patient=target_p,
                phone_e164=phone_e164,
                inbound=inbound,
                next_action="booking",
                appt_type=appt_type,
            )

        reschedule_prefix = "Vamos reagendar sua consulta (o horário atual será liberado automaticamente).\n\n" if existing_appt else ""
        return _present_booking_slots(
            db,
            clinic,
            target_doc,
            session,
            target_p,
            phone_e164,
            inbound,
            appt_type=appt_type,
            intro_prefix=reschedule_prefix,
            reschedule_appointment_id=existing_appt.id if existing_appt else None,
        )

    if any(kw in lower for kw in ["confirmar", "confirmo", "sim, confirmo"]):
        target = active_patient or (patients[0] if patients else None)
        next_appt = find_next_active_appointment(db, clinic.id, target.id) if target else None
        if next_appt and target:
            next_appt.status = "confirmed"
            dt_brt = next_appt.starts_at.astimezone(BRT) if next_appt.starts_at.tzinfo else next_appt.starts_at
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                patient_id=target.id,
                body_text=(
                    f"Presença confirmada para {target.full_name} em {dt_brt.strftime('%d/%m às %H:%M')} com {doctor.full_name}!\n\n"
                    "Se quiser adiantar seus exames recentes, basta enviar o PDF ou foto aqui mesmo que já entra na ficha do médico."
                ),
                quick_replies=["Enviar exame PDF"],
            )
        else:
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Não encontrei uma consulta pendente de confirmação. Deseja agendar um novo horário?",
                quick_replies=["Agendar consulta"],
            )
        db.commit()
        return [inbound, reply]

    if any(
        kw in lower
        for kw in [
            "cancelar",
            "desmarcar",
            "desistir",
            "nao vou poder",
            "não vou poder",
            "nao consigo ir",
            "não consigo ir",
            "nao poderei",
            "não poderei",
        ]
    ):
        target = active_patient or (patients[0] if patients else None)
        next_appt = find_next_active_appointment(db, clinic.id, target.id) if target else None
        if next_appt and target:
            freed_start = next_appt.starts_at
            appt_doctor = db.get(User, next_appt.doctor_id) or doctor
            next_appt.status = "cancelled"
            offered_count = offer_freed_slot_to_waitlist(
                db, clinic=clinic, doctor=appt_doctor, freed_starts_at=freed_start, exclude_patient_id=target.id
            )
            wl_note = (
                f" (Avisamos automaticamente {offered_count} paciente(s) da lista de espera sobre a vaga liberada.)"
                if offered_count > 0
                else ""
            )
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                patient_id=target.id,
                body_text=(
                    f"Consulta de {target.full_name} cancelada e horário liberado na agenda.{wl_note} "
                    "Quando quiser remarcar, é só chamar!"
                ),
                quick_replies=["Agendar consulta"],
            )
        else:
            reply = save_outbound_message(
                db,
                clinic_id=clinic.id,
                phone_e164=phone_e164,
                body_text="Não encontrei consulta ativa para cancelar.",
                quick_replies=["Agendar consulta"],
            )
        db.commit()
        return [inbound, reply]

    if "secretaria" in lower or "secretária" in lower or "humano" in lower:
        session.state = "human_handoff"
        session.handoff_reason = "Solicitação direta do paciente"
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            body_text="Transferi seu atendimento para nossa secretária. Em breve alguém da equipe responde por aqui.",
        )
        db.commit()
        return [inbound, reply]

    # Default menu
    greeting_name = f", {active_patient.full_name.split()[0]}" if active_patient else ""
    reply = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone_e164,
        patient_id=active_patient.id if active_patient else None,
        body_text=(
            f"Olá{greeting_name}! Sou a assistente administrativa da {clinic.name}.\n\n"
            "Posso ajudar você com:\n"
            "• Agendar ou remarcar consulta\n"
            "• Confirmar presença\n"
            "• Receber seus exames (basta enviar o PDF ou foto aqui)\n\n"
            "Aviso LGPD: este canal não realiza diagnóstico nem atende emergências."
        ),
        quick_replies=["Agendar consulta", "Confirmar próxima consulta", "Falar com secretária"],
    )
    db.commit()
    return [inbound, reply]


def _present_booking_slots(
    db: Session,
    clinic: Clinic,
    doctor: User,
    session: ConversationSession,
    patient: Patient,
    phone_e164: str,
    inbound: WhatsAppMessage,
    appt_type: str = "consulta",
    intro_prefix: str = "",
    reschedule_appointment_id: Optional[str] = None,
) -> List[WhatsAppMessage]:
    slots = list_available_slots(db, clinic_id=clinic.id, doctor_id=doctor.id, days_ahead=7, limit=4)
    if not slots:
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=patient.id,
            body_text=f"{intro_prefix}No momento não há horários livres nos próximos 7 dias. Vou encaminhar para a secretária encaixar na lista de espera.",
        )
        session.state = "human_handoff"
        db.commit()
        return [inbound, reply]

    serialized = [{"starts_at": s["starts_at"].isoformat(), "label": s["label"]} for s in slots]
    session.state = "booking_choose_slot"
    session.active_patient_id = patient.id
    session.selected_doctor_id = doctor.id
    session.context_json = json.dumps(
        {
            "slots": serialized,
            "appointment_type": appt_type,
            "doctor_id": doctor.id,
            "reschedule_appointment_id": reschedule_appointment_id,
        },
        ensure_ascii=False,
    )

    lines = "\n".join(f"{idx + 1}. {s['label']}" for idx, s in enumerate(serialized))
    reply = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone_e164,
        patient_id=patient.id,
        body_text=(
            f"{intro_prefix}Horários disponíveis com {doctor.full_name} para {patient.full_name}:\n\n"
            f"{lines}\n\nEscolha uma opção abaixo:"
        ),
        quick_replies=[s["label"] for s in serialized],
    )
    db.commit()
    return [inbound, reply]


def _send_reminder_message(
    db: Session,
    clinic: Clinic,
    doctor: User,
    rem: AppointmentReminder,
    appt: Appointment,
    patient: Patient,
) -> Optional[WhatsAppMessage]:
    phone = get_primary_phone(db, patient.id)
    if not phone:
        return None

    dt_brt = _as_utc(appt.starts_at).astimezone(BRT)
    appt_doctor = db.get(User, appt.doctor_id) or doctor
    if rem.reminder_type in ("confirm_24h", "confirm_48h"):
        body = (
            f"Lembrete de consulta — {clinic.name}\n\n"
            f"Olá! A consulta de {patient.full_name} com {appt_doctor.full_name} está marcada para "
            f"{dt_brt.strftime('%d/%m às %H:%M')}.\n\n"
            "Podemos confirmar presença? Se já tiver exames recentes, pode enviar o PDF ou foto por aqui mesmo!"
        )
    else:
        body = (
            f"Alerta de consulta próxima — {clinic.name}\n\n"
            f"Lembrando da consulta de {patient.full_name} em {dt_brt.strftime('%d/%m às %H:%M')} com {appt_doctor.full_name}."
        )

    out = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone,
        patient_id=patient.id,
        message_type="template",
        body_text=body,
        quick_replies=["Sim, confirmo", "Reagendar consulta", "Cancelar consulta"],
    )
    rem.status = "sent"
    rem.sent_at = utc_now()
    rem.wamid = out.wamid
    return out


def dispatch_single_reminder(
    db: Session,
    clinic: Clinic,
    doctor: User,
    rem: AppointmentReminder,
) -> WhatsAppMessage:
    """Manually trigger a specific reminder immediately from the clinic panel."""
    appt = db.get(Appointment, rem.appointment_id)
    if not appt or appt.clinic_id != clinic.id or appt.status in ("cancelled", "completed"):
        raise ValueError("Consulta já cancelada ou concluída — alerta não enviado.")
    patient = db.get(Patient, appt.patient_id)
    if not patient:
        raise ValueError("Paciente não encontrado.")
    msg = _send_reminder_message(db, clinic, doctor, rem, appt, patient)
    if not msg:
        raise ValueError("Paciente sem número de WhatsApp cadastrado.")
    db.commit()
    return msg


def dispatch_pending_reminders(
    db: Session,
    clinic: Clinic,
    doctor: User,
    *,
    force_all: bool = True,
    respect_quiet_hours: bool = False,
) -> int:
    """
    Dispatch pending appointment reminders idempotently.
    - force_all=True: manual trigger from panel (sends pending reminders for active appointments immediately).
    - force_all=False: automatic background worker (only sends when scheduled_for <= now, skips already-confirmed,
      and respects 08:00-20:00 BRT quiet hours).
    """
    now_utc = utc_now()
    now_brt = now_utc.astimezone(BRT)
    if respect_quiet_hours and not (8 <= now_brt.hour < 20):
        return 0

    reminders = db.scalars(
        select(AppointmentReminder)
        .where(
            AppointmentReminder.clinic_id == clinic.id,
            AppointmentReminder.status == "pending",
        )
        .order_by(AppointmentReminder.scheduled_for.asc())
        .limit(20)
    ).all()

    sent_count = 0
    for rem in reminders:
        appt = db.get(Appointment, rem.appointment_id)
        if not appt or appt.status not in ("scheduled", "confirmed"):
            rem.status = "cancelled"
            continue

        if not force_all:
            if appt.status == "confirmed":
                rem.status = "skipped"
                continue
            if _as_utc(rem.scheduled_for) > now_utc:
                continue

        patient = db.get(Patient, appt.patient_id)
        if not patient:
            continue

        if _send_reminder_message(db, clinic, doctor, rem, appt, patient):
            sent_count += 1

    db.commit()
    return sent_count


def run_automated_scheduler_cycle(db: Session) -> dict:
    """Background worker cycle: auto-send due 24h appointment reminders & due follow-up invites (08h-20h BRT)."""
    now_brt = utc_now().astimezone(BRT)
    if not (8 <= now_brt.hour < 20):
        return {"reminders_sent": 0, "followups_sent": 0}

    active_clinics = db.scalars(select(Clinic).where(Clinic.active.is_(True))).all()
    total_rems = 0
    total_fus = 0
    today = now_brt.date()

    for clinic in active_clinics:
        primary_doc = db.scalar(
            select(User)
            .where(User.clinic_id == clinic.id, User.role.in_(["owner", "doctor"]), User.active.is_(True))
            .order_by(User.created_at.asc())
            .limit(1)
        )
        if not primary_doc:
            continue

        total_rems += dispatch_pending_reminders(
            db, clinic, primary_doc, force_all=False, respect_quiet_hours=True
        )

        due_fus = db.scalars(
            select(FollowUpPlan).where(
                FollowUpPlan.clinic_id == clinic.id,
                FollowUpPlan.status == "scheduled_wait",
            )
        ).all()
        for fu in due_fus:
            trigger_date = fu.target_date - timedelta(days=fu.notify_days_before or 10)
            if trigger_date <= today:
                try:
                    dispatch_follow_up_reminder(db, clinic, primary_doc, fu)
                    total_fus += 1
                except Exception:
                    continue

    return {"reminders_sent": total_rems, "followups_sent": total_fus}


def dispatch_follow_up_reminder(db: Session, clinic: Clinic, doctor: User, follow_up: FollowUpPlan) -> WhatsAppMessage:
    """Proactively notify a patient on WhatsApp that their scheduled follow-up is approaching."""
    patient = db.get(Patient, follow_up.patient_id)
    if not patient:
        raise ValueError("Paciente não encontrado.")
    phone = get_primary_phone(db, patient.id)
    if not phone:
        raise ValueError("Paciente sem telefone cadastrado.")

    fu_doctor = db.get(User, follow_up.doctor_id) or doctor
    exams_note = (
        f"\nExames de controle solicitados: {follow_up.expected_exams_text}"
        if follow_up.expected_exams_text
        else ""
    )
    body = (
        f"Retorno programado — {clinic.name}\n\n"
        f"Olá! O retorno de {patient.full_name} com {fu_doctor.full_name} está previsto para "
        f"{follow_up.target_date.strftime('%d/%m/%Y')}.{exams_note}\n\n"
        "Quer ver os horários disponíveis para agendar agora?"
    )
    msg = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone,
        patient_id=patient.id,
        message_type="template",
        body_text=body,
        quick_replies=["Agendar retorno", "Falar com secretária"],
    )
    follow_up.status = "notified"
    follow_up.notified_at = utc_now()
    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="system",
        actor_id="followup_scheduler",
        action="notify_followup_whatsapp",
        resource_type="follow_up_plan",
        resource_id=follow_up.id,
    )
    db.commit()
    return msg


def _detect_period(text_lower: str) -> str:
    if "jejum" in text_lower:
        return "jejum"
    if any(k in text_lower for k in ["pos", "pós", "depois", "almoco", "almoço", "jantar"]):
        return "pos_prandial"
    if "manh" in text_lower:
        return "manha"
    if "tarde" in text_lower:
        return "tarde"
    if "noite" in text_lower:
        return "noite"
    return "geral"


def _try_parse_vital_message(text: str) -> Optional[dict]:
    """Parse natural Brazilian Portuguese blood pressure, capillary glucose, or weight logs."""
    low = text.lower()
    period = _detect_period(low)

    # Blood Pressure: "pressão 13 por 8", "PA 130/80", "pressao 14x9"
    if any(k in low for k in ["pressao", "pressão", "pa ", "pa:", "pa="]):
        m = re.search(r"(\d{2,3})\s*(?:por|/|x)\s*(\d{1,3})", low)
        if m:
            sys_v = int(m.group(1))
            dia_v = int(m.group(2))
            # Normalize Brazilian shorthand: "13 por 8" -> 130/80 mmHg
            if sys_v < 30:
                sys_v *= 10
            if dia_v < 25:
                dia_v *= 10
            if 60 <= sys_v <= 260 and 30 <= dia_v <= 160:
                alert = "emergency" if (sys_v >= 180 or dia_v >= 110) else ("attention" if (sys_v >= 140 or dia_v >= 90) else "normal")
                return {
                    "metric_type": "blood_pressure",
                    "systolic": sys_v,
                    "diastolic": dia_v,
                    "value_numeric": float(sys_v),
                    "unit": "mmHg",
                    "period": period,
                    "alert_flag": alert,
                    "display": f"Pressão Arterial {sys_v}x{dia_v} mmHg",
                }

    # Capillary Glucose: "glicemia 112", "glicose jejum 118", "dextro 145"
    if any(k in low for k in ["glicemia", "glicose", "dextro", "hgt"]):
        m = re.search(r"(?:glicemia|glicose|dextro|hgt)[^\d]{0,25}(\d{2,3}(?:[.,]\d+)?)", low)
        if m:
            val = float(m.group(1).replace(",", "."))
            if 25 <= val <= 600:
                alert = "emergency" if (val < 70 or val >= 300) else ("attention" if val >= 140 else "normal")
                return {
                    "metric_type": "glucose",
                    "systolic": None,
                    "diastolic": None,
                    "value_numeric": val,
                    "unit": "mg/dL",
                    "period": period,
                    "alert_flag": alert,
                    "display": f"Glicemia {val:.0f} mg/dL ({period})",
                }

    # Weight: "peso 74,5"
    if "peso" in low:
        m = re.search(r"peso[^\d]{0,15}(\d{2,3}(?:[.,]\d+)?)", low)
        if m:
            val = float(m.group(1).replace(",", "."))
            if 20 <= val <= 300:
                return {
                    "metric_type": "weight",
                    "systolic": None,
                    "diastolic": None,
                    "value_numeric": val,
                    "unit": "kg",
                    "period": period,
                    "alert_flag": "normal",
                    "display": f"Peso {val:.1f} kg",
                }

    return None


def _save_vital_and_reply(
    db: Session,
    clinic: Clinic,
    doctor: User,
    session: ConversationSession,
    patient: Patient,
    phone_e164: str,
    inbound: WhatsAppMessage,
    vital: dict,
    raw_text: str,
) -> List[WhatsAppMessage]:
    log = PatientVitalLog(
        clinic_id=clinic.id,
        patient_id=patient.id,
        metric_type=vital["metric_type"],
        systolic=vital["systolic"],
        diastolic=vital["diastolic"],
        value_numeric=vital["value_numeric"],
        unit=vital["unit"],
        period=vital["period"],
        alert_flag=vital["alert_flag"],
        raw_message=raw_text[:240],
    )
    db.add(log)
    db.flush()

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="patient",
        actor_id=patient.id,
        action="record_vital_whatsapp",
        resource_type="patient_vital_log",
        resource_id=log.id,
    )

    if vital["alert_flag"] == "emergency":
        session.state = "human_handoff"
        session.handoff_reason = f"Registro domiciliar em faixa de alerta crítico ({vital['display']})"
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=patient.id,
            body_text=(
                f"Anotei o registro ({vital['display']}) na ficha de {patient.full_name}.\n\n"
                "ATENÇÃO: Esse valor está fora da faixa habitual de segurança. Este canal é administrativo e não atende emergências — "
                "se houver sintomas ou persistência, procure imediatamente um pronto-socorro ou ligue 192. "
                "Nossa equipe também foi sinalizada."
            ),
        )
    else:
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=patient.id,
            body_text=(
                f"Registrado no diário de {patient.full_name}: {vital['display']}!\n"
                f"As médias serão exibidas automaticamente para o(a) {doctor.full_name} na próxima consulta."
            ),
            quick_replies=["Enviar exame PDF", "Agendar consulta"],
        )

    db.commit()
    return [inbound, reply]


def offer_freed_slot_to_waitlist(
    db: Session,
    *,
    clinic: Clinic,
    doctor: User,
    freed_starts_at: datetime,
    exclude_patient_id: Optional[str] = None,
    max_offers: int = 3,
) -> int:
    """Proactively offer a newly cancelled appointment slot to waiting patients via WhatsApp."""
    dt_brt = freed_starts_at.astimezone(BRT) if freed_starts_at.tzinfo else freed_starts_at.replace(tzinfo=BRT)
    slot_label = f"{dt_brt.strftime('%d/%m às %H:%M')}"

    waiting_entries = db.scalars(
        select(WaitlistEntry)
        .where(
            WaitlistEntry.clinic_id == clinic.id,
            WaitlistEntry.doctor_id == doctor.id,
            WaitlistEntry.status == "waiting",
        )
        .order_by(WaitlistEntry.created_at.asc())
        .limit(max_offers)
    ).all()

    offered = 0
    for entry in waiting_entries:
        if exclude_patient_id and entry.patient_id == exclude_patient_id:
            continue
        patient = db.get(Patient, entry.patient_id)
        if not patient:
            continue
        phone = get_primary_phone(db, patient.id)
        if not phone:
            continue

        session = _get_or_create_session(db, clinic.id, phone)
        session.state = "waitlist_offer"
        session.active_patient_id = patient.id
        session.context_json = json.dumps(
            {
                "waitlist_entry_id": entry.id,
                "doctor_id": doctor.id,
                "slot_starts_at": dt_brt.isoformat(),
                "slot_label": slot_label,
            },
            ensure_ascii=False,
        )

        entry.status = "offered"
        entry.offered_slot_starts_at = dt_brt
        entry.offered_at = utc_now()

        save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone,
            patient_id=patient.id,
            message_type="template",
            body_text=(
                f"Vaga liberada na Lista de Espera — {clinic.name}\n\n"
                f"Olá! Surgiu um horário livre com {doctor.full_name} em {slot_label} "
                f"para {patient.full_name}.\n\n"
                "Deseja adiantar a consulta para esse horário? (Vaga garantida por ordem de confirmação)"
            ),
            quick_replies=["Aceitar vaga", "Aguardar outra data"],
        )
        record_audit(
            db,
            clinic_id=clinic.id,
            actor_type="system",
            actor_id="waitlist_engine",
            action="offer_waitlist_slot_whatsapp",
            resource_type="waitlist_entry",
            resource_id=entry.id,
        )
        offered += 1

    return offered


def handle_inbound_audio(
    db: Session,
    *,
    clinic: Clinic,
    doctor: User,
    phone_e164: str,
    audio_bytes: bytes,
    mime_type: str = "audio/ogg",
    wamid: Optional[str] = None,
    simulated_transcript: Optional[str] = None,
) -> List[WhatsAppMessage]:
    """
    Transcribe patient WhatsApp voice note and feed it into the exact same hybrid state machine.
    If audio cannot be transcribed (e.g., Gemini key not configured for raw mic audio), transfer cleanly to human inbox.
    """
    transcript, _engine = transcribe_audio_bytes(
        content=audio_bytes,
        mime_type=mime_type,
        simulated_transcript=simulated_transcript,
    )
    if not transcript:
        session = _get_or_create_session(db, clinic.id, phone_e164)
        patients = _get_patients_for_phone(db, clinic.id, phone_e164)
        active_patient = patients[0] if len(patients) == 1 else None
        inbound = WhatsAppMessage(
            clinic_id=clinic.id,
            wamid=wamid or _new_wamid("aud"),
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            direction="inbound",
            message_type="audio",
            body_text="🎙️ Áudio recebido (transcrição automática requer GEMINI_API_KEY configurada).",
        )
        db.add(inbound)
        session.state = "human_handoff"
        session.handoff_reason = "Áudio recebido — encaminhado para equipe humana (IA de voz não configurada)"
        reply = save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=active_patient.id if active_patient else None,
            body_text=(
                "Recebi seu áudio! Encaminhei agora mesmo para nossa recepção ouvir e responder você por aqui."
            ),
        )
        db.commit()
        return [inbound, reply]

    return handle_inbound_text(
        db,
        clinic=clinic,
        doctor=doctor,
        phone_e164=phone_e164,
        text=transcript,
        wamid=wamid or _new_wamid("aud"),
        message_type="audio",
        display_body=f'🎙️ Áudio transcrito: "{transcript}"',
    )


def send_human_inbox_reply(
    db: Session,
    *,
    clinic: Clinic,
    actor_user: User,
    phone_e164: str,
    text: str,
) -> WhatsAppMessage:
    """Send a manual reply from the secretary/doctor in the Human Inbox straight to patient's WhatsApp."""
    session = _get_or_create_session(db, clinic.id, phone_e164)
    session.state = "human_handoff"
    if not session.handoff_reason:
        session.handoff_reason = f"Atendimento assumido por {actor_user.full_name}"

    msg = save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164=phone_e164,
        patient_id=session.active_patient_id,
        message_type="text",
        body_text=f"[{actor_user.full_name}] {text.strip()}",
    )
    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="user",
        actor_id=actor_user.id,
        action="send_human_whatsapp_reply",
        resource_type="whatsapp_message",
        resource_id=msg.id,
    )
    db.commit()
    return msg


def resolve_human_handoff(
    db: Session,
    *,
    clinic: Clinic,
    actor_user: User,
    phone_e164: str,
    closing_message: Optional[str] = None,
) -> ConversationSession:
    """Return a WhatsApp conversation from human_handoff back to automated bot mode."""
    session = _get_or_create_session(db, clinic.id, phone_e164)
    session.state = "idle"
    session.handoff_reason = None
    session.context_json = None

    if closing_message and closing_message.strip():
        save_outbound_message(
            db,
            clinic_id=clinic.id,
            phone_e164=phone_e164,
            patient_id=session.active_patient_id,
            message_type="text",
            body_text=closing_message.strip(),
            quick_replies=["Agendar consulta", "Confirmar próxima consulta"],
        )

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="user",
        actor_id=actor_user.id,
        action="resolve_human_handoff",
        resource_type="conversation_session",
        resource_id=session.id,
    )
    db.commit()
    return session

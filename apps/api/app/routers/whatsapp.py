import json
import logging
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, get_auth_context
from app.core.config import settings
from app.core.database import get_db, set_tenant_rls_context
from app.core.security import verify_meta_signature
from app.models.domain import Clinic, ConversationSession, Patient, PatientContact, User, WhatsAppChannel, WhatsAppMessage
from app.schemas.api import (
    InboxConversationOut,
    InboxReplyIn,
    InboxResolveIn,
    SimulatorAudioPresetIn,
    SimulatorSyntheticExamIn,
    SimulatorTextIn,
    WhatsAppMessageOut,
)
from app.services.exam_parser import generate_synthetic_lab_pdf
from app.services.meta_whatsapp import meta_client
from app.services.platform_settings import decrypt_secret
from app.services.seed import ensure_seed_data
from app.services.whatsapp_engine import (
    handle_inbound_audio,
    handle_inbound_media,
    handle_inbound_text,
    resolve_human_handoff,
    send_human_inbox_reply,
)

router = APIRouter(prefix="/api", tags=["WhatsApp Oficial e Simulador"])
logger = logging.getLogger("nm_health.whatsapp_router")


def _msg_to_out(m: WhatsAppMessage) -> WhatsAppMessageOut:
    quick: List[str] = []
    if m.quick_replies_json:
        try:
            quick = json.loads(m.quick_replies_json)
        except json.JSONDecodeError:
            quick = []
    return WhatsAppMessageOut(
        id=m.id,
        wamid=m.wamid,
        phone_e164=m.phone_e164,
        patient_id=m.patient_id,
        direction=m.direction,
        message_type=m.message_type,
        body_text=m.body_text,
        attachment_document_id=m.attachment_document_id,
        quick_replies=quick,
        delivery_status=m.delivery_status,
        created_at=m.created_at,
    )


# ----------------------------------------------------------------------------
# OFFICIAL META WHATSAPP CLOUD API WEBHOOK CONTRACT (Text + Interactive + PDF/Image Media)
# ----------------------------------------------------------------------------
@router.get("/webhooks/whatsapp")
def verify_meta_webhook(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
):
    if hub_mode == "subscribe" and hub_verify_token == settings.meta_verify_token:
        return int(hub_challenge) if hub_challenge and hub_challenge.isdigit() else (hub_challenge or "ok")
    raise HTTPException(status_code=403, detail="Verify token inválido.")


@router.post("/webhooks/whatsapp")
async def receive_meta_webhook(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    if not verify_meta_signature(raw_body, x_hub_signature_256):
        raise HTTPException(status_code=403, detail="Assinatura HMAC inválida.")

    default_clinic, default_doctor = ensure_seed_data(db)
    body = json.loads(raw_body.decode("utf-8"))

    processed = 0
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            # Multi-tenant routing via Meta's metadata.phone_number_id -> WhatsAppChannel
            phone_number_id = value.get("metadata", {}).get("phone_number_id")
            channel = (
                db.scalar(
                    select(WhatsAppChannel).where(
                        WhatsAppChannel.phone_number_id == phone_number_id,
                        WhatsAppChannel.active.is_(True),
                    )
                )
                if phone_number_id
                else None
            )
            if channel:
                clinic = db.get(Clinic, channel.clinic_id) or default_clinic
                cand_doc = db.get(User, channel.default_doctor_id) if channel.default_doctor_id else None
                doctor = (
                    (cand_doc if (cand_doc and cand_doc.active) else None)
                    or db.scalar(
                        select(User)
                        .where(User.clinic_id == clinic.id, User.role.in_(["owner", "doctor"]), User.active.is_(True))
                        .limit(1)
                    )
                    or default_doctor
                )
            else:
                clinic, doctor = default_clinic, default_doctor

            channel_token = decrypt_secret(channel.access_token) if (channel and channel.access_token) else None
            set_tenant_rls_context(db, clinic.id)
            for message in value.get("messages", []):
                sender = message.get("from", "")
                if not sender.startswith("+"):
                    sender = f"+{sender}"
                wamid = message.get("id")
                msg_type = message.get("type")

                if msg_type == "text":
                    text_body = message.get("text", {}).get("body", "")
                    handle_inbound_text(db, clinic=clinic, doctor=doctor, phone_e164=sender, text=text_body, wamid=wamid)
                    processed += 1

                elif msg_type == "interactive":
                    inter = message.get("interactive", {})
                    reply_title = (
                        inter.get("button_reply", {}).get("title")
                        or inter.get("list_reply", {}).get("title")
                        or ""
                    )
                    if reply_title:
                        handle_inbound_text(
                            db, clinic=clinic, doctor=doctor, phone_e164=sender, text=reply_title, wamid=wamid
                        )
                        processed += 1

                elif msg_type == "audio":
                    audio_obj = message.get("audio", {})
                    media_id = audio_obj.get("id")
                    if media_id:
                        try:
                            audio_bytes, mime_type = meta_client.download_media(media_id, access_token=channel_token)
                            handle_inbound_audio(
                                db,
                                clinic=clinic,
                                doctor=doctor,
                                phone_e164=sender,
                                audio_bytes=audio_bytes,
                                mime_type=mime_type,
                                wamid=wamid,
                            )
                            processed += 1
                        except Exception as exc:
                            logger.warning("meta_audio_download_failed media_id=%s err=%s", media_id, type(exc).__name__)

                elif msg_type in ("document", "image"):
                    media_obj = message.get(msg_type, {})
                    media_id = media_obj.get("id")
                    caption = media_obj.get("caption", "")
                    filename = media_obj.get("filename") or (
                        f"exame_{media_id or 'whatsapp'}.pdf" if msg_type == "document" else f"foto_exame_{media_id or 'whatsapp'}.jpg"
                    )
                    if media_id:
                        try:
                            file_bytes, mime_type = meta_client.download_media(media_id, access_token=channel_token)
                            handle_inbound_media(
                                db,
                                clinic=clinic,
                                doctor=doctor,
                                phone_e164=sender,
                                file_name=filename,
                                mime_type=mime_type,
                                content=file_bytes,
                                caption=caption,
                            )
                            processed += 1
                        except Exception as exc:
                            logger.warning("meta_media_download_failed media_id=%s err=%s", media_id, type(exc).__name__)

    return {"status": "received", "processed_messages": processed}


# ----------------------------------------------------------------------------
# LOCAL WHATSAPP SIMULATOR ENDPOINTS (Authenticated portal users)
# ----------------------------------------------------------------------------
@router.get("/whatsapp/phones")
def list_simulator_phones(auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    contacts = db.scalars(select(PatientContact).where(PatientContact.clinic_id == auth.clinic.id)).all()
    grouped: dict[str, dict] = {}
    for c in contacts:
        p = db.get(Patient, c.patient_id)
        if c.phone_e164 not in grouped:
            grouped[c.phone_e164] = {"phone_e164": c.phone_e164, "patients": []}
        if p:
            grouped[c.phone_e164]["patients"].append(
                {
                    "id": p.id,
                    "full_name": p.full_name,
                    "birth_date": p.birth_date.isoformat(),
                    "relationship_type": c.relationship_type,
                }
            )
    return list(grouped.values())


@router.get("/whatsapp/messages", response_model=List[WhatsAppMessageOut])
def list_whatsapp_messages(
    phone_e164: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    msgs = db.scalars(
        select(WhatsAppMessage)
        .where(WhatsAppMessage.clinic_id == auth.clinic.id, WhatsAppMessage.phone_e164 == phone_e164)
        .order_by(WhatsAppMessage.created_at.asc())
    ).all()
    return [_msg_to_out(m) for m in msgs]


@router.get("/whatsapp/session")
def get_whatsapp_session(
    phone_e164: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    session = db.scalar(
        select(ConversationSession).where(
            ConversationSession.clinic_id == auth.clinic.id,
            ConversationSession.phone_e164 == phone_e164,
        )
    )
    if not session:
        return {"phone_e164": phone_e164, "state": "idle", "handoff_reason": None}
    return {
        "phone_e164": session.phone_e164,
        "state": session.state,
        "active_patient_id": session.active_patient_id,
        "handoff_reason": session.handoff_reason,
    }


@router.post("/whatsapp/simulate/text", response_model=List[WhatsAppMessageOut])
def simulate_whatsapp_text(
    payload: SimulatorTextIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    msgs = handle_inbound_text(
        db,
        clinic=auth.clinic,
        doctor=auth.doctor,
        phone_e164=payload.phone_e164,
        text=payload.text,
    )
    return [_msg_to_out(m) for m in msgs]


@router.post("/whatsapp/simulate/upload", response_model=List[WhatsAppMessageOut])
async def simulate_whatsapp_upload(
    phone_e164: str = Form(...),
    caption: str = Form(default=""),
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    content = await file.read()
    mime = file.content_type or "application/pdf"
    try:
        msgs = handle_inbound_media(
            db,
            clinic=auth.clinic,
            doctor=auth.doctor,
            phone_e164=phone_e164,
            file_name=file.filename or "exame.pdf",
            mime_type=mime,
            content=content,
            caption=caption,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return [_msg_to_out(m) for m in msgs]


@router.post("/whatsapp/simulate/synthetic-exam", response_model=List[WhatsAppMessageOut])
def simulate_synthetic_exam(
    payload: SimulatorSyntheticExamIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """1-click synthetic lab PDF sent via WhatsApp to test extraction & chart view."""
    today_str = date.today().strftime("%d/%m/%Y")

    if payload.scenario == "cardio_rotina":
        pdf_bytes = generate_synthetic_lab_pdf(
            patient_name="Paciente Sintético (Cardio)",
            exam_date_str=today_str,
            lab_name="Laboratório Delboni",
            page1_rows=[
                ("Glicemia de Jejum", "96", "mg/dL", "70 a 99 mg/dL"),
                ("Hemoglobina Glicada (HbA1c)", "5,6", "%", "Normal: < 5,7%"),
                ("Potássio Sérico", "4,4", "mEq/L", "3,5 a 5,1 mEq/L"),
            ],
            page2_rows=[
                ("Colesterol LDL", "148", "mg/dL", "Desejável: < 100 mg/dL"),
                ("Colesterol HDL", "38", "mg/dL", "Desejável: > 40 mg/dL"),
                ("Triglicerídeos", "212", "mg/dL", "Desejável: < 150 mg/dL"),
                ("Creatinina Sérica", "1,12", "mg/dL", "0,60 a 1,20 mg/dL"),
            ],
        )
        filename = f"Exames_Cardio_{date.today().strftime('%Y_%m_%d')}.pdf"
    else:
        pdf_bytes = generate_synthetic_lab_pdf(
            patient_name="Paciente Sintético (Endocrino)",
            exam_date_str=today_str,
            lab_name="Laboratório Fleury",
            page1_rows=[
                ("Hemoglobina Glicada (HbA1c)", "6,9", "%", "Normal: < 5,7% | Meta DM2: < 7,0%"),
                ("Glicemia de Jejum", "114", "mg/dL", "70 a 99 mg/dL"),
                ("TSH Ultrassensível", "2,85", "mUI/L", "0,40 a 4,50 mUI/L"),
                ("T4 Livre", "1,22", "ng/dL", "0,80 a 1,80 ng/dL"),
            ],
            page2_rows=[
                ("Colesterol LDL", "108", "mg/dL", "Desejável: < 100 mg/dL"),
                ("Colesterol HDL", "51", "mg/dL", "Desejável: > 40 mg/dL"),
                ("Triglicerídeos", "142", "mg/dL", "Desejável: < 150 mg/dL"),
                ("Creatinina Sérica", "0,85", "mg/dL", "0,60 a 1,20 mg/dL"),
                ("Vitamina D (25-OH)", "34", "ng/mL", "Desejável: 30 a 60 ng/mL"),
            ],
        )
        filename = f"Exames_Endocrino_{date.today().strftime('%Y_%m_%d')}.pdf"

    msgs = handle_inbound_media(
        db,
        clinic=auth.clinic,
        doctor=auth.doctor,
        phone_e164=payload.phone_e164,
        file_name=filename,
        mime_type="application/pdf",
        content=pdf_bytes,
        caption="Segue o PDF dos exames recentes para a consulta!",
    )
    return [_msg_to_out(m) for m in msgs]


# ----------------------------------------------------------------------------
# WHATSAPP AUDIO SIMULATOR (Real Mic Upload OR Preset Voice Note)
# ----------------------------------------------------------------------------
@router.post("/whatsapp/simulate/audio-preset", response_model=List[WhatsAppMessageOut])
def simulate_whatsapp_audio_preset(
    payload: SimulatorAudioPresetIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    msgs = handle_inbound_audio(
        db,
        clinic=auth.clinic,
        doctor=auth.doctor,
        phone_e164=payload.phone_e164,
        audio_bytes=b"",
        mime_type="audio/ogg",
        simulated_transcript=payload.transcript,
    )
    return [_msg_to_out(m) for m in msgs]


@router.post("/whatsapp/simulate/audio-upload", response_model=List[WhatsAppMessageOut])
async def simulate_whatsapp_audio_upload(
    phone_e164: str = Form(...),
    simulated_transcript: str = Form(default=""),
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    audio_bytes = await file.read()
    mime = file.content_type or "audio/webm"
    msgs = handle_inbound_audio(
        db,
        clinic=auth.clinic,
        doctor=auth.doctor,
        phone_e164=phone_e164,
        audio_bytes=audio_bytes,
        mime_type=mime,
        simulated_transcript=simulated_transcript or None,
    )
    return [_msg_to_out(m) for m in msgs]


# ----------------------------------------------------------------------------
# HUMAN HANDOFF INBOX (Secretary / Doctor responds directly to Patient WhatsApp)
# ----------------------------------------------------------------------------
@router.get("/inbox/conversations", response_model=List[InboxConversationOut])
def list_inbox_conversations(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    contacts = db.scalars(select(PatientContact).where(PatientContact.clinic_id == auth.clinic.id)).all()
    phones_map: dict[str, list[str]] = {}
    phone_doctor_ids: dict[str, set[str]] = {}
    for c in contacts:
        p = db.get(Patient, c.patient_id)
        phones_map.setdefault(c.phone_e164, [])
        phone_doctor_ids.setdefault(c.phone_e164, set())
        if p:
            if p.full_name not in phones_map[c.phone_e164]:
                phones_map[c.phone_e164].append(p.full_name)
            if p.primary_doctor_id:
                phone_doctor_ids[c.phone_e164].add(p.primary_doctor_id)

    sessions = db.scalars(
        select(ConversationSession).where(ConversationSession.clinic_id == auth.clinic.id)
    ).all()
    by_phone = {s.phone_e164: s for s in sessions}

    all_phones = set(phones_map.keys()) | set(by_phone.keys())
    items: List[InboxConversationOut] = []

    for phone in all_phones:
        sess = by_phone.get(phone)
        if auth.is_restricted_doctor:
            doc_match = (sess and sess.selected_doctor_id == auth.user.id) or (
                auth.user.id in phone_doctor_ids.get(phone, set())
            )
            if not doc_match:
                continue
        last_msg = db.scalar(
            select(WhatsAppMessage)
            .where(WhatsAppMessage.clinic_id == auth.clinic.id, WhatsAppMessage.phone_e164 == phone)
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(1)
        )
        state = sess.state if sess else "idle"
        sel_doc = db.get(User, sess.selected_doctor_id) if (sess and sess.selected_doctor_id) else None
        items.append(
            InboxConversationOut(
                phone_e164=phone,
                patient_names=phones_map.get(phone, ["Contato sem cadastro"]),
                active_patient_id=sess.active_patient_id if sess else None,
                selected_doctor_id=sel_doc.id if sel_doc else None,
                selected_doctor_name=sel_doc.full_name if sel_doc else None,
                state=state,
                handoff_reason=sess.handoff_reason if sess else None,
                last_message_text=last_msg.body_text if last_msg else "",
                last_message_direction=last_msg.direction if last_msg else "outbound",
                last_message_at=last_msg.created_at if last_msg else None,
                needs_human=(state == "human_handoff"),
            )
        )

    # Pin conversations needing human attention at the top, then sort by most recent message
    items.sort(
        key=lambda x: (
            0 if x.needs_human else 1,
            -(x.last_message_at.timestamp() if x.last_message_at else 0),
        )
    )
    return items


@router.post("/inbox/conversations/{phone_e164}/reply", response_model=WhatsAppMessageOut)
def inbox_human_reply(
    phone_e164: str,
    payload: InboxReplyIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    msg = send_human_inbox_reply(
        db,
        clinic=auth.clinic,
        actor_user=auth.user,
        phone_e164=phone_e164,
        text=payload.text,
    )
    return _msg_to_out(msg)


@router.post("/inbox/conversations/{phone_e164}/resolve")
def inbox_resolve_handoff(
    phone_e164: str,
    payload: InboxResolveIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    sess = resolve_human_handoff(
        db,
        clinic=auth.clinic,
        actor_user=auth.user,
        phone_e164=phone_e164,
        closing_message=payload.closing_message,
    )
    return {"phone_e164": sess.phone_e164, "state": sess.state}

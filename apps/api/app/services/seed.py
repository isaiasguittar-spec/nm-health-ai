from datetime import date, datetime, time, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hmac_lookup_hash
from app.core.storage import storage
from app.models.domain import (
    Clinic,
    DoctorSchedule,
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
)
from app.services.exam_parser import generate_synthetic_lab_pdf, parse_document_bytes
from app.services.scheduling import BRT, book_appointment
from app.services.whatsapp_engine import save_outbound_message


def ensure_seed_data(db: Session) -> tuple[Clinic, User]:
    """Populate 100% synthetic demo clinic with 2 doctors, secretary, patients, schedules, and lab PDF."""
    clinic = db.scalar(select(Clinic).limit(1))
    if clinic:
        doctor = db.scalar(
            select(User).where(User.clinic_id == clinic.id, User.role.in_(["owner", "doctor"])).limit(1)
        )
        return clinic, doctor  # type: ignore[return-value]

    clinic = Clinic(
        name="Clínica Modelo NM — Endocrinologia e Cardiologia",
        specialty_focus="Endocrinologia, Cardiologia e Clínica Médica",
        plan_tier="professional",
        whatsapp_phone_display="+55 11 98888-0000",
    )
    db.add(clinic)
    db.flush()

    from app.core.auth import generate_totp_secret, hash_password

    doctor = User(
        clinic_id=clinic.id,
        full_name="Dr. Ricardo Mendes",
        email="ricardo.mendes@clinicamodelo.example",
        password_hash=hash_password("Medico@2026"),
        mfa_secret=generate_totp_secret(),
        role="owner",
        specialty="Endocrinologia e Metabologia",
        crm="CRM-SP 123456",
        mfa_enabled=True,
    )
    doctor2 = User(
        clinic_id=clinic.id,
        full_name="Dra. Juliana Rocha",
        email="juliana.rocha@clinicamodelo.example",
        password_hash=hash_password("Cardio@2026"),
        mfa_secret=generate_totp_secret(),
        role="doctor",
        specialty="Cardiologia",
        crm="CRM-SP 654321",
        mfa_enabled=True,
    )
    secretary = User(
        clinic_id=clinic.id,
        full_name="Camila Ferreira",
        email="recepcao@clinicamodelo.example",
        password_hash=hash_password("Recepcao@2026"),
        mfa_secret=generate_totp_secret(),
        role="secretary",
        specialty="Recepção",
        mfa_enabled=True,
    )
    super_admin = User(
        clinic_id=clinic.id,
        full_name="Gestor Network Machine",
        email="admin@networkmachine.example",
        password_hash=hash_password("AdminNM@2026"),
        mfa_secret=generate_totp_secret(),
        role="super_admin",
        specialty="Gestão SaaS / Comercial",
        mfa_enabled=True,
    )
    db.add_all([doctor, doctor2, secretary, super_admin])
    db.flush()

    # Clinic's official WhatsApp channel (shared across clinic doctors)
    db.add(
        WhatsAppChannel(
            clinic_id=clinic.id,
            phone_number_id="demo-phone-number-id",
            display_phone="+55 11 98888-0000",
            default_doctor_id=None,
            active=True,
        )
    )

    # Doctor schedules: Mon-Fri 08:00-18:00 (30 min slots) for both doctors
    for doc_obj in (doctor, doctor2):
        for weekday in range(0, 5):
            db.add(
                DoctorSchedule(
                    clinic_id=clinic.id,
                    doctor_id=doc_obj.id,
                    weekday=weekday,
                    start_time=time(8, 0),
                    end_time=time(18, 0),
                    slot_duration_min=30,
                    active=True,
                )
            )

    # Synthetic patients (Maria Clara & Ana -> Dr. Ricardo; João Carlos -> Dra. Juliana)
    p1 = Patient(
        clinic_id=clinic.id,
        primary_doctor_id=doctor.id,
        full_name="Maria Clara Souza",
        birth_date=date(1972, 5, 14),
        sex="F",
        cpf_masked="***.412.890-11",
        cpf_hash=hmac_lookup_hash("11141289011"),
        allergies_text="Dipirona (urticária leve)",
        chronic_conditions_text="DM2 em acompanhamento, Hipotireoidismo",
    )
    p2 = Patient(
        clinic_id=clinic.id,
        primary_doctor_id=doctor2.id,
        full_name="João Carlos Souza",
        birth_date=date(1946, 9, 22),
        sex="M",
        cpf_masked="***.734.221-09",
        cpf_hash=hmac_lookup_hash("22273422109"),
        allergies_text="Nega alergias medicamentosas conhecidas",
        chronic_conditions_text="Hipertensão Arterial Sistêmica, Dislipidemia",
    )
    p3 = Patient(
        clinic_id=clinic.id,
        primary_doctor_id=doctor.id,
        full_name="Ana Beatriz Lima",
        birth_date=date(1988, 3, 10),
        sex="F",
        cpf_masked="***.908.334-55",
        cpf_hash=hmac_lookup_hash("33390833455"),
        allergies_text="Nega alergias",
        chronic_conditions_text="Resistência insulínica / acompanhamento preventivo",
    )
    db.add_all([p1, p2, p3])
    db.flush()

    db.add_all(
        [
            PatientContact(
                clinic_id=clinic.id,
                patient_id=p1.id,
                phone_e164="+5511999990001",
                contact_label="Maria Clara (Próprio / Família)",
                relationship_type="self",
                whatsapp_opt_in=True,
            ),
            PatientContact(
                clinic_id=clinic.id,
                patient_id=p2.id,
                phone_e164="+5511999990001",
                contact_label="Filha (Maria Clara)",
                relationship_type="family",
                whatsapp_opt_in=True,
            ),
            PatientContact(
                clinic_id=clinic.id,
                patient_id=p3.id,
                phone_e164="+5511999990002",
                contact_label="Ana Beatriz (Próprio)",
                relationship_type="self",
                whatsapp_opt_in=True,
            ),
        ]
    )

    for p in (p1, p2, p3):
        db.add(
            PatientConsent(
                clinic_id=clinic.id,
                patient_id=p.id,
                consent_type="whatsapp_communication",
                granted=True,
                version="1.0",
            )
        )

    # Seed upcoming appointments
    now_brt = datetime.now(BRT)
    today_14 = datetime.combine(now_brt.date(), time(14, 0), tzinfo=BRT)
    if today_14 <= now_brt:
        today_14 = datetime.combine(now_brt.date() + timedelta(days=1), time(10, 0), tzinfo=BRT)

    appt1 = book_appointment(
        db,
        clinic_id=clinic.id,
        doctor_id=doctor.id,
        patient_id=p1.id,
        starts_at=today_14,
        appointment_type="retorno",
        source="whatsapp_ai",
        notes="Revisão de HbA1c, TSH e ajuste de metformina.",
    )
    appt1.status = "confirmed"

    book_appointment(
        db,
        clinic_id=clinic.id,
        doctor_id=doctor.id,
        patient_id=p3.id,
        starts_at=today_14 + timedelta(hours=1),
        appointment_type="consulta",
        source="whatsapp_ai",
        notes="Primeira avaliação metabólica.",
    )

    # Seed 1 historical synthetic PDF exam for Maria Clara (3 months ago) so longitudinal evolution shows up!
    past_date = date.today() - timedelta(days=95)
    pdf_bytes = generate_synthetic_lab_pdf(
        patient_name=p1.full_name,
        exam_date_str=past_date.strftime("%d/%m/%Y"),
        lab_name="Laboratório Fleury",
        page1_rows=[
            ("Hemoglobina Glicada (HbA1c)", "7,8", "%", "Normal: < 5,7% | Meta DM2: < 7,0%"),
            ("Glicemia de Jejum", "142", "mg/dL", "70 a 99 mg/dL"),
            ("TSH Ultrassensível", "5,40", "mUI/L", "0,40 a 4,50 mUI/L"),
            ("T4 Livre", "1,05", "ng/dL", "0,80 a 1,80 ng/dL"),
        ],
        page2_rows=[
            ("Colesterol LDL", "134", "mg/dL", "Desejável: < 100 mg/dL"),
            ("Colesterol HDL", "46", "mg/dL", "Desejável: > 40 mg/dL"),
            ("Triglicerídeos", "178", "mg/dL", "Desejável: < 150 mg/dL"),
            ("Creatinina Sérica", "0,88", "mg/dL", "0,60 a 1,20 mg/dL"),
            ("Vitamina D (25-OH)", "24", "ng/mL", "Desejável: 30 a 60 ng/mL"),
        ],
    )

    doc = PatientDocument(
        clinic_id=clinic.id,
        patient_id=p1.id,
        appointment_id=appt1.id,
        source="whatsapp",
        file_name=f"Exames_Laboratoriais_{past_date.strftime('%Y_%m')}.pdf",
        mime_type="application/pdf",
        size_bytes=len(pdf_bytes),
        sha256_hash="pending",
        storage_key="pending",
    )
    db.add(doc)
    db.flush()

    s_key, sha, sz = storage.save_bytes(
        clinic_id=clinic.id,
        patient_id=p1.id,
        doc_id=doc.id,
        extension="pdf",
        content=pdf_bytes,
        mime_type="application/pdf",
    )
    doc.storage_key = s_key
    doc.sha256_hash = sha
    doc.size_bytes = sz

    pages, parsed_items, ocr_status, summary = parse_document_bytes(pdf_bytes, "application/pdf", doc.file_name)
    doc.page_count = pages
    doc.ocr_status = ocr_status
    doc.extracted_summary = summary

    for item in parsed_items:
        db.add(
            ExamResult(
                clinic_id=clinic.id,
                patient_id=p1.id,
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
                reviewed_by_user_id=doctor.id,
                reviewed_at=datetime.now(BRT),
            )
        )

    # Seed a follow-up due soon for João Carlos (Dra. Juliana's patient)
    db.add(
        FollowUpPlan(
            clinic_id=clinic.id,
            patient_id=p2.id,
            doctor_id=doctor2.id,
            target_date=date.today() + timedelta(days=7),
            notify_days_before=10,
            expected_exams_text="Perfil lipídico completo, Creatinina, Potássio e MRPA (controle de pressão)",
            status="scheduled_wait",
        )
    )

    # Seed smart waitlist entry (João Carlos waiting for an earlier slot with Dra. Juliana)
    db.add(
        WaitlistEntry(
            clinic_id=clinic.id,
            patient_id=p2.id,
            doctor_id=doctor2.id,
            preferred_period="qualquer",
            notes="Filha pediu para encaixar caso surja desistência esta semana.",
            status="waiting",
        )
    )

    # Seed home vital logs reported via WhatsApp for Maria Clara
    db.add_all(
        [
            PatientVitalLog(
                clinic_id=clinic.id,
                patient_id=p1.id,
                metric_type="blood_pressure",
                systolic=130,
                diastolic=80,
                value_numeric=130.0,
                unit="mmHg",
                period="manha",
                alert_flag="normal",
                raw_message="pressão 13 por 8 manhã",
                recorded_at=datetime.now(BRT) - timedelta(days=2),
            ),
            PatientVitalLog(
                clinic_id=clinic.id,
                patient_id=p1.id,
                metric_type="blood_pressure",
                systolic=126,
                diastolic=82,
                value_numeric=126.0,
                unit="mmHg",
                period="noite",
                alert_flag="normal",
                raw_message="pressao 126/82 noite",
                recorded_at=datetime.now(BRT) - timedelta(days=1),
            ),
            PatientVitalLog(
                clinic_id=clinic.id,
                patient_id=p1.id,
                metric_type="glucose",
                value_numeric=116.0,
                unit="mg/dL",
                period="jejum",
                alert_flag="normal",
                raw_message="glicemia jejum 116",
                recorded_at=datetime.now(BRT) - timedelta(days=1),
            ),
        ]
    )

    # Initial welcome messages in WhatsApp simulator
    save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164="+5511999990001",
        patient_id=p1.id,
        body_text=(
            f"Olá! Bem-vindo(a) ao WhatsApp oficial simulado da {clinic.name}.\n\n"
            "Dica de teste: este número é compartilhado por Maria Clara Souza e João Carlos Souza — "
            "experimente clicar em 'Enviar Exame PDF' ou digitar 'Agendar consulta' para ver a desambiguação familiar e a entrada automática na ficha do médico!"
        ),
        quick_replies=["Agendar consulta", "Confirmar próxima consulta"],
    )
    save_outbound_message(
        db,
        clinic_id=clinic.id,
        phone_e164="+5511999990002",
        patient_id=p3.id,
        body_text=(
            f"Olá, Ana Beatriz! Sua consulta com {doctor.full_name} está agendada. "
            "Se tiver exames recentes, pode enviar o PDF ou foto aqui mesmo que já entra automaticamente na sua ficha."
        ),
        quick_replies=["Sim, confirmo", "Agendar consulta"],
    )

    db.commit()
    return clinic, doctor

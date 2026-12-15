"""LGPD Portability & CFM Clinical Dossier Export (PDF + Original Exams ZIP)."""

import io
import json
import re
import textwrap
import unicodedata
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.storage import storage
from app.models.domain import (
    Appointment,
    Clinic,
    Encounter,
    ExamResult,
    FollowUpPlan,
    Patient,
    PatientContact,
    PatientDocument,
    PatientVitalLog,
    Prescription,
    PrescriptionItem,
    User,
)
from app.services.prescription_service import _draw_pdf_brand_logo
from app.services.scheduling import BRT


def _safe_slug(text: str, fallback: str = "arquivo") -> str:
    norm = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", norm).strip("._-")
    return cleaned[:60] or fallback


def _fmt_dt(dt: datetime | None) -> str:
    if not dt:
        return "—"
    try:
        return dt.astimezone(BRT).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return dt.strftime("%d/%m/%Y %H:%M")


def build_patient_dossier_data(db: Session, clinic: Clinic, patient: Patient) -> Dict[str, Any]:
    """Assemble full structured LGPD portability payload for a single patient."""
    primary_doc = db.get(User, patient.primary_doctor_id) if patient.primary_doctor_id else None
    contacts = db.scalars(
        select(PatientContact).where(PatientContact.clinic_id == clinic.id, PatientContact.patient_id == patient.id)
    ).all()
    appts = db.scalars(
        select(Appointment)
        .where(Appointment.clinic_id == clinic.id, Appointment.patient_id == patient.id)
        .order_by(Appointment.starts_at.desc())
    ).all()
    encounters = db.scalars(
        select(Encounter)
        .where(Encounter.clinic_id == clinic.id, Encounter.patient_id == patient.id)
        .order_by(Encounter.started_at.desc())
    ).all()
    prescriptions = db.scalars(
        select(Prescription)
        .where(Prescription.clinic_id == clinic.id, Prescription.patient_id == patient.id)
        .order_by(Prescription.approved_at.desc())
    ).all()
    exams = db.scalars(
        select(ExamResult)
        .where(ExamResult.clinic_id == clinic.id, ExamResult.patient_id == patient.id)
        .order_by(ExamResult.exam_date.desc(), ExamResult.created_at.desc())
    ).all()
    docs = db.scalars(
        select(PatientDocument)
        .where(PatientDocument.clinic_id == clinic.id, PatientDocument.patient_id == patient.id)
        .order_by(PatientDocument.created_at.desc())
    ).all()
    vitals = db.scalars(
        select(PatientVitalLog)
        .where(PatientVitalLog.clinic_id == clinic.id, PatientVitalLog.patient_id == patient.id)
        .order_by(PatientVitalLog.recorded_at.desc())
    ).all()
    follow_ups = db.scalars(
        select(FollowUpPlan)
        .where(FollowUpPlan.clinic_id == clinic.id, FollowUpPlan.patient_id == patient.id)
        .order_by(FollowUpPlan.target_date.desc())
    ).all()

    doc_names: Dict[str, str] = {}

    def _doctor_label(uid: str | None) -> str:
        if not uid:
            return "—"
        if uid not in doc_names:
            u = db.get(User, uid)
            doc_names[uid] = f"{u.full_name} ({u.crm})" if (u and u.crm) else (u.full_name if u else uid[:8])
        return doc_names[uid]

    prescriptions_out: List[Dict[str, Any]] = []
    for rx in prescriptions:
        items = db.scalars(
            select(PrescriptionItem).where(PrescriptionItem.prescription_id == rx.id)
        ).all()
        prescriptions_out.append(
            {
                "id": rx.id,
                "created_at": rx.approved_at.isoformat(),
                "title": rx.title,
                "doctor": _doctor_label(rx.doctor_id),
                "provider": rx.external_provider,
                "general_orientations": rx.general_instructions,
                "items": [
                    {
                        "drug_name": it.medication_name,
                        "dosage": it.dosage,
                        "route": it.route,
                        "frequency_text": it.frequency_text,
                        "duration_text": f"{it.duration_days} dias" if it.duration_days else "Uso contínuo / conforme orientação",
                        "instructions_plain_ptbr": it.friendly_instructions,
                    }
                    for it in items
                ],
            }
        )

    encounters_out: List[Dict[str, Any]] = []
    for enc in encounters:
        req_exams: List[str] = []
        if enc.requested_exams_json:
            try:
                parsed = json.loads(enc.requested_exams_json)
                if isinstance(parsed, list):
                    req_exams = [str(x) for x in parsed]
            except Exception:
                pass
        encounters_out.append(
            {
                "id": enc.id,
                "status": enc.status,
                "doctor": _doctor_label(enc.doctor_id),
                "started_at": enc.started_at.isoformat() if enc.started_at else None,
                "finished_at": enc.finished_at.isoformat() if enc.finished_at else None,
                "chief_complaint": enc.chief_complaint,
                "clinical_notes": enc.clinical_notes,
                "assessment_plan": enc.assessment_plan,
                "patient_orientations": enc.patient_orientations,
                "requested_exams": req_exams,
                "exam_request_indication": enc.exam_request_indication,
            }
        )

    return {
        "exported_at": datetime.now(BRT).isoformat(),
        "clinic": {
            "id": clinic.id,
            "name": clinic.name,
            "specialty_focus": clinic.specialty_focus,
        },
        "patient": {
            "id": patient.id,
            "full_name": patient.full_name,
            "birth_date": patient.birth_date.isoformat(),
            "sex": patient.sex,
            "cpf_masked": patient.cpf_masked,
            "primary_doctor": f"{primary_doc.full_name} ({primary_doc.crm or ''})".strip() if primary_doc else None,
            "allergies_text": patient.allergies_text,
            "chronic_conditions_text": patient.chronic_conditions_text,
            "contacts": [
                {
                    "phone_e164": ct.phone_e164,
                    "label": ct.contact_label,
                    "relationship": ct.relationship_type,
                }
                for ct in contacts
            ],
        },
        "encounters": encounters_out,
        "prescriptions": prescriptions_out,
        "exam_results": [
            {
                "exam_date": ex.exam_date.isoformat(),
                "lab_name": ex.lab_name,
                "analyte": ex.analyte_raw_name,
                "value": ex.value_text,
                "unit": ex.unit,
                "reference": ex.ref_raw_text,
                "flag": ex.flag,
                "reviewed": ex.reviewed_at is not None,
            }
            for ex in exams
        ],
        "home_vitals": [
            {
                "recorded_at": v.recorded_at.isoformat(),
                "metric_type": v.metric_type,
                "value_text": (
                    f"{v.systolic}/{v.diastolic}"
                    if v.systolic is not None and v.diastolic is not None
                    else (str(v.value_numeric) if v.value_numeric is not None else "—")
                ),
                "unit": v.unit,
                "flag": v.alert_flag,
                "period": v.period,
            }
            for v in vitals
        ],
        "appointments": [
            {
                "starts_at": a.starts_at.isoformat(),
                "doctor": _doctor_label(a.doctor_id),
                "type": a.appointment_type,
                "status": a.status,
                "notes": a.notes,
            }
            for a in appts
        ],
        "follow_ups": [
            {
                "target_date": f.target_date.isoformat(),
                "doctor": _doctor_label(f.doctor_id),
                "status": f.status,
                "required_exams": f.expected_exams_text,
            }
            for f in follow_ups
        ],
        "documents": [
            {
                "id": d.id,
                "file_name": d.file_name,
                "mime_type": d.mime_type,
                "size_bytes": d.size_bytes,
                "created_at": d.created_at.isoformat(),
                "extracted_summary": d.extracted_summary,
            }
            for d in docs
        ],
    }


def render_patient_dossier_pdf(dossier: Dict[str, Any]) -> bytes:
    """Render a clean multi-page A4 medical dossier PDF for CFM archival & LGPD portability."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    margin_x = 1.8 * cm
    usable_w = width - 2 * margin_x
    page_num = 1

    clinic_name = dossier["clinic"]["name"]
    pat = dossier["patient"]
    exported_brt = datetime.now(BRT).strftime("%d/%m/%Y às %H:%M")

    def draw_header(first_page: bool = False) -> float:
        if first_page:
            c.setFillColor(colors.HexColor("#0B415D"))
            c.rect(0, height - 2.6 * cm, width, 2.6 * cm, fill=1, stroke=0)
            _draw_pdf_brand_logo(c, width, height)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 14)
            c.drawString(margin_x, height - 1.2 * cm, clinic_name[:58])
            c.setFont("Helvetica", 9)
            c.drawString(margin_x, height - 1.9 * cm, f"Prontuário Médico Completo (Portabilidade LGPD / CFM) • Emitido em {exported_brt}")
            return height - 3.4 * cm
        c.setFillColor(colors.HexColor("#0B415D"))
        c.rect(0, height - 1.4 * cm, width, 1.4 * cm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(margin_x, height - 0.9 * cm, f"{clinic_name[:55]}  •  Paciente: {pat['full_name'][:35]}")
        return height - 2.1 * cm

    def draw_footer() -> None:
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.line(margin_x, 1.5 * cm, width - margin_x, 1.5 * cm)
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica", 7.5)
        c.drawString(margin_x, 1.05 * cm, "NM Health AI • Exportação de Prontuário para Guarda CFM / Portabilidade LGPD (Lei 13.709/2018)")
        c.drawRightString(width - margin_x, 1.05 * cm, f"Página {page_num}")

    y = draw_header(first_page=True)

    def ensure_space(needed: float) -> None:
        nonlocal y, page_num
        if y - needed < 2.2 * cm:
            draw_footer()
            c.showPage()
            page_num += 1
            y = draw_header(first_page=False)

    def draw_section_title(title: str) -> None:
        nonlocal y
        ensure_space(1.4 * cm)
        y -= 0.25 * cm
        c.setFillColor(colors.HexColor("#E0F2FE"))
        c.roundRect(margin_x, y - 0.18 * cm, usable_w, 0.72 * cm, 4, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0B415D"))
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(margin_x + 0.3 * cm, y + 0.04 * cm, title)
        y -= 0.72 * cm

    def draw_wrapped(text: str, *, font: str = "Helvetica", size: float = 9.0, color_hex: str = "#1E293B", indent: float = 0.0, max_chars: int = 96) -> None:
        nonlocal y
        if not text:
            return
        for raw_line in str(text).splitlines() or [""]:
            wrapped = textwrap.wrap(raw_line, width=max_chars) or [""]
            for line in wrapped:
                ensure_space(0.55 * cm)
                c.setFillColor(colors.HexColor(color_hex))
                c.setFont(font, size)
                c.drawString(margin_x + indent, y, line)
                y -= 0.44 * cm

    # 1. Patient Identification
    draw_section_title("1. Identificação do Paciente")
    contacts_str = ", ".join(f"{ct['phone_e164']} ({ct['label']})" for ct in pat.get("contacts", [])) or "Não informado"
    draw_wrapped(f"Nome completo: {pat['full_name']}", font="Helvetica-Bold", size=10)
    draw_wrapped(
        f"Data de nascimento: {pat['birth_date']}   |   Sexo: {pat['sex']}   |   CPF: {pat['cpf_masked']}"
    )
    draw_wrapped(f"Médico responsável: {pat.get('primary_doctor') or 'Não definido'}   |   WhatsApp: {contacts_str}")
    draw_wrapped(f"Alergias: {pat.get('allergies_text') or 'Nenhuma registrada'}", color_hex="#9F1239" if pat.get("allergies_text") else "#334155")
    draw_wrapped(f"Condições crônicas: {pat.get('chronic_conditions_text') or 'Nenhuma registrada'}")

    # 2. Encounters / Evolutions SOAP
    draw_section_title(f"2. Histórico de Atendimentos & Evoluções ({len(dossier['encounters'])})")
    if not dossier["encounters"]:
        draw_wrapped("Nenhum atendimento/evolução registrado até o momento.", color_hex="#64748B")
    for idx, enc in enumerate(dossier["encounters"], start=1):
        ensure_space(1.8 * cm)
        dt_str = enc["started_at"][:16].replace("T", " ") if enc.get("started_at") else "—"
        draw_wrapped(f"Atendimento #{idx} — {dt_str}  |  {enc['doctor']}  |  Status: {enc['status']}", font="Helvetica-Bold", size=9.5, color_hex="#0F172A")
        if enc.get("chief_complaint"):
            draw_wrapped(f"Queixa principal: {enc['chief_complaint']}", indent=0.3 * cm, max_chars=92)
        if enc.get("clinical_notes"):
            draw_wrapped(f"Evolução / Exame físico: {enc['clinical_notes']}", indent=0.3 * cm, max_chars=92)
        if enc.get("assessment_plan"):
            draw_wrapped(f"Hipótese / Conduta: {enc['assessment_plan']}", indent=0.3 * cm, max_chars=92)
        if enc.get("patient_orientations"):
            draw_wrapped(f"Orientações ao paciente: {enc['patient_orientations']}", indent=0.3 * cm, max_chars=92)
        if enc.get("requested_exams"):
            draw_wrapped(f"Exames solicitados: {', '.join(enc['requested_exams'])}", indent=0.3 * cm, max_chars=92)
        y -= 0.2 * cm

    # 3. Prescriptions
    draw_section_title(f"3. Prescrições Médicas Emitidas ({len(dossier['prescriptions'])})")
    if not dossier["prescriptions"]:
        draw_wrapped("Nenhuma prescrição registrada.", color_hex="#64748B")
    for idx, rx in enumerate(dossier["prescriptions"], start=1):
        ensure_space(1.5 * cm)
        dt_str = rx["created_at"][:16].replace("T", " ")
        draw_wrapped(f"Receita #{idx} — {dt_str}  |  {rx['doctor']}", font="Helvetica-Bold", size=9.5)
        for it in rx.get("items", []):
            draw_wrapped(
                f"• {it['drug_name']} ({it['dosage']}) — {it['frequency_text']} por {it['duration_text']} [{it['route']}]",
                indent=0.3 * cm,
                max_chars=92,
            )
            if it.get("instructions_plain_ptbr"):
                draw_wrapped(f"  Orientação: {it['instructions_plain_ptbr']}", indent=0.5 * cm, color_hex="#475569", max_chars=88)
        if rx.get("general_orientations"):
            draw_wrapped(f"Orientações gerais: {rx['general_orientations']}", indent=0.3 * cm, max_chars=92)
        y -= 0.18 * cm

    # 4. Structured Lab Exams
    draw_section_title(f"4. Resultados de Exames Estruturados ({len(dossier['exam_results'])})")
    if not dossier["exam_results"]:
        draw_wrapped("Nenhum resultado laboratorial extraído.", color_hex="#64748B")
    for ex in dossier["exam_results"]:
        flag_lbl = f"[{ex['flag'].upper()}]" if ex["flag"] != "normal" else "[NORMAL]"
        rev_lbl = "Revisado" if ex["reviewed"] else "Pendente"
        draw_wrapped(
            f"{ex['exam_date']} • {ex['analyte']}: {ex['value']} {ex['unit']} (Ref.: {ex['reference'] or '—'}) {flag_lbl} — {ex['lab_name']} ({rev_lbl})",
            color_hex="#9F1239" if ex["flag"] in ("high", "low") else "#1E293B",
            max_chars=96,
        )

    # 5. Home Vitals Diary
    if dossier["home_vitals"]:
        draw_section_title(f"5. Diário Domiciliar do Paciente ({len(dossier['home_vitals'])})")
        for v in dossier["home_vitals"]:
            draw_wrapped(f"{v['recorded_at'][:16].replace('T', ' ')} • {v['metric_type']}: {v['value_text']} {v['unit']} ({v['flag']})")

    # 6. Attached Documents List
    draw_section_title(f"6. Documentos e Exames Originais Anexados ({len(dossier['documents'])})")
    if not dossier["documents"]:
        draw_wrapped("Nenhum arquivo PDF ou imagem anexado.", color_hex="#64748B")
    for idx, d in enumerate(dossier["documents"], start=1):
        draw_wrapped(
            f"{idx}. {d['file_name']} ({d['mime_type']}, {round(d['size_bytes'] / 1024, 1)} KB) — enviado em {d['created_at'][:10]}"
        )

    draw_footer()
    c.save()
    return buffer.getvalue()


def _write_patient_to_zip(zf: zipfile.ZipFile, db: Session, clinic: Clinic, patient: Patient, prefix: str = "") -> None:
    dossier = build_patient_dossier_data(db, clinic, patient)
    pdf_bytes = render_patient_dossier_pdf(dossier)
    slug = _safe_slug(patient.full_name, "paciente")

    zf.writestr(f"{prefix}Prontuario_Completo_{slug}.pdf", pdf_bytes)
    zf.writestr(
        f"{prefix}dados_estruturados.json",
        json.dumps(dossier, ensure_ascii=False, indent=2).encode("utf-8"),
    )

    docs = db.scalars(
        select(PatientDocument)
        .where(PatientDocument.clinic_id == clinic.id, PatientDocument.patient_id == patient.id)
        .order_by(PatientDocument.created_at.asc())
    ).all()
    for idx, doc in enumerate(docs, start=1):
        try:
            raw = storage.read_bytes(doc.storage_key)
            safe_doc_name = _safe_slug(doc.file_name, f"exame_{idx}.pdf")
            zf.writestr(f"{prefix}Exames_Originais/{idx:02d}_{safe_doc_name}", raw)
        except Exception:
            # File missing on disk should never abort the full backup archive
            continue


def build_patient_export_zip(db: Session, clinic: Clinic, patient: Patient) -> Tuple[bytes, str]:
    """Build a complete ZIP dossier (PDF + JSON + original uploaded exams) for a single patient."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_patient_to_zip(zf, db, clinic, patient, prefix="")
    stamp = datetime.now(BRT).strftime("%Y%m%d")
    filename = f"Prontuario_{_safe_slug(patient.full_name, 'paciente')}_{stamp}.zip"
    return buf.getvalue(), filename


def build_clinic_backup_zip(db: Session, clinic: Clinic) -> Tuple[bytes, str]:
    """Build a full clinic portability backup ZIP (all patients' PDFs + JSON + original exams + team/agenda metadata)."""
    patients = db.scalars(
        select(Patient).where(Patient.clinic_id == clinic.id).order_by(Patient.full_name.asc())
    ).all()
    team = db.scalars(
        select(User)
        .where(User.clinic_id == clinic.id, User.role.in_(["owner", "doctor", "secretary"]))
        .order_by(User.full_name.asc())
    ).all()

    now_brt = datetime.now(BRT)
    readme_text = "\n".join(
        [
            f"BACKUP COMPLETO DA CLÍNICA — {clinic.name}",
            f"Gerado em: {now_brt.strftime('%d/%m/%Y às %H:%M')} (Horário de Brasília)",
            f"Total de pacientes incluídos: {len(patients)}",
            f"Total de profissionais na equipe: {len(team)}",
            "",
            "ESTRUTURA DESTE PACOTE:",
            "- clinica_resumo.json : dados cadastrais da clínica e equipe (sem senhas ou chaves MFA).",
            "- Pacientes/<Nome_Paciente>/Prontuario_Completo_*.pdf : prontuário legível em PDF (CFM).",
            "- Pacientes/<Nome_Paciente>/dados_estruturados.json : portabilidade estruturada (LGPD Art. 18).",
            "- Pacientes/<Nome_Paciente>/Exames_Originais/ : PDFs e fotos originais enviados pelos pacientes.",
            "",
            "AVISO DE PRIVACIDADE (LGPD / CFM):",
            "Este arquivo contém dados pessoais sensíveis de saúde. Armazene-o em local seguro",
            "(ex.: disco criptografado ou Google Drive corporativo com autenticação em 2 etapas).",
        ]
    )

    clinic_summary = {
        "exported_at": now_brt.isoformat(),
        "clinic": {
            "id": clinic.id,
            "name": clinic.name,
            "specialty_focus": clinic.specialty_focus,
            "plan_tier": clinic.plan_tier,
            "whatsapp_phone_display": clinic.whatsapp_phone_display,
        },
        "team": [
            {
                "id": u.id,
                "full_name": u.full_name,
                "email": u.email,
                "role": u.role,
                "specialty": u.specialty,
                "crm": u.crm,
                "active": bool(u.active),
            }
            for u in team
        ],
        "patients_count": len(patients),
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("LEIA_ME_BACKUP_LGPD.txt", readme_text.encode("utf-8"))
        zf.writestr(
            "clinica_resumo.json",
            json.dumps(clinic_summary, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        for p in patients:
            folder = f"Pacientes/{_safe_slug(p.full_name, 'paciente')}_{p.id[:8]}/"
            _write_patient_to_zip(zf, db, clinic, p, prefix=folder)

    filename = f"Backup_Clinica_{_safe_slug(clinic.name, 'clinica')}_{now_brt.strftime('%Y%m%d_%H%M')}.zip"
    return buf.getvalue(), filename

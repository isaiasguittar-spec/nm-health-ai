"""Etapa 8 Tests: Full Clinical Consultation Workflow (Check-in -> Start -> SOAP/Medications/Exam Request -> Finalize -> 2FA Patient Link)."""

import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_stage8_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test8.db'}"
os.environ["LOCAL_STORAGE_DIR"] = str(Path(_tmp) / "private_storage")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    s1 = client.post("/api/auth/login", json={"email": email, "password": password}).json()
    s2 = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": s1["mfa_challenge_token"], "totp_code": s1["dev_totp_hint"]},
    ).json()
    return {"Authorization": f"Bearer {s2['access_token']}"}


def run_stage8_tests() -> None:
    with TestClient(app) as client:
        ricardo_h = _login(client, "ricardo.mendes@clinicamodelo.example", "Medico@2026")
        juliana_h = _login(client, "juliana.rocha@clinicamodelo.example", "Cardio@2026")
        secretary_h = _login(client, "recepcao@clinicamodelo.example", "Recepcao@2026")

        appts = client.get("/api/appointments", headers=ricardo_h).json()
        maria_appt = next(a for a in appts if "Maria Clara" in a["patient_name"])
        maria_id = maria_appt["patient_id"]

        # 1) Secretary marks Check-in ("Paciente chegou") -> 200; CANNOT start clinical encounter -> 403!
        chk = client.patch(
            f"/api/appointments/{maria_appt['id']}/status",
            headers=secretary_h,
            params={"status": "checked_in"},
        )
        assert chk.status_code == 200 and chk.json()["status"] == "checked_in"
        assert (
            client.post(
                "/api/encounters/start",
                headers=secretary_h,
                json={"patient_id": maria_id, "appointment_id": maria_appt["id"]},
            ).status_code
            == 403
        )

        # 2) Isolated doctor (Dra. Juliana) CANNOT start encounter on Dr. Ricardo's patient -> 403!
        assert (
            client.post(
                "/api/encounters/start",
                headers=juliana_h,
                json={"patient_id": maria_id, "appointment_id": maria_appt["id"]},
            ).status_code
            == 403
        )

        # 3) Dr. Ricardo starts consultation -> status = in_progress (idempotent if called twice)
        started = client.post(
            "/api/encounters/start",
            headers=ricardo_h,
            json={"patient_id": maria_id, "appointment_id": maria_appt["id"]},
        )
        assert started.status_code == 200, started.text
        enc = started.json()
        assert enc["status"] == "in_progress"
        started_again = client.post(
            "/api/encounters/start",
            headers=ricardo_h,
            json={"patient_id": maria_id},
        )
        assert started_again.json()["id"] == enc["id"]

        # 4) Dr. Ricardo finalizes consultation with SOAP + Meds + Exam Request + Follow-up + WhatsApp 2FA link
        fin = client.post(
            f"/api/encounters/{enc['id']}/finalize",
            headers=ricardo_h,
            json={
                "appointment_id": maria_appt["id"],
                "chief_complaint": "Retorno para reavaliação de controle glicêmico",
                "clinical_notes": "Paciente refere boa adesão, sem hipoglicemias. PA 128x80 mmHg, peso 71,5 kg.",
                "assessment_plan": "DM2 com melhora progressiva de HbA1c. Manter conduta e repetir exames em 60 dias.",
                "patient_orientations": "Manter caminhada 30 min/dia e jejum de 8h para coleta dos novos exames.",
                "requested_exams": [
                    "Hemoglobina Glicada (HbA1c)",
                    "Glicemia de Jejum",
                    "Perfil Lipídico Completo",
                    "Creatinina Sérica",
                ],
                "exam_request_indication": "Controle ambulatorial de DM2 e dislipidemia",
                "prescription_items": [
                    {
                        "medication_name": "Metformina XR",
                        "dosage": "500 mg",
                        "route": "Via oral",
                        "frequency_text": "2 comprimidos ao jantar",
                        "schedule_times": ["20:00"],
                        "meal_relation": "Durante ou após o jantar",
                        "duration_days": 60,
                        "friendly_instructions": "Não partir o comprimido.",
                    }
                ],
                "follow_up_days": 60,
                "send_whatsapp_link": True,
            },
        )
        assert fin.status_code == 200, fin.text
        fin_data = fin.json()
        assert fin_data["status"] == "finalized"
        assert fin_data["duration_minutes"] >= 1
        assert len(fin_data["requested_exams"]) == 4
        assert fin_data["exam_request_pdf_url"]
        assert fin_data["prescription_pdf_url"]
        assert fin_data["secure_link_url"]

        # Verify appointment became completed automatically
        appts_after = client.get("/api/appointments", headers=ricardo_h).json()
        maria_appt_after = next(a for a in appts_after if a["id"] == maria_appt["id"])
        assert maria_appt_after["status"] == "completed"

        # Verify Exam Request PDF downloads cleanly (valid PDF bytes)
        exam_pdf_res = client.get(fin_data["exam_request_pdf_url"], headers=ricardo_h)
        assert exam_pdf_res.status_code == 200 and exam_pdf_res.content.startswith(b"%PDF")

        # Verify chart includes the finalized encounter (and secretary gets empty encounters list for LGPD!)
        chart_doc = client.get(f"/api/patients/{maria_id}/chart", headers=ricardo_h).json()
        assert any(e["id"] == enc["id"] and len(e["requested_exams"]) == 4 for e in chart_doc["encounters"])
        chart_sec = client.get(f"/api/patients/{maria_id}/chart", headers=secretary_h).json()
        assert chart_sec["encounters"] == []

        # Verify 2FA Secure Link unlocks BOTH Prescription AND Exam Request PDF!
        token = fin_data["secure_link_url"].rsplit("/", 1)[-1]
        unlock = client.post(f"/api/public/links/{token}/verify", json={"birth_date": "1972-05-14"})
        assert unlock.status_code == 200, unlock.text
        u_data = unlock.json()
        assert u_data["prescription"] is not None
        assert len(u_data["requested_exams"]) == 4
        assert u_data["exam_request_pdf_url"]
        pub_exam_pdf = client.get(u_data["exam_request_pdf_url"])
        assert pub_exam_pdf.status_code == 200 and pub_exam_pdf.content.startswith(b"%PDF")

        # 5) Also test a consultation WITHOUT prescription medications (orientations + exam request only!)
        juliana_pts = client.get("/api/patients", headers=juliana_h).json()
        joao_id = juliana_pts[0]["id"]
        enc2 = client.post("/api/encounters/start", headers=juliana_h, json={"patient_id": joao_id}).json()
        fin2 = client.post(
            f"/api/encounters/{enc2['id']}/finalize",
            headers=juliana_h,
            json={
                "chief_complaint": "Check-up cardiológico de rotina",
                "clinical_notes": "Assintomático, ausculta cardíaca normal.",
                "patient_orientations": "Realizar os exames solicitados e enviar o PDF pelo WhatsApp antes do retorno.",
                "requested_exams": ["Eletrocardiograma (ECG)", "Ecocardiograma Transtorácico"],
                "prescription_items": [],
                "follow_up_days": 30,
                "send_whatsapp_link": True,
            },
        )
        assert fin2.status_code == 200, fin2.text
        fin2_data = fin2.json()
        assert fin2_data["prescription_id"] is None
        assert fin2_data["secure_link_url"]
        token2 = fin2_data["secure_link_url"].rsplit("/", 1)[-1]
        u2 = client.post(f"/api/public/links/{token2}/verify", json={"birth_date": "1946-09-22"})
        assert u2.status_code == 200, u2.text
        assert u2.json()["prescription"] is None
        assert len(u2.json()["requested_exams"]) == 2
        assert client.get(u2.json()["exam_request_pdf_url"]).content.startswith(b"%PDF")

    print("ETAPA 8 ENCOUNTER WORKFLOW TESTS PASSED!")


if __name__ == "__main__":
    run_stage8_tests()

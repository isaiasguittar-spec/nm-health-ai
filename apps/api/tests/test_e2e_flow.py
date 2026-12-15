"""End-to-end verification of the NM Health AI authenticated clinical workflow."""

import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test.db'}"
os.environ["LOCAL_STORAGE_DIR"] = str(Path(_tmp) / "private_storage")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def _login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    step1 = client.post("/api/auth/login", json={"email": email, "password": password})
    assert step1.status_code == 200, step1.text
    chal = step1.json()
    assert chal["mfa_required"] is True
    assert chal["dev_totp_hint"] and len(chal["dev_totp_hint"]) == 6

    step2 = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": chal["mfa_challenge_token"], "totp_code": chal["dev_totp_hint"]},
    )
    assert step2.status_code == 200, step2.text
    token = step2.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def run_tests() -> None:
    with TestClient(app) as client:
        # 1) Health & Unauthorized check
        r = client.get("/health")
        assert r.status_code == 200 and r.json()["status"] == "ok"
        assert client.get("/api/patients").status_code == 401

        # Login with MFA as doctor
        doc_headers = _login_headers(client, "ricardo.mendes@clinicamodelo.example", "Medico@2026")

        ctx = client.get("/api/context", headers=doc_headers).json()
        assert "Clínica Modelo NM" in ctx["clinic_name"]

        patients = client.get("/api/patients", headers=doc_headers).json()
        assert len(patients) == 3
        maria = next(p for p in patients if "Maria Clara" in p["full_name"])

        # 2) Shared Family Phone Disambiguation + Exam PDF Ingestion via WhatsApp
        res_exam = client.post(
            "/api/whatsapp/simulate/synthetic-exam",
            headers=doc_headers,
            json={"phone_e164": "+5511999990001", "scenario": "endocrino_recente"},
        )
        assert res_exam.status_code == 200
        assert any("mais de um paciente" in m["body_text"] for m in res_exam.json())

        res_pick = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_headers,
            json={"phone_e164": "+5511999990001", "text": "Maria Clara Souza"},
        )
        assert res_pick.status_code == 200
        assert any("Vinculei o exame" in m["body_text"] for m in res_pick.json())

        chart = client.get(f"/api/patients/{maria['id']}/chart", headers=doc_headers).json()
        assert len(chart["documents"]) == 2
        newest_doc = chart["documents"][0]
        assert len(newest_doc["exam_results"]) >= 8
        hba1c = next(e for e in newest_doc["exam_results"] if e["analyte_canonical_code"] == "HBA1C")
        assert hba1c["value_numeric"] == 6.9

        pdf_resp = client.get(newest_doc["preview_url"], headers=doc_headers)
        assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF")

        # Doctor reviews & edits an exam value
        rev = client.post(f"/api/exams/{hba1c['id']}/review", headers=doc_headers)
        assert rev.status_code == 200 and rev.json()["reviewed"] is True

        corr = client.patch(
            f"/api/exams/{hba1c['id']}",
            headers=doc_headers,
            json={"value_text": "6,8", "flag": "high"},
        )
        assert corr.status_code == 200 and corr.json()["value_numeric"] == 6.8

        # 3) Automatic Booking via WhatsApp
        res_book_start = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_headers,
            json={"phone_e164": "+5511999990002", "text": "Quero agendar consulta"},
        )
        assert res_book_start.status_code == 200
        bot_reply = res_book_start.json()[-1]
        assert len(bot_reply["quick_replies"]) >= 1

        res_book_confirm = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_headers,
            json={"phone_e164": "+5511999990002", "text": bot_reply["quick_replies"][0]},
        )
        assert res_book_confirm.status_code == 200
        assert "Consulta agendada com sucesso" in res_book_confirm.json()[-1]["body_text"]

        # 4) Emergency Guardrail -> Human Handoff
        res_emerg = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_headers,
            json={"phone_e164": "+5511999990002", "text": "Estou com dor no peito forte"},
        )
        assert res_emerg.status_code == 200 and "192" in res_emerg.json()[-1]["body_text"]
        sess = client.get(
            "/api/whatsapp/session", headers=doc_headers, params={"phone_e164": "+5511999990002"}
        ).json()
        assert sess["state"] == "human_handoff"

        # 5) Detailed Prescription + Secure Link (2FA light) + Follow-Up Plan
        rx_resp = client.post(
            "/api/prescriptions",
            headers=doc_headers,
            json={
                "patient_id": maria["id"],
                "title": "Prescrição Detalhada Teste",
                "items": [
                    {
                        "medication_name": "Metformina XR",
                        "dosage": "500 mg",
                        "route": "Via oral",
                        "frequency_text": "1 comprimido 2x ao dia",
                        "schedule_times": ["08:00", "20:00"],
                        "meal_relation": "Junto às refeições",
                        "duration_days": 60,
                        "friendly_instructions": "Tomar após café e jantar.",
                    }
                ],
                "follow_up_days": 60,
                "follow_up_exams_text": "HbA1c e Creatinina",
                "send_whatsapp_link": True,
            },
        )
        assert rx_resp.status_code == 200
        token = rx_resp.json()["secure_link_url"].rsplit("/", 1)[-1]

        assert client.post(f"/api/public/links/{token}/verify", json={"birth_date": "01/01/1999"}).status_code == 403
        ok_verify = client.post(f"/api/public/links/{token}/verify", json={"birth_date": "14/05/1972"})
        assert ok_verify.status_code == 200
        unlocked = ok_verify.json()
        assert unlocked["patient_name"] == "Maria Clara Souza"
        assert client.get(unlocked["pdf_download_url"]).content.startswith(b"%PDF")

        # 6) Follow-up Notification & Reminders Dispatch
        fus = client.get("/api/follow-ups", headers=doc_headers).json()
        assert client.post(f"/api/follow-ups/{fus[0]['id']}/notify", headers=doc_headers).json()["status"] == "notified"
        assert client.post("/api/reminders/dispatch", headers=doc_headers).json()["sent_count"] >= 1

        # 7) Audit Trail populated
        actions = {a["action"] for a in client.get("/api/audit-logs", headers=doc_headers).json()}
        assert {"login_mfa_success", "ingest_exam_whatsapp", "correct_extracted_exam", "issue_prescription", "unlock_secure_prescription_link"} <= actions

    print("ALL E2E CLINICAL FLOWS PASSED!")


if __name__ == "__main__":
    run_tests()

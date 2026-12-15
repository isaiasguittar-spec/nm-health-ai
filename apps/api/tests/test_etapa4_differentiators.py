"""Etapa 4 Tests: Pre-Consult Briefing (deltas + EHR clipboard), Smart Waitlist Auto-Fill, and Vital Diary."""

import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_stage4_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test4.db'}"
os.environ["LOCAL_STORAGE_DIR"] = str(Path(_tmp) / "private_storage")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def _login_doc(client: TestClient) -> dict[str, str]:
    s1 = client.post(
        "/api/auth/login",
        json={"email": "ricardo.mendes@clinicamodelo.example", "password": "Medico@2026"},
    ).json()
    s2 = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": s1["mfa_challenge_token"], "totp_code": s1["dev_totp_hint"]},
    ).json()
    return {"Authorization": f"Bearer {s2['access_token']}"}


def run_stage4_tests() -> None:
    with TestClient(app) as client:
        h = _login_doc(client)
        patients = client.get("/api/patients", headers=h).json()
        maria = next(p for p in patients if "Maria Clara" in p["full_name"])
        ana = next(p for p in patients if "Ana Beatriz" in p["full_name"])

        # 1) Home Vital Diary via WhatsApp (Ana Beatriz on +5511999990002)
        bp_res = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": "+5511999990002", "text": "pressão 13 por 8 manhã"},
        )
        assert bp_res.status_code == 200
        assert "130x80 mmHg" in bp_res.json()[-1]["body_text"]

        glu_res = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": "+5511999990002", "text": "glicemia jejum 112"},
        )
        assert glu_res.status_code == 200
        assert "112 mg/dL" in glu_res.json()[-1]["body_text"]

        # Critical BP triggers 192 emergency guardrail + human handoff
        crit_res = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": "+5511999990002", "text": "pressão 19 por 12"},
        )
        assert crit_res.status_code == 200
        assert "192" in crit_res.json()[-1]["body_text"]

        ana_chart = client.get(f"/api/patients/{ana['id']}/chart", headers=h).json()
        assert len(ana_chart["vital_logs"]) == 3
        assert ana_chart["briefing"]["vital_summary"]["bp_count"] == 2
        assert ana_chart["briefing"]["vital_summary"]["glucose_avg"] == 112.0

        # 2) Pre-Consult Briefing: Exam Deltas + 1-Click EHR Clipboard Text (Maria Clara)
        client.post(
            "/api/whatsapp/simulate/synthetic-exam",
            headers=h,
            json={"phone_e164": "+5511999990001", "scenario": "endocrino_recente"},
        )
        client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": "+5511999990001", "text": "Maria Clara Souza"},
        )
        maria_chart = client.get(f"/api/patients/{maria['id']}/chart", headers=h).json()
        briefing = maria_chart["briefing"]
        assert briefing is not None
        hba1c_delta = next(d for d in briefing["exam_deltas"] if d["analyte_canonical_code"] == "HBA1C")
        assert hba1c_delta["direction"] == "down"
        assert hba1c_delta["previous_value"] == "7,8"
        assert hba1c_delta["latest_value"] == "6,9"
        assert "RESUMO PRÉ-CONSULTA" in briefing["clipboard_text"]
        assert "EVOLUÇÃO DE EXAMES" in briefing["clipboard_text"]
        assert "DIÁRIO DOMICILIAR" in briefing["clipboard_text"]

        # 3) Smart Waitlist Auto-Fill when Ana Beatriz cancels her Dr. Ricardo appointment!
        # Add João Carlos to Dr. Ricardo's waitlist too (since seeded waitlist is for Dra. Juliana)
        joao = next(p for p in patients if "João Carlos" in p["full_name"])
        client.post(
            "/api/waitlist",
            headers=h,
            json={"patient_id": joao["id"], "preferred_period": "qualquer", "notes": "Encaixe Dr. Ricardo"},
        )
        wl_before = client.get("/api/waitlist", headers=h).json()
        assert len(wl_before) >= 2

        # Cancel Ana's appointment via portal endpoint -> triggers waitlist WhatsApp offer to João Carlos (+5511999990001)
        appts = client.get("/api/appointments", headers=h).json()
        ana_appt = next(a for a in appts if a["patient_id"] == ana["id"] and a["status"] != "cancelled")
        cancel_res = client.patch(
            f"/api/appointments/{ana_appt['id']}/status",
            headers=h,
            params={"status": "cancelled"},
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["waitlist_offered_count"] == 1

        # João Carlos accepts the freed slot via WhatsApp!
        accept_res = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": "+5511999990001", "text": "Aceitar vaga"},
        )
        assert accept_res.status_code == 200
        assert "Vaga garantida para João Carlos Souza" in accept_res.json()[-1]["body_text"]

        wl_after = client.get("/api/waitlist", headers=h).json()
        assert any(w["status"] == "booked" for w in wl_after)

        appts_after = client.get("/api/appointments", headers=h).json()
        assert any(
            a["source"] == "waitlist_auto" and a["status"] == "confirmed"
            for a in appts_after
        )

    print("ETAPA 4 TESTS PASSED!")


if __name__ == "__main__":
    run_stage4_tests()

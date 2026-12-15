"""Etapa 6 Tests: Unknown WhatsApp number 3-step LGPD self-registration + immediate booking."""

import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_stage6_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test6.db'}"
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


def run_stage6_tests() -> None:
    with TestClient(app) as client:
        h = _login_doc(client)
        new_phone = "+5511966661234"

        # 1) Unknown number says "Oi, quero agendar" -> receives 3-option menu (Já sou paciente / Sou paciente novo / Secretária)
        r0 = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "Bom dia"},
        )
        assert r0.status_code == 200
        assert r0.json()[-1]["quick_replies"] == ["Já sou paciente", "Sou paciente novo", "Falar com secretária"]

        # 1b) Chooses "Sou paciente novo" -> receives LGPD consent prompt
        r1 = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "Sou paciente novo"},
        )
        assert r1.status_code == 200
        assert "LGPD" in r1.json()[-1]["body_text"]
        assert "Aceito (LGPD)" in r1.json()[-1]["quick_replies"]

        # 2) Accepts LGPD -> asks full name
        r2 = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "Aceito (LGPD)"},
        )
        assert r2.status_code == 200 and "nome completo" in r2.json()[-1]["body_text"].lower()

        # 3) Sends invalid single word -> asks again
        r3_bad = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "Lucas"},
        )
        assert "nome e sobrenome" in r3_bad.json()[-1]["body_text"].lower()

        # 4) Sends full name -> asks birth date
        r3_ok = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "lucas pereira silva"},
        )
        assert "data de nascimento" in r3_ok.json()[-1]["body_text"].lower()

        # 5) Sends invalid date -> asks again
        r4_bad = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "ontem"},
        )
        assert "DD/MM/AAAA" in r4_bad.json()[-1]["body_text"]

        # 6) Sends valid birth date -> creates Patient + Contact + Consent + asks which doctor (2-doctor clinic)!
        r4_ok = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": "15/06/1985"},
        )
        assert r4_ok.status_code == 200
        choose_doc_msg = r4_ok.json()[-1]
        assert "Cadastro de Lucas Pereira Silva concluído com sucesso" in choose_doc_msg["body_text"]
        assert "Com qual médico" in choose_doc_msg["body_text"]
        assert len(choose_doc_msg["quick_replies"]) >= 2

        # 6b) Lucas picks Dr. Ricardo Mendes -> bot shows Dr. Ricardo's available slots!
        r4b = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": choose_doc_msg["quick_replies"][0]},
        )
        assert r4b.status_code == 200
        slot_msg = r4b.json()[-1]
        assert "Horários disponíveis" in slot_msg["body_text"]
        assert len(slot_msg["quick_replies"]) >= 1

        # Verify Lucas is now in GET /api/patients
        patients = client.get("/api/patients", headers=h).json()
        lucas = next((p for p in patients if p["full_name"] == "Lucas Pereira Silva"), None)
        assert lucas is not None
        assert lucas["birth_date"] == "1985-06-15"
        assert lucas["primary_phone"] == new_phone

        # 7) Lucas picks first offered slot -> appointment booked!
        r5 = client.post(
            "/api/whatsapp/simulate/text",
            headers=h,
            json={"phone_e164": new_phone, "text": slot_msg["quick_replies"][0]},
        )
        assert r5.status_code == 200
        assert "Consulta agendada com sucesso para Lucas Pereira Silva" in r5.json()[-1]["body_text"]

        # Verify audit log recorded self-registration
        actions = {a["action"] for a in client.get("/api/audit-logs", headers=h).json()}
        assert "self_register_patient_whatsapp" in actions

        # 8) EXISTING PATIENT ON A NEW PHONE NUMBER ("Já sou paciente" -> lookup by CPF without duplicating!)
        maria_new_phone = "+5511966669999"
        pts_before = len(client.get("/api/patients", headers=h).json())
        client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": maria_new_phone, "text": "Bom dia"})
        e1 = client.post(
            "/api/whatsapp/simulate/text", headers=h, json={"phone_e164": maria_new_phone, "text": "Já sou paciente"}
        )
        assert "cpf" in e1.json()[-1]["body_text"].lower()
        e2 = client.post(
            "/api/whatsapp/simulate/text", headers=h, json={"phone_e164": maria_new_phone, "text": "111.412.890-11"}
        )
        assert "Ficha localizada pelo CPF!" in e2.json()[-1]["body_text"]
        assert "Maria Clara Souza" in e2.json()[-1]["body_text"]
        # Confirm CPF was masked in stored inbound message for LGPD hygiene
        assert "***" in e2.json()[0]["body_text"]
        # Confirm ZERO duplicate patient was created!
        assert len(client.get("/api/patients", headers=h).json()) == pts_before
        actions2 = {a["action"] for a in client.get("/api/audit-logs", headers=h).json()}
        assert "link_existing_patient_whatsapp" in actions2

    print("ETAPA 6 TESTS PASSED!")


if __name__ == "__main__":
    run_stage6_tests()

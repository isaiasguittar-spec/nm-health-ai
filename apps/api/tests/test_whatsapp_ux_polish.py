"""Verify UX polish: slot removal after booking, correct doctor name on exam, smart reschedule, and clean goodbye."""

import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_ux_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test_ux.db'}"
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


def run_ux_tests() -> None:
    with TestClient(app) as client:
        h = _login_doc(client)
        phone = "+5511977774321"

        # 1) New patient self-registers and picks Dra. Juliana Rocha
        client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "Oi"})
        client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "Sou paciente novo"})
        client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "Aceito (LGPD)"})
        client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "Leandro Silva"})
        r_doc = client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "10/03/1988"})
        juliana_opt = next(q for q in r_doc.json()[-1]["quick_replies"] if "Juliana" in q)
        r_slots = client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": juliana_opt})
        first_slot = r_slots.json()[-1]["quick_replies"][0]

        # 2) Book first slot -> verify closing message & contextual buttons (no duplicate 'Agendar consulta')
        r_booked = client.post("/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": first_slot})
        booked_msg = r_booked.json()[-1]
        assert "Dra. Juliana Rocha" in booked_msg["body_text"]
        assert "Qualquer dúvida, é só chamar" in booked_msg["body_text"]
        assert booked_msg["quick_replies"] == ["Enviar exame PDF", "Reagendar consulta", "Tudo certo, obrigado"]

        # 3) Send synthetic exam PDF -> must mention Dra. Juliana Rocha (NOT Dr. Ricardo) and NOT offer "Agendar consulta"
        r_exam = client.post(
            "/api/whatsapp/simulate/synthetic-exam",
            headers=h,
            json={"phone_e164": phone, "scenario": "cardio_rotina"},
        )
        exam_reply = r_exam.json()[-1]
        assert "Dra. Juliana Rocha" in exam_reply["body_text"], exam_reply["body_text"]
        assert "Dr. Ricardo" not in exam_reply["body_text"]
        assert "Agendar consulta" not in exam_reply["quick_replies"]
        assert exam_reply["quick_replies"] == ["Reagendar consulta", "Tudo certo, obrigado"]

        # 4) Reschedule -> previously booked first_slot MUST NOT appear as free anymore!
        r_resched = client.post(
            "/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "Reagendar consulta"}
        )
        new_slots = r_resched.json()[-1]["quick_replies"]
        assert first_slot not in new_slots, f"Booked slot {first_slot} leaked back into available slots: {new_slots}"

        # Pick new slot -> confirms rescheduled and cancels old slot (no duplicate active appointments)
        r_resched_done = client.post(
            "/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": new_slots[0]}
        )
        assert "reagendada com sucesso" in r_resched_done.json()[-1]["body_text"].lower()

        appts = client.get("/api/appointments", headers=h).json()
        leandro_active = [a for a in appts if a["patient_name"] == "Leandro Silva" and a["status"] != "cancelled"]
        assert len(leandro_active) == 1, f"Expected 1 active appointment after reschedule, got {len(leandro_active)}"

        # 5) "Tudo certo, obrigado" -> warm farewell with ZERO pushy buttons
        r_bye = client.post(
            "/api/whatsapp/simulate/text", headers=h, json={"phone_e164": phone, "text": "Tudo certo, obrigado"}
        )
        bye_msg = r_bye.json()[-1]
        assert "Até breve" in bye_msg["body_text"]
        assert bye_msg["quick_replies"] == []

    print("WHATSAPP UX POLISH TESTS PASSED!")


if __name__ == "__main__":
    run_ux_tests()

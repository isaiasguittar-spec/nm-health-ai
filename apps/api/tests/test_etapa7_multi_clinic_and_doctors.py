"""Etapa 7 Tests: Multi-Clinic Tenant Isolation (Clinic A vs Clinic B) + Multi-Doctor Routing."""

import json
import os
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_stage7_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test7.db'}"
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


def run_stage7_tests() -> None:
    with TestClient(app) as client:
        # 1) Login Clinic A (Dr. Ricardo Mendes & Dra. Juliana Rocha)
        clinic_a_doc1_h = _login(client, "ricardo.mendes@clinicamodelo.example", "Medico@2026")
        clinic_a_doc2_h = _login(client, "juliana.rocha@clinicamodelo.example", "Cardio@2026")

        docs_a = client.get("/api/doctors", headers=clinic_a_doc1_h).json()
        assert len(docs_a) == 2
        ricardo = next(d for d in docs_a if "Ricardo" in d["full_name"])
        juliana = next(d for d in docs_a if "Juliana" in d["full_name"])

        # Filter patients by doctor inside Clinic A + strict per-doctor isolation for Dra. Juliana (role='doctor')
        ricardo_pts = client.get("/api/patients", headers=clinic_a_doc1_h, params={"doctor_id": ricardo["id"]}).json()
        juliana_pts = client.get("/api/patients", headers=clinic_a_doc2_h).json()  # Even WITHOUT doctor_id param, Juliana sees ONLY her own!
        assert any("Maria Clara" in p["full_name"] for p in ricardo_pts)
        assert all("João Carlos" not in p["full_name"] for p in ricardo_pts)
        assert len(juliana_pts) == 1 and "João Carlos" in juliana_pts[0]["full_name"]

        # Dra. Juliana (role='doctor') MUST get 403 Forbidden trying to access Dr. Ricardo's patient Maria Clara!
        maria_id_a = next(p["id"] for p in ricardo_pts if "Maria Clara" in p["full_name"])
        assert client.get(f"/api/patients/{maria_id_a}/chart", headers=clinic_a_doc2_h).status_code == 403
        # Dra. Juliana MUST get 403 Forbidden trying to modify clinic-wide integrations or add another doctor!
        assert client.patch("/api/integrations/settings", headers=clinic_a_doc2_h, json={"ai_provider": "gemini"}).status_code == 403
        assert (
            client.post(
                "/api/doctors",
                headers=clinic_a_doc2_h,
                json={
                    "full_name": "Dr. Intruso",
                    "email": "intruso@example.com",
                    "password": "Password123",
                    "specialty": "Geral",
                    "crm": "CRM-SP 000001",
                },
            ).status_code
            == 403
        )

        # 2) Super Admin (Network Machine) SaaS control + LGPD firewall + Onboarding Clinic B
        # Regular clinic users MUST get 403 on /api/admin/clinics and public /api/auth/register-clinic MUST NOT exist
        assert client.get("/api/admin/clinics", headers=clinic_a_doc1_h).status_code == 403
        assert client.get("/api/admin/clinics", headers=clinic_a_doc2_h).status_code == 403
        assert client.post("/api/auth/register-clinic", json={}).status_code == 404

        super_admin_h = _login(client, "admin@networkmachine.example", "AdminNM@2026")
        admin_list = client.get("/api/admin/clinics", headers=super_admin_h)
        assert admin_list.status_code == 200
        assert len(admin_list.json()) == 1

        # LGPD Firewall: Super Admin MUST get 403 trying to list patients, read charts, or list appointments!
        assert client.get("/api/patients", headers=super_admin_h).status_code == 403
        assert client.get(f"/api/patients/{maria_id_a}/chart", headers=super_admin_h).status_code == 403
        assert client.get("/api/appointments", headers=super_admin_h).status_code == 403

        # Super Admin onboards brand-new Clinic B ("Instituto Cardio Vida")
        reg_b = client.post(
            "/api/admin/clinics",
            headers=super_admin_h,
            json={
                "clinic_name": "Instituto Cardio Vida",
                "specialty_focus": "Cardiologia Preventiva",
                "plan_tier": "clinica",
                "whatsapp_phone_display": "+55 11 95555-1000",
                "owner_full_name": "Dr. Marcos Almeida",
                "owner_email": "marcos@cardiovida.example",
                "owner_password": "CardioVida@2026",
                "owner_specialty": "Cardiologia",
                "owner_crm": "CRM-SP 998877",
            },
        )
        assert reg_b.status_code == 200, reg_b.text
        clinic_b_summary = reg_b.json()
        assert clinic_b_summary["plan_tier"] == "clinica"
        assert clinic_b_summary["active"] is True
        clinic_b_id = clinic_b_summary["id"]

        # Dr. Marcos logs into Clinic B via normal /api/auth/login + MFA
        clinic_b_h = _login(client, "marcos@cardiovida.example", "CardioVida@2026")

        # Clinic B must start completely clean & isolated
        assert client.get("/api/patients", headers=clinic_b_h).json() == []
        assert client.get("/api/appointments", headers=clinic_b_h).json() == []
        channels_b = client.get("/api/whatsapp-channels", headers=clinic_b_h).json()
        assert len(channels_b) == 1
        clinic_b_pn_id = channels_b[0]["phone_number_id"]

        # Cross-tenant security check: Clinic B CANNOT view Clinic A's Maria Clara chart (must return 404)
        maria_id = next(p["id"] for p in ricardo_pts if "Maria Clara" in p["full_name"])
        assert client.get(f"/api/patients/{maria_id}/chart", headers=clinic_b_h).status_code == 404

        # Create a patient in Clinic B -> Clinic A CANNOT see them
        p_b = client.post(
            "/api/patients",
            headers=clinic_b_h,
            json={
                "full_name": "Helena Nogueira (Clínica B)",
                "birth_date": "1975-11-02",
                "sex": "F",
                "phone_e164": "+5511944440001",
            },
        ).json()
        assert client.get(f"/api/patients/{p_b['id']}/chart", headers=clinic_a_doc1_h).status_code == 404

        # 3) Meta Webhook multi-clinic routing via metadata.phone_number_id -> lands ONLY in Clinic B!
        wh_b = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "metadata": {"phone_number_id": clinic_b_pn_id},
                                "messages": [
                                    {
                                        "from": "5511944440001",
                                        "id": "wamid.clinicb.001",
                                        "type": "text",
                                        "text": {"body": "Quero agendar consulta"},
                                    }
                                ],
                            }
                        }
                    ]
                }
            ]
        }
        wh_res = client.post(
            "/api/webhooks/whatsapp",
            content=json.dumps(wh_b).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert wh_res.status_code == 200 and wh_res.json()["processed_messages"] == 1

        msgs_b = client.get(
            "/api/whatsapp/messages", headers=clinic_b_h, params={"phone_e164": "+5511944440001"}
        ).json()
        assert any("Dr. Marcos Almeida" in m["body_text"] for m in msgs_b)
        # Clinic A must have ZERO messages for Clinic B's patient phone!
        msgs_a_check = client.get(
            "/api/whatsapp/messages", headers=clinic_a_doc1_h, params={"phone_e164": "+5511944440001"}
        ).json()
        assert msgs_a_check == []

        # 4) Multi-Doctor switching inside Clinic A ("trocar médico" -> Dra. Juliana Rocha)
        r_switch = client.post(
            "/api/whatsapp/simulate/text",
            headers=clinic_a_doc1_h,
            json={"phone_e164": "+5511999990002", "text": "Trocar médico"},
        )
        assert r_switch.status_code == 200
        assert any("Juliana Rocha" in qr for qr in r_switch.json()[-1]["quick_replies"])

        juliana_qr = next(qr for qr in r_switch.json()[-1]["quick_replies"] if "Juliana" in qr)
        r_picked = client.post(
            "/api/whatsapp/simulate/text",
            headers=clinic_a_doc1_h,
            json={"phone_e164": "+5511999990002", "text": juliana_qr},
        )
        assert "Dra. Juliana Rocha" in r_picked.json()[-1]["body_text"]

        # Now Ana asks to schedule -> gets Dra. Juliana's slots and books with Dra. Juliana!
        r_slots = client.post(
            "/api/whatsapp/simulate/text",
            headers=clinic_a_doc1_h,
            json={"phone_e164": "+5511999990002", "text": "Agendar consulta"},
        )
        assert "Dra. Juliana Rocha" in r_slots.json()[-1]["body_text"]
        r_booked = client.post(
            "/api/whatsapp/simulate/text",
            headers=clinic_a_doc1_h,
            json={"phone_e164": "+5511999990002", "text": r_slots.json()[-1]["quick_replies"][0]},
        )
        assert "Médico: Dra. Juliana Rocha" in r_booked.json()[-1]["body_text"]

        juliana_appts = client.get(
            "/api/appointments", headers=clinic_a_doc2_h, params={"doctor_id": juliana["id"]}
        ).json()
        assert any(a["doctor_id"] == juliana["id"] and "Ana Beatriz" in a["patient_name"] for a in juliana_appts)

        # 5) Automatic per-seat billing check on Clinic A (Professional: 2 docs = R$ 398, next doc = +R$ 199 -> R$ 597)
        bill_a = client.get("/api/billing/summary", headers=clinic_a_doc1_h).json()
        assert bill_a["plan_tier"] == "professional"
        assert bill_a["monthly_total_brl"] == 398.0
        assert bill_a["next_doctor_increment_brl"] == 199.0
        assert bill_a["next_monthly_total_brl"] == 597.0

        # Trying to add a 3rd doctor to Clinic A WITHOUT confirm_billing_upgrade=True MUST return 400!
        no_confirm = client.post(
            "/api/doctors",
            headers=clinic_a_doc1_h,
            json={
                "full_name": "Dr. Sem Aceite",
                "email": "sem.aceite@clinicamodelo.example",
                "password": "Password123",
                "specialty": "Clínica Médica",
                "crm": "CRM-SP 777777",
                "confirm_billing_upgrade": False,
            },
        )
        assert no_confirm.status_code == 400

        # Confirming billing upgrade adds 3rd doctor and automatically bumps Clinic A monthly_total_brl to R$ 597!
        yes_confirm = client.post(
            "/api/doctors",
            headers=clinic_a_doc1_h,
            json={
                "full_name": "Dr. Carlos Eduardo",
                "email": "carlos.eduardo@clinicamodelo.example",
                "password": "Password123",
                "specialty": "Clínica Médica",
                "crm": "CRM-SP 888888",
                "confirm_billing_upgrade": True,
            },
        )
        assert yes_confirm.status_code == 200
        bill_a_after = client.get("/api/billing/summary", headers=clinic_a_doc1_h).json()
        assert bill_a_after["active_doctors_count"] == 3
        assert bill_a_after["monthly_total_brl"] == 597.0

        # Clinic B is on "clinica" plan (up to 4 doctors included at R$ 699 -> adding 2nd doctor has R$ 0 increment!)
        bill_b_before = client.get("/api/billing/summary", headers=clinic_b_h).json()
        assert bill_b_before["monthly_total_brl"] == 699.0
        assert bill_b_before["next_doctor_increment_brl"] == 0.0

        # Add a new doctor inside Clinic B -> immediately available in GET /api/doctors, stays R$ 699
        add_doc_b = client.post(
            "/api/doctors",
            headers=clinic_b_h,
            json={
                "full_name": "Dra. Beatriz Vasconcelos",
                "email": "beatriz@cardiovida.example",
                "password": "Beatriz@2026",
                "specialty": "Endocrinologia",
                "crm": "CRM-SP 112233",
            },
        )
        assert add_doc_b.status_code == 200
        assert len(client.get("/api/doctors", headers=clinic_b_h).json()) == 2
        assert client.get("/api/billing/summary", headers=clinic_b_h).json()["monthly_total_brl"] == 699.0

        # Verify Super Admin /api/admin/clinics reflects exact recalculated MRR (Clinic A R$ 597 + Clinic B R$ 699)
        admin_clinics_now = client.get("/api/admin/clinics", headers=super_admin_h).json()
        by_name = {c["name"]: c for c in admin_clinics_now}
        assert by_name["Instituto Cardio Vida"]["monthly_total_brl"] == 699.0
        assert by_name["Clínica Modelo NM — Endocrinologia e Cardiologia"]["monthly_total_brl"] == 597.0

        # Super Admin adds a Secretary (no extra charge) & a 4th Doctor (+R$ 199 -> R$ 796) directly from /admin!
        clinic_a_id = by_name["Clínica Modelo NM — Endocrinologia e Cardiologia"]["id"]
        add_sec_admin = client.post(
            f"/api/admin/clinics/{clinic_a_id}/team",
            headers=super_admin_h,
            json={
                "role": "secretary",
                "full_name": "Fernanda Recepção",
                "email": "fernanda.rec@clinicamodelo.example",
                "password": "Password123",
            },
        )
        assert add_sec_admin.status_code == 200
        assert add_sec_admin.json()["clinic_summary"]["monthly_total_brl"] == 597.0

        add_doc_admin = client.post(
            f"/api/admin/clinics/{clinic_a_id}/team",
            headers=super_admin_h,
            json={
                "role": "doctor",
                "full_name": "Dra. Marina Costa",
                "email": "marina.costa@clinicamodelo.example",
                "password": "Password123",
                "specialty": "Dermatologia",
                "crm": "CRM-SP 445566",
            },
        )
        assert add_doc_admin.status_code == 200
        assert add_doc_admin.json()["clinic_summary"]["doctors_count"] == 4
        assert add_doc_admin.json()["clinic_summary"]["monthly_total_brl"] == 796.0

        # 6) Super Admin suspends Clinic B -> Clinic B token and login MUST get 403; reactivate -> 200 again!
        susp = client.patch(
            f"/api/admin/clinics/{clinic_b_id}",
            headers=super_admin_h,
            json={"active": False, "plan_tier": "premium"},
        )
        assert susp.status_code == 200 and susp.json()["active"] is False and susp.json()["plan_tier"] == "premium"
        assert client.get("/api/patients", headers=clinic_b_h).status_code == 403
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "marcos@cardiovida.example", "password": "CardioVida@2026"},
            ).status_code
            == 403
        )

        # Reactivate Clinic B -> access restored
        react = client.patch(
            f"/api/admin/clinics/{clinic_b_id}",
            headers=super_admin_h,
            json={"active": True},
        )
        assert react.status_code == 200 and react.json()["active"] is True
        assert client.get("/api/patients", headers=clinic_b_h).status_code == 200

    print("ETAPA 7 TESTS PASSED!")


if __name__ == "__main__":
    run_stage7_tests()

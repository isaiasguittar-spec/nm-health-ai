"""Tests for Password & MFA Reset (Super Admin, Clinic Director, and Self-Service Forgot/Reset Password)."""

import io
import os
import tempfile
import zipfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nm_health_pwdreset_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test_reset.db'}"
os.environ["LOCAL_STORAGE_DIR"] = str(Path(_tmp) / "private_storage")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    s1 = client.post("/api/auth/login", json={"email": email, "password": password})
    assert s1.status_code == 200, s1.text
    chal = s1.json()
    s2 = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": chal["mfa_challenge_token"], "totp_code": chal["dev_totp_hint"]},
    )
    assert s2.status_code == 200, s2.text
    return {"Authorization": f"Bearer {s2.json()['access_token']}"}


def run_password_reset_tests() -> None:
    with TestClient(app) as client:
        admin_h = _login(client, "admin@networkmachine.example", "AdminNM@2026")
        owner_h = _login(client, "ricardo.mendes@clinicamodelo.example", "Medico@2026")
        juliana_h = _login(client, "juliana.rocha@clinicamodelo.example", "Cardio@2026")

        clinics = client.get("/api/admin/clinics", headers=admin_h).json()
        clinic_id = clinics[0]["id"]
        team = client.get(f"/api/admin/clinics/{clinic_id}/team", headers=admin_h).json()
        juliana = next(m for m in team if "juliana" in m["email"])
        camila = next(m for m in team if "recepcao" in m["email"])

        # 1) Super Admin resets Dra. Juliana's password -> temp password works, old fails!
        r_admin = client.post(
            f"/api/admin/clinics/{clinic_id}/team/{juliana['id']}/reset-password",
            headers=admin_h,
            json={},
        )
        assert r_admin.status_code == 200, r_admin.text
        temp_juliana = r_admin.json()["temporary_password"]
        assert temp_juliana and temp_juliana.startswith("Nm@")
        assert (
            client.post("/api/auth/login", json={"email": juliana["email"], "password": "Cardio@2026"}).status_code
            == 401
        )
        _login(client, juliana["email"], temp_juliana)

        # 2) Isolated doctor CANNOT reset someone else's password -> 403!
        assert (
            client.post(f"/api/team/{camila['id']}/reset-password", headers=juliana_h, json={}).status_code == 403
        )

        # 3) Clinic Director resets secretary Camila's password -> temp password works!
        r_owner = client.post(f"/api/team/{camila['id']}/reset-password", headers=owner_h, json={})
        assert r_owner.status_code == 200, r_owner.text
        temp_camila = r_owner.json()["temporary_password"]
        assert temp_camila
        _login(client, camila["email"], temp_camila)

        # 4) Self-service "Esqueci minha senha" -> single-use 30-min token works ONCE and fails on reuse!
        fp = client.post("/api/auth/forgot-password", json={"email": camila["email"]})
        assert fp.status_code == 200
        dev_url = fp.json()["dev_reset_url"]
        assert dev_url and "token=" in dev_url
        token = dev_url.split("token=", 1)[1]

        rp1 = client.post("/api/auth/reset-password", json={"reset_token": token, "new_password": "NovaSenha@2026"})
        assert rp1.status_code == 200
        _login(client, camila["email"], "NovaSenha@2026")

        # Reusing the exact same token MUST return 400 (single-use cryptographic fingerprint check!)
        rp2 = client.post("/api/auth/reset-password", json={"reset_token": token, "new_password": "OutraSenha@2026"})
        assert rp2.status_code == 400

        # 5) MFA auto-hide after first login + re-expose after MFA reset
        # Camila already logged in above -> otpauth_uri MUST be hidden (None) and mfa_enrolled=True
        c_second = client.post("/api/auth/login", json={"email": camila["email"], "password": "NovaSenha@2026"})
        assert c_second.status_code == 200
        assert c_second.json()["mfa_enrolled"] is True
        assert c_second.json()["otpauth_uri"] is None

        # Clinic director resets Camila's MFA -> next login MUST expose new otpauth_uri and mfa_enrolled=False
        r_mfa = client.post(
            f"/api/team/{camila['id']}/reset-password",
            headers=owner_h,
            json={"reset_mfa": True},
        )
        assert r_mfa.status_code == 200 and r_mfa.json()["mfa_reset"] is True
        c_after_reset = client.post("/api/auth/login", json={"email": camila["email"], "password": "NovaSenha@2026"})
        assert c_after_reset.status_code == 200
        assert c_after_reset.json()["mfa_enrolled"] is False
        assert c_after_reset.json()["otpauth_uri"] and "otpauth://totp/" in c_after_reset.json()["otpauth_uri"]

        # 6) Super Admin Multi-Operator Management (create, anti-self-lockout, deactivate default, change own password)
        admins_initial = client.get("/api/admin/admins", headers=admin_h).json()
        assert len(admins_initial) == 1
        default_admin_id = admins_initial[0]["id"]

        # Cannot deactivate self -> 400!
        assert (
            client.patch(f"/api/admin/admins/{default_admin_id}", headers=admin_h, json={"active": False}).status_code
            == 400
        )

        # Create 2nd real Super Admin
        sa2 = client.post(
            "/api/admin/admins",
            headers=admin_h,
            json={
                "full_name": "Emerson Network Machine",
                "email": "emerson@networkmachine.com.br",
                "password": "FortePassword@2026",
            },
        )
        assert sa2.status_code == 200, sa2.text
        assert sa2.json()["active"] is True and sa2.json()["mfa_enrolled"] is False

        # Clinic owner CANNOT list or create Super Admins -> 403!
        assert client.get("/api/admin/admins", headers=owner_h).status_code == 403

        # 2nd Super Admin logs in (first login -> gets QR otpauth_uri)
        sa2_h = _login(client, "emerson@networkmachine.com.br", "FortePassword@2026")

        # 2nd Super Admin changes own password
        ch_ok = client.post(
            "/api/admin/me/change-password",
            headers=sa2_h,
            json={"current_password": "FortePassword@2026", "new_password": "NovaForte@2026"},
        )
        assert ch_ok.status_code == 200, ch_ok.text
        sa2_h = _login(client, "emerson@networkmachine.com.br", "NovaForte@2026")

        # 2nd Super Admin deactivates default seeded admin@networkmachine.example
        deact = client.patch(f"/api/admin/admins/{default_admin_id}", headers=sa2_h, json={"active": False})
        assert deact.status_code == 200 and deact.json()["active"] is False

        # Old admin token is IMMEDIATELY rejected (403) and cannot login again (403)
        assert client.get("/api/admin/clinics", headers=admin_h).status_code == 403
        assert (
            client.post(
                "/api/auth/login",
                json={"email": "admin@networkmachine.example", "password": "AdminNM@2026"},
            ).status_code
            == 403
        )

        # 2nd Super Admin can reactivate & reset MFA of 1st admin
        react = client.patch(f"/api/admin/admins/{default_admin_id}", headers=sa2_h, json={"active": True})
        assert react.status_code == 200 and react.json()["active"] is True
        rmfa = client.post(
            f"/api/admin/admins/{default_admin_id}/reset-password",
            headers=sa2_h,
            json={"reset_mfa": True},
        )
        assert rmfa.status_code == 200 and rmfa.json()["mfa_reset"] is True

        # 7) Clinic Team Edit, Deactivate/Reactivate with MRR Recalc, Patient Transfer & Secretary Replacement
        ricardo = next(m for m in team if m["role"] == "owner")
        # Edit Dra. Juliana's profile via Super Admin
        ed = client.patch(
            f"/api/admin/clinics/{clinic_id}/team/{juliana['id']}",
            headers=sa2_h,
            json={"full_name": "Dra. Juliana Rocha Silva", "specialty": "Cardiologia Clínica"},
        )
        assert ed.status_code == 200 and ed.json()["full_name"] == "Dra. Juliana Rocha Silva"
        assert ed.json()["clinic_summary"]["doctors_count"] == 2
        assert ed.json()["clinic_summary"]["monthly_total_brl"] == 398.0

        # Deactivate Dra. Juliana transferring her patients to Dr. Ricardo -> MRR drops 398 -> 199!
        deact_doc = client.patch(
            f"/api/admin/clinics/{clinic_id}/team/{juliana['id']}",
            headers=sa2_h,
            json={"active": False, "transfer_patients_to_doctor_id": ricardo["id"]},
        )
        assert deact_doc.status_code == 200, deact_doc.text
        assert deact_doc.json()["active"] is False
        assert deact_doc.json()["clinic_summary"]["doctors_count"] == 1
        assert deact_doc.json()["clinic_summary"]["monthly_total_brl"] == 199.0

        # Dra. Juliana's existing token is immediately blocked (403) and she disappears from /api/doctors
        assert client.get("/api/patients", headers=juliana_h).status_code == 403
        active_docs = client.get("/api/doctors", headers=owner_h).json()
        assert len(active_docs) == 1 and active_docs[0]["id"] == ricardo["id"]

        # Patient João Carlos (formerly Dra. Juliana's) is now assigned to Dr. Ricardo!
        pts_after = client.get("/api/patients", headers=owner_h).json()
        joao = next(p for p in pts_after if "João Carlos" in p["full_name"])
        assert joao["primary_doctor_id"] == ricardo["id"]

        # Cannot deactivate the ONLY remaining active doctor -> 400!
        assert (
            client.patch(
                f"/api/admin/clinics/{clinic_id}/team/{ricardo['id']}",
                headers=sa2_h,
                json={"active": False},
            ).status_code
            == 400
        )

        # Clinic Director deactivates old secretary & adds a new replacement secretary (R$ 0 extra)
        deact_sec = client.patch(f"/api/team/{camila['id']}", headers=owner_h, json={"active": False})
        assert deact_sec.status_code == 200 and deact_sec.json()["active"] is False
        new_sec = client.post(
            "/api/team/secretaries",
            headers=owner_h,
            json={
                "full_name": "Marina Costa",
                "email": "marina.recepcao@clinicamodelo.example",
                "password": "Marina@2026",
            },
        )
        assert new_sec.status_code == 200 and new_sec.json()["role"] == "secretary"
        assert client.get("/api/billing/summary", headers=owner_h).json()["monthly_total_brl"] == 199.0

        # Reactivate Dra. Juliana -> MRR returns to 398 automatically!
        react_doc = client.patch(f"/api/team/{juliana['id']}", headers=owner_h, json={"active": True})
        assert react_doc.status_code == 200 and react_doc.json()["active"] is True
        assert client.get("/api/billing/summary", headers=owner_h).json()["monthly_total_brl"] == 398.0

        # 8) LGPD / CFM Portability Exports (Patient Dossier ZIP + Clinic Full Backup ZIP + RBAC)
        maria = next(p for p in pts_after if "Maria Clara" in p["full_name"])

        # Clinic director exports Maria Clara's full dossier ZIP
        pzip_res = client.get(f"/api/patients/{maria['id']}/export-zip", headers=owner_h)
        assert pzip_res.status_code == 200 and "application/zip" in pzip_res.headers["content-type"]
        with zipfile.ZipFile(io.BytesIO(pzip_res.content)) as zf:
            names = zf.namelist()
            pdf_files = [n for n in names if n.endswith(".pdf") and n.startswith("Prontuario_Completo_")]
            assert len(pdf_files) == 1
            assert zf.read(pdf_files[0]).startswith(b"%PDF-")
            assert "dados_estruturados.json" in names
            assert any(n.startswith("Exames_Originais/") for n in names)

        # RBAC on patient export: isolated doctor CANNOT export another doctor's patient (403); Super Admin blocked (403)
        assert client.get(f"/api/patients/{maria['id']}/export-zip", headers=juliana_h).status_code == 403
        assert client.get(f"/api/patients/{maria['id']}/export-zip", headers=sa2_h).status_code == 403

        # Clinic Director downloads full clinic backup ZIP
        czip_res = client.get("/api/clinic/backup-zip", headers=owner_h)
        assert czip_res.status_code == 200 and "application/zip" in czip_res.headers["content-type"]
        with zipfile.ZipFile(io.BytesIO(czip_res.content)) as zf:
            cnames = zf.namelist()
            assert "LEIA_ME_BACKUP_LGPD.txt" in cnames
            assert "clinica_resumo.json" in cnames
            assert any("Prontuario_Completo_" in n for n in cnames)

        # RBAC on clinic full backup: non-owner doctor & Super Admin get 403!
        assert client.get("/api/clinic/backup-zip", headers=juliana_h).status_code == 403
        assert client.get("/api/clinic/backup-zip", headers=sa2_h).status_code == 403

        # 9) Persistent Platform Infrastructure Settings + Per-Clinic WhatsApp Phone Number ID & Encrypted Token
        from app.core.config import settings as rt_settings
        from app.core.database import SessionLocal
        from app.services.platform_settings import load_platform_settings_into_runtime
        from app.services.whatsapp_engine import _resolve_clinic_outbound_credentials

        upd_int = client.patch(
            "/api/integrations/settings",
            headers=sa2_h,
            json={
                "ai_provider": "gemini",
                "gemini_api_key": "AIza-Test-Persist-Key",
                "gemini_model": "gemini-2.5-flash",
                "whatsapp_mode": "simulator",
                "meta_access_token": "EAAG-Global-Persist-Token",
            },
        )
        assert upd_int.status_code == 200 and upd_int.json()["gemini_api_key_configured"] is True

        # Simulate server restart by clearing runtime settings and reloading from DB
        rt_settings.gemini_api_key = ""
        rt_settings.meta_access_token = ""
        with SessionLocal() as sdb:
            load_platform_settings_into_runtime(sdb)
            assert rt_settings.gemini_api_key == "AIza-Test-Persist-Key"
            assert rt_settings.meta_access_token == "EAAG-Global-Persist-Token"

        # Bind official Meta Phone Number ID + encrypted per-clinic token to clinic
        upd_wa = client.patch(
            f"/api/admin/clinics/{clinic_id}",
            headers=sa2_h,
            json={
                "whatsapp_phone_display": "+55 11 3333-4444",
                "whatsapp_phone_number_id": "482910472910384",
                "whatsapp_access_token": "EAAG-Clinic-Custom-Token",
            },
        )
        assert upd_wa.status_code == 200, upd_wa.text
        assert upd_wa.json()["whatsapp_phone_number_id"] == "482910472910384"
        assert upd_wa.json()["whatsapp_has_custom_token"] is True

        with SessionLocal() as sdb:
            pn_id, tok = _resolve_clinic_outbound_credentials(sdb, clinic_id)
            assert pn_id == "482910472910384"
            assert tok == "EAAG-Clinic-Custom-Token"

        # Clear custom token -> falls back to global token cleanly
        clr_wa = client.patch(
            f"/api/admin/clinics/{clinic_id}",
            headers=sa2_h,
            json={"clear_whatsapp_access_token": True},
        )
        assert clr_wa.status_code == 200 and clr_wa.json()["whatsapp_has_custom_token"] is False

    print("ALL AUTH, MULTI-ADMIN, TEAM, LGPD BACKUP & MULTI-CLINIC WHATSAPP TESTS PASSED!")


if __name__ == "__main__":
    run_password_reset_tests()

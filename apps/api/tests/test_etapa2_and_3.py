"""Etapa 2 & 3 Tests: Auth/MFA/RBAC, Patient & Schedule CRUD, Direct Upload, and Meta Cloud API Webhook."""

import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.mkdtemp(prefix="nm_health_stage23_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test23.db'}"
os.environ["LOCAL_STORAGE_DIR"] = str(Path(_tmp) / "private_storage")

from fastapi.testclient import TestClient  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.exam_parser import generate_synthetic_lab_pdf  # noqa: E402
from app.services.meta_whatsapp import meta_client  # noqa: E402


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    s1 = client.post("/api/auth/login", json={"email": email, "password": password})
    assert s1.status_code == 200
    chal = s1.json()
    # Invalid TOTP must fail
    bad = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": chal["mfa_challenge_token"], "totp_code": "000000"},
    )
    assert bad.status_code == 401
    # Valid TOTP succeeds
    s2 = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": chal["mfa_challenge_token"], "totp_code": chal["dev_totp_hint"]},
    )
    assert s2.status_code == 200
    return {"Authorization": f"Bearer {s2.json()['access_token']}"}


def run_stage23_tests() -> None:
    with TestClient(app) as client:
        doc_h = _login(client, "ricardo.mendes@clinicamodelo.example", "Medico@2026")
        sec_h = _login(client, "recepcao@clinicamodelo.example", "Recepcao@2026")

        # 1) RBAC: Secretary can create patients & manage schedules, CANNOT prescribe or edit exams
        new_p_resp = client.post(
            "/api/patients",
            headers=sec_h,
            json={
                "full_name": "Carlos Eduardo Prado",
                "birth_date": "1968-08-19",
                "sex": "M",
                "cpf": "44455566677",
                "allergies_text": "Penicilina",
                "chronic_conditions_text": "Hipertensão",
                "phone_e164": "+5511977770009",
                "contact_label": "Próprio",
                "relationship_type": "self",
            },
        )
        assert new_p_resp.status_code == 200
        carlos = new_p_resp.json()
        assert carlos["primary_phone"] == "+5511977770009"

        # Secretary trying to issue prescription -> MUST be 403 Forbidden
        sec_rx = client.post(
            "/api/prescriptions",
            headers=sec_h,
            json={
                "patient_id": carlos["id"],
                "items": [
                    {
                        "medication_name": "Losartana",
                        "dosage": "50 mg",
                        "frequency_text": "1x ao dia",
                        "schedule_times": ["08:00"],
                    }
                ],
            },
        )
        assert sec_rx.status_code == 403

        # Secretary viewing chart sees documents exist, but clinical exam values & prescriptions are masked (empty)
        sec_chart = client.get(f"/api/patients/{carlos['id']}/chart", headers=sec_h).json()
        assert sec_chart["prescriptions"] == []

        # 2) Schedule CRUD dynamically reflected in available slots
        sched = client.get("/api/schedules", headers=doc_h).json()
        assert len(sched) == 7
        updated_days = [
            {
                "weekday": d["weekday"],
                "start_time": "09:00",
                "end_time": "17:00",
                "slot_duration_min": 45,
                "active": d["weekday"] < 6,  # Enable Saturday too
            }
            for d in sched
        ]
        put_res = client.put("/api/schedules", headers=doc_h, json=updated_days)
        assert put_res.status_code == 200
        assert put_res.json()[5]["active"] is True
        assert put_res.json()[0]["slot_duration_min"] == 45

        # 3) Direct Portal Exam Upload
        pdf_bytes = generate_synthetic_lab_pdf(
            patient_name="Carlos Eduardo Prado",
            exam_date_str="11/12/2026",
            lab_name="Laboratório Delboni",
            page1_rows=[("Glicemia de Jejum", "92", "mg/dL", "70 a 99 mg/dL")],
            page2_rows=[("Colesterol LDL", "155", "mg/dL", "Desejável: < 100 mg/dL")],
        )
        up_res = client.post(
            f"/api/patients/{carlos['id']}/documents",
            headers=doc_h,
            files={"file": ("carlos_exame.pdf", pdf_bytes, "application/pdf")},
        )
        assert up_res.status_code == 200
        assert len(up_res.json()["exam_results"]) == 2

        # 4) Meta WhatsApp Cloud API Webhook: Verify GET, HMAC signature check, and Media Document ingestion
        verify_ok = client.get(
            "/api/webhooks/whatsapp",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": settings.meta_verify_token,
                "hub.challenge": "998877",
            },
        )
        assert verify_ok.status_code == 200 and verify_ok.json() == 998877

        orig_secret = settings.meta_app_secret
        try:
            settings.meta_app_secret = "super-secret-meta-key"
            meta_payload = {
                "object": "whatsapp_business_account",
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "messages": [
                                        {
                                            "from": "5511977770009",
                                            "id": "wamid.meta.doc.001",
                                            "type": "document",
                                            "document": {
                                                "id": "meta-media-12345",
                                                "filename": "exame_whatsapp_meta.pdf",
                                                "caption": "Exame enviado pela API oficial Meta",
                                            },
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ],
            }
            raw_json = json.dumps(meta_payload).encode("utf-8")

            # Missing/bad signature -> 403
            assert client.post("/api/webhooks/whatsapp", content=raw_json).status_code == 403

            # Valid HMAC signature + mocked Meta media download -> ingests PDF straight into Carlos's chart!
            sig = "sha256=" + hmac.new(settings.meta_app_secret.encode(), raw_json, hashlib.sha256).hexdigest()
            with patch.object(meta_client, "download_media", return_value=(pdf_bytes, "application/pdf")):
                wh_res = client.post(
                    "/api/webhooks/whatsapp",
                    content=raw_json,
                    headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"},
                )
                assert wh_res.status_code == 200
                assert wh_res.json()["processed_messages"] == 1

            carlos_chart = client.get(f"/api/patients/{carlos['id']}/chart", headers=doc_h).json()
            assert len(carlos_chart["documents"]) == 2
            assert any(d["source"] == "whatsapp" for d in carlos_chart["documents"])
        finally:
            settings.meta_app_secret = orig_secret

        # 5) Meta Outbound Payload Formatting (Buttons <= 3 vs List > 3) & Integrations API
        btn_payload = meta_client.build_outbound_payload(
            to_phone_e164="+5511977770009",
            body_text="Confirma presença?",
            quick_replies=["Sim, confirmo", "Remarcar"],
        )
        assert btn_payload["interactive"]["type"] == "button"

        list_payload = meta_client.build_outbound_payload(
            to_phone_e164="+5511977770009",
            body_text="Escolha um horário:",
            quick_replies=["Seg 09:00", "Seg 10:00", "Ter 09:00", "Ter 10:00"],
        )
        assert list_payload["interactive"]["type"] == "list"

        # Integrations API is now exclusive to Super Admin (clinic owner & secretary MUST get 403!)
        assert client.get("/api/integrations/settings", headers=doc_h).status_code == 403
        assert client.patch("/api/integrations/settings", headers=doc_h, json={"ai_provider": "gemini"}).status_code == 403
        assert client.patch("/api/integrations/settings", headers=sec_h, json={"ai_provider": "gemini"}).status_code == 403

        admin_h = _login(client, "admin@networkmachine.example", "AdminNM@2026")
        int_res = client.get("/api/integrations/settings", headers=admin_h)
        assert int_res.status_code == 200
        assert len(int_res.json()["suggested_templates"]) == 3

    print("ETAPA 2 & 3 TESTS PASSED!")


if __name__ == "__main__":
    run_stage23_tests()

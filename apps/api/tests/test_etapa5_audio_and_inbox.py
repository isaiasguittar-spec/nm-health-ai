"""Etapa 5 Tests: WhatsApp Audio Transcription (Simulator + Meta/Gemini Webhook) & Human Handoff Inbox."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

_tmp = tempfile.mkdtemp(prefix="nm_health_stage5_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test5.db'}"
os.environ["LOCAL_STORAGE_DIR"] = str(Path(_tmp) / "private_storage")

from fastapi.testclient import TestClient  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.meta_whatsapp import meta_client  # noqa: E402


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    s1 = client.post("/api/auth/login", json={"email": email, "password": password}).json()
    s2 = client.post(
        "/api/auth/verify-mfa",
        json={"mfa_challenge_token": s1["mfa_challenge_token"], "totp_code": s1["dev_totp_hint"]},
    ).json()
    return {"Authorization": f"Bearer {s2['access_token']}"}


def run_stage5_tests() -> None:
    with TestClient(app) as client:
        doc_h = _login(client, "ricardo.mendes@clinicamodelo.example", "Medico@2026")
        sec_h = _login(client, "recepcao@clinicamodelo.example", "Recepcao@2026")

        patients = client.get("/api/patients", headers=doc_h).json()
        ana = next(p for p in patients if "Ana Beatriz" in p["full_name"])

        # 1) Simulated Audio Preset -> Vital Diary (PA 13x8)
        aud_res = client.post(
            "/api/whatsapp/simulate/audio-preset",
            headers=doc_h,
            json={"phone_e164": "+5511999990002", "transcript": "minha pressão deu 13 por 8 hoje de manhã"},
        )
        assert aud_res.status_code == 200
        msgs = aud_res.json()
        assert msgs[0]["message_type"] == "audio"
        assert "Áudio transcrito" in msgs[0]["body_text"]
        assert "130x80 mmHg" in msgs[-1]["body_text"]

        ana_chart = client.get(f"/api/patients/{ana['id']}/chart", headers=doc_h).json()
        assert len(ana_chart["vital_logs"]) == 1

        # 2) Official Meta Webhook Audio + Mocked Gemini Transcription -> Booking Slots
        orig_provider, orig_key = settings.ai_provider, settings.gemini_api_key
        try:
            settings.ai_provider = "gemini"
            settings.gemini_api_key = "fake-gemini-key"

            fake_gemini = MagicMock()
            fake_gemini.raise_for_status.return_value = None
            fake_gemini.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "oi, queria agendar consulta"}]}}]
            }

            meta_audio_webhook = {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "messages": [
                                        {
                                            "from": "5511999990002",
                                            "id": "wamid.meta.aud.001",
                                            "type": "audio",
                                            "audio": {"id": "meta-audio-999"},
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                ]
            }

            with patch.object(meta_client, "download_media", return_value=(b"OggS-fake-audio", "audio/ogg")), patch(
                "app.services.audio_transcriber.httpx.Client"
            ) as mock_http:
                mock_http.return_value.__enter__.return_value.post.return_value = fake_gemini
                wh = client.post(
                    "/api/webhooks/whatsapp",
                    content=json.dumps(meta_audio_webhook).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                assert wh.status_code == 200 and wh.json()["processed_messages"] == 1

            thread = client.get(
                "/api/whatsapp/messages", headers=doc_h, params={"phone_e164": "+5511999990002"}
            ).json()
            assert "Horários disponíveis" in thread[-1]["body_text"]
        finally:
            settings.ai_provider, settings.gemini_api_key = orig_provider, orig_key

        # 3) Human Handoff -> Bot stays silent -> Secretary replies in Inbox -> Resolves back to Bot
        handoff_req = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_h,
            json={"phone_e164": "+5511999990002", "text": "Quero falar com a secretária"},
        )
        assert handoff_req.status_code == 200

        # Patient sends another message while in human_handoff -> bot MUST NOT hijack/auto-reply
        followup_msg = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_h,
            json={"phone_e164": "+5511999990002", "text": "Preciso da nota fiscal da última consulta"},
        )
        assert followup_msg.status_code == 200
        assert len(followup_msg.json()) == 1, "Bot should stay silent while in human_handoff!"

        # Secretary checks Inbox -> +5511999990002 is pinned at index 0 with needs_human=True
        convs = client.get("/api/inbox/conversations", headers=sec_h).json()
        assert convs[0]["phone_e164"] == "+5511999990002"
        assert convs[0]["needs_human"] is True

        # Secretary replies directly to patient's WhatsApp
        rep = client.post(
            "/api/inbox/conversations/%2B5511999990002/reply",
            headers=sec_h,
            json={"text": "Olá Ana! Já estou emitindo sua nota fiscal e envio em 5 minutos."},
        )
        assert rep.status_code == 200
        assert "Camila Ferreira" in rep.json()["body_text"]

        # Secretary resolves handoff -> returns conversation to automated bot mode
        res = client.post(
            "/api/inbox/conversations/%2B5511999990002/resolve",
            headers=sec_h,
            json={"closing_message": "Atendimento humano finalizado! Nosso assistente está disponível novamente."},
        )
        assert res.status_code == 200 and res.json()["state"] == "idle"

        # Verify bot responds automatically again
        bot_back = client.post(
            "/api/whatsapp/simulate/text",
            headers=doc_h,
            json={"phone_e164": "+5511999990002", "text": "Oi"},
        )
        assert len(bot_back.json()) == 2

    print("ETAPA 5 TESTS PASSED!")


if __name__ == "__main__":
    run_stage5_tests()

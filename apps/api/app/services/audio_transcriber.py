import base64
import logging
from typing import Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger("nm_health.audio_transcriber")

AUDIO_TRANSCRIPTION_PROMPT = (
    "Transcreva exatamente em português do Brasil o áudio enviado por um paciente de clínica médica. "
    "Retorne APENAS o texto transcrito, sem comentários, sem inventar palavras e preservando números "
    "(como horários, pressão arterial e glicemia)."
)


def transcribe_audio_bytes(
    content: bytes,
    mime_type: str,
    simulated_transcript: Optional[str] = None,
) -> Tuple[Optional[str], str]:
    """
    Transcribe patient WhatsApp voice notes (OGG/Opus, WebM, MP3, MP4, WAV).
    - Live mode (AI_PROVIDER=gemini + GEMINI_API_KEY): calls Gemini multimodal REST API.
    - Local simulator mode without key: uses simulated_transcript if provided.
    Returns: (transcribed_text_or_none, engine_label)
    """
    use_gemini = settings.ai_provider.lower() in ("gemini", "vertex") and bool(settings.gemini_api_key.strip())
    if use_gemini and content:
        try:
            api_key = settings.gemini_api_key.strip()
            model = settings.gemini_model.strip() or "gemini-2.5-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

            clean_mime = mime_type.split(";", 1)[0].strip() or "audio/ogg"
            b64_audio = base64.b64encode(content).decode("ascii")
            payload = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": AUDIO_TRANSCRIPTION_PROMPT},
                            {"inline_data": {"mime_type": clean_mime, "data": b64_audio}},
                        ],
                    }
                ],
                "generationConfig": {"temperature": 0.0},
            }
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()

            candidates = data.get("candidates", [])
            if candidates:
                text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "").strip()
                if text:
                    return text, f"gemini:{model}"
        except Exception as exc:
            logger.warning("gemini_audio_transcription_failed err=%s", type(exc).__name__)

    if simulated_transcript and simulated_transcript.strip():
        return simulated_transcript.strip(), "simulator_transcript"

    return None, "unconfigured"

import logging
from typing import List, Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger("nm_health.meta_whatsapp")

META_GRAPH_BASE = "https://graph.facebook.com/v21.0"


class MetaWhatsAppClient:
    """
    Official Meta WhatsApp Business Cloud API v21.0 client.
    - When WHATSAPP_MODE=simulator (default local): operates cleanly without network calls.
    - When WHATSAPP_MODE=meta and credentials are configured: dispatches real messages/templates
      and downloads authenticated patient media (PDFs/images) via Graph API.
    """

    @property
    def is_live_enabled(self) -> bool:
        return (
            settings.whatsapp_mode.lower() == "meta"
            and bool(settings.meta_access_token.strip())
            and bool(settings.meta_phone_number_id.strip())
        )

    def _headers(self, access_token: Optional[str] = None) -> dict[str, str]:
        token = (access_token or settings.meta_access_token).strip()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def can_send(self, *, phone_number_id: Optional[str] = None, access_token: Optional[str] = None) -> bool:
        eff_pn = (phone_number_id or settings.meta_phone_number_id).strip()
        eff_tok = (access_token or settings.meta_access_token).strip()
        return settings.whatsapp_mode.lower() == "meta" and bool(eff_pn) and bool(eff_tok)

    def build_outbound_payload(
        self,
        *,
        to_phone_e164: str,
        body_text: str,
        quick_replies: Optional[List[str]] = None,
    ) -> dict:
        to_digits = "".join(ch for ch in to_phone_e164 if ch.isdigit())
        if quick_replies and 1 <= len(quick_replies) <= 3:
            return {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to_digits,
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": body_text[:1024]},
                    "action": {
                        "buttons": [
                            {
                                "type": "reply",
                                "reply": {"id": f"btn_{idx}", "title": title[:20]},
                            }
                            for idx, title in enumerate(quick_replies)
                        ]
                    },
                },
            }
        if quick_replies and len(quick_replies) > 3:
            return {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to_digits,
                "type": "interactive",
                "interactive": {
                    "type": "list",
                    "body": {"text": body_text[:1024]},
                    "action": {
                        "button": "Ver opções",
                        "sections": [
                            {
                                "title": "Opções disponíveis",
                                "rows": [
                                    {"id": f"opt_{idx}", "title": title[:24]}
                                    for idx, title in enumerate(quick_replies[:10])
                                ],
                            }
                        ],
                    },
                },
            }
        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_digits,
            "type": "text",
            "text": {"preview_url": False, "body": body_text[:4096]},
        }

    def send_message(
        self,
        *,
        to_phone_e164: str,
        body_text: str,
        quick_replies: Optional[List[str]] = None,
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> Optional[str]:
        """Send via Meta Cloud API when live mode is active (supports per-clinic phone_number_id & token)."""
        eff_pn = (phone_number_id or settings.meta_phone_number_id).strip()
        eff_tok = (access_token or settings.meta_access_token).strip()
        if settings.whatsapp_mode.lower() != "meta" or not eff_pn or not eff_tok:
            return None

        url = f"{META_GRAPH_BASE}/{eff_pn}/messages"
        payload = self.build_outbound_payload(
            to_phone_e164=to_phone_e164,
            body_text=body_text,
            quick_replies=quick_replies,
        )
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, headers=self._headers(eff_tok), json=payload)
            resp.raise_for_status()
            data = resp.json()
            messages = data.get("messages", [])
            wamid = messages[0].get("id") if messages else None
            logger.info("meta_outbound_sent phone_number_id=%s wamid=%s", eff_pn, wamid)
            return wamid

    def send_template(
        self,
        *,
        to_phone_e164: str,
        template_name: str,
        body_params: List[str],
        language_code: str = "pt_BR",
        phone_number_id: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> Optional[str]:
        """Send an approved Meta Utility template (required outside 24h customer service window)."""
        eff_pn = (phone_number_id or settings.meta_phone_number_id).strip()
        eff_tok = (access_token or settings.meta_access_token).strip()
        if settings.whatsapp_mode.lower() != "meta" or not eff_pn or not eff_tok:
            return None

        to_digits = "".join(ch for ch in to_phone_e164 if ch.isdigit())
        url = f"{META_GRAPH_BASE}/{eff_pn}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": to_digits,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": p} for p in body_params],
                    }
                ],
            },
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, headers=self._headers(eff_tok), json=payload)
            resp.raise_for_status()
            data = resp.json()
            messages = data.get("messages", [])
            return messages[0].get("id") if messages else None

    def download_media(self, media_id: str, access_token: Optional[str] = None) -> Tuple[bytes, str]:
        """
        2-step authenticated media download from Meta Cloud API:
        1) GET /{media_id} -> returns temporary download URL & mime_type
        2) GET {download_url} with Bearer token -> returns raw file bytes
        """
        eff_tok = (access_token or settings.meta_access_token).strip()
        if not eff_tok:
            raise RuntimeError("META_ACCESS_TOKEN não configurado para download de mídia.")

        headers = {"Authorization": f"Bearer {eff_tok}"}
        with httpx.Client(timeout=30.0) as client:
            meta_resp = client.get(f"{META_GRAPH_BASE}/{media_id}", headers=headers)
            meta_resp.raise_for_status()
            info = meta_resp.json()
            media_url = info["url"]
            mime_type = info.get("mime_type", "application/octet-stream")

            file_resp = client.get(media_url, headers=headers)
            file_resp.raise_for_status()
            return file_resp.content, mime_type


meta_client = MetaWhatsAppClient()

SUGGESTED_META_UTILITY_TEMPLATES = [
    {
        "name": "nm_confirmacao_consulta_48h",
        "category": "UTILITY",
        "language": "pt_BR",
        "body": "Olá! A consulta de {{1}} com {{2}} está marcada para {{3}}. Podemos confirmar presença? Se tiver exames recentes, envie o PDF ou foto por aqui.",
    },
    {
        "name": "nm_orientacoes_link_seguro",
        "category": "UTILITY",
        "language": "pt_BR",
        "body": "Olá! {{1}} disponibilizou as orientações e plano de horários de {{2}}. Por privacidade (LGPD), acesse pelo link protegido: {{3}}",
    },
    {
        "name": "nm_lembrete_retorno_programado",
        "category": "UTILITY",
        "language": "pt_BR",
        "body": "Olá! O retorno programado de {{1}} com {{2}} está previsto para {{3}}. Exames previstos: {{4}}. Deseja ver horários disponíveis?",
    },
]

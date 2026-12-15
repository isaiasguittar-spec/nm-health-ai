"""Etapa 1 Tests: Gemini Multimodal exam extraction, low-confidence guardrail, and fallback."""

import io
import json
from unittest.mock import MagicMock, patch

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.core.config import settings
from app.services.exam_parser import parse_document_bytes


def _make_multiline_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(50, 780, "Laboratório Sabin - Data da Coleta: 10/11/2026")
    c.drawString(50, 740, "Hemoglobina Glicada")
    c.drawString(50, 725, "Resultado: 6,4 %")
    c.drawString(50, 690, "TSH Ultrassensível")
    c.drawString(50, 675, "Resultado: 3,20 mUI/L")
    c.showPage()
    c.save()
    return buf.getvalue()


def test_gemini_multimodal_photo_extraction() -> None:
    fake_gemini_response = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "lab_name": "Laboratório Fleury",
                                    "exam_date_iso": "2026-12-01",
                                    "exams": [
                                        {
                                            "analyte_raw_name": "Hemoglobina Glicada (HbA1c)",
                                            "analyte_canonical_code": "HBA1C",
                                            "value_numeric": 7.1,
                                            "value_text": "7,1",
                                            "unit": "%",
                                            "ref_raw_text": "Normal < 5,7%",
                                            "flag": "high",
                                            "source_page": 1,
                                            "confidence_score": 0.97,
                                        },
                                        {
                                            "analyte_raw_name": "Potássio Sérico",
                                            "analyte_canonical_code": "POTASSIO",
                                            "value_numeric": 4.9,
                                            "value_text": "4,9",
                                            "unit": "mEq/L",
                                            "ref_raw_text": "3,5 a 5,1 mEq/L",
                                            "flag": "normal",
                                            "source_page": 1,
                                            "confidence_score": 0.68,  # Low confidence -> forced review!
                                        },
                                    ],
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = fake_gemini_response

    orig_provider = settings.ai_provider
    orig_key = settings.gemini_api_key
    try:
        settings.ai_provider = "gemini"
        settings.gemini_api_key = "test-fake-key"
        with patch("app.services.exam_parser.httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_resp
            pages, items, status, summary = parse_document_bytes(
                b"\xff\xd8\xff\xe0fake-jpeg-bytes",
                "image/jpeg",
                "foto_exame_celular.jpg",
            )
            assert pages == 1
            assert len(items) == 2
            assert items[0].analyte_canonical_code == "HBA1C"
            assert items[0].value_numeric == 7.1
            assert items[0].flag == "high"
            # Confidence < 0.80 must force flag='review' and document status='needs_review'
            assert items[1].flag == "review"
            assert status == "needs_review"
            assert "IA Multimodal" in summary
    finally:
        settings.ai_provider = orig_provider
        settings.gemini_api_key = orig_key


def test_multiline_heuristic_and_graceful_fallback() -> None:
    pdf_bytes = _make_multiline_pdf()
    orig_provider = settings.ai_provider
    orig_key = settings.gemini_api_key
    try:
        # Simulate Gemini outage -> must gracefully fall back to local PDF parser
        settings.ai_provider = "gemini"
        settings.gemini_api_key = "test-fake-key"
        with patch("app.services.exam_parser.httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__.return_value.post.side_effect = RuntimeError("Network timeout")
            pages, items, status, summary = parse_document_bytes(pdf_bytes, "application/pdf", "sabin.pdf")
            assert pages == 1
            assert status == "ready"
            by_code = {i.analyte_canonical_code: i for i in items}
            assert by_code["HBA1C"].value_numeric == 6.4
            assert by_code["TSH"].value_numeric == 3.2
            assert "Parser Local PDF" in summary
    finally:
        settings.ai_provider = orig_provider
        settings.gemini_api_key = orig_key


if __name__ == "__main__":
    test_gemini_multimodal_photo_extraction()
    test_multiline_heuristic_and_graceful_fallback()
    print("ETAPA 1 TESTS PASSED!")

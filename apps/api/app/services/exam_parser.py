import base64
import io
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional, Tuple

import httpx
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas

from app.core.config import settings

logger = logging.getLogger("nm_health.exam_parser")


@dataclass
class ExtractedExamItem:
    exam_date: date
    lab_name: str
    analyte_raw_name: str
    analyte_canonical_code: str
    value_numeric: Optional[float]
    value_text: str
    unit: str
    ref_raw_text: str
    flag: str  # normal | high | low | review
    source_page: int
    confidence_score: float


CANONICAL_PATTERNS = [
    {
        "code": "HBA1C",
        "label": "Hemoglobina Glicada (HbA1c)",
        "regex": r"(?:hemoglobina\s+glicada(?:\s*\(\s*hba1c\s*\))?|\bhba1c)\s*[:\-]\s*(\d+[.,]\d+|\d+)\s*(%)?",
        "default_unit": "%",
        "ref_text": "Normal: < 5,7% | Meta DM2: < 7,0%",
        "min": None,
        "max": 5.7,
    },
    {
        "code": "GLICEMIA_JEJUM",
        "label": "Glicemia de Jejum",
        "regex": r"glicemia(?:\s+de\s+jejum)?\s*[:\-]\s*(\d+[.,]?\d*)\s*(mg/dL)?",
        "default_unit": "mg/dL",
        "ref_text": "70 a 99 mg/dL",
        "min": 70.0,
        "max": 99.0,
    },
    {
        "code": "TSH",
        "label": "TSH Ultrassensível",
        "regex": r"\btsh(?:\s+ultrassens[ií]vel)?\s*[:\-]\s*(\d+[.,]\d+|\d+)\s*(mUI/L|uUI/mL)?",
        "default_unit": "mUI/L",
        "ref_text": "0,40 a 4,50 mUI/L",
        "min": 0.40,
        "max": 4.50,
    },
    {
        "code": "T4_LIVRE",
        "label": "T4 Livre",
        "regex": r"\bt4\s+livre\s*[:\-]\s*(\d+[.,]\d+|\d+)\s*(ng/dL)?",
        "default_unit": "ng/dL",
        "ref_text": "0,80 a 1,80 ng/dL",
        "min": 0.80,
        "max": 1.80,
    },
    {
        "code": "COLESTEROL_LDL",
        "label": "Colesterol LDL",
        "regex": r"(?:colesterol\s+ldl|\bldl(?:-c)?)\s*[:\-]\s*(\d+[.,]?\d*)\s*(mg/dL)?",
        "default_unit": "mg/dL",
        "ref_text": "Desejável: < 100 mg/dL",
        "min": None,
        "max": 100.0,
    },
    {
        "code": "COLESTEROL_HDL",
        "label": "Colesterol HDL",
        "regex": r"(?:colesterol\s+hdl|\bhdl(?:-c)?)\s*[:\-]\s*(\d+[.,]?\d*)\s*(mg/dL)?",
        "default_unit": "mg/dL",
        "ref_text": "Desejável: > 40 mg/dL",
        "min": 40.0,
        "max": None,
    },
    {
        "code": "TRIGLICERIDEOS",
        "label": "Triglicerídeos",
        "regex": r"triglicer[ií]deos\s*[:\-]\s*(\d+[.,]?\d*)\s*(mg/dL)?",
        "default_unit": "mg/dL",
        "ref_text": "Desejável: < 150 mg/dL",
        "min": None,
        "max": 150.0,
    },
    {
        "code": "CREATININA",
        "label": "Creatinina Sérica",
        "regex": r"creatinina(?:\s+s[eé]rica)?\s*[:\-]\s*(\d+[.,]\d+|\d+)\s*(mg/dL)?",
        "default_unit": "mg/dL",
        "ref_text": "0,60 a 1,20 mg/dL",
        "min": 0.60,
        "max": 1.20,
    },
    {
        "code": "VITAMINA_D",
        "label": "Vitamina D (25-OH)",
        "regex": r"vitamina\s+d(?:\s*\(?25-?oh\)?)?\s*[:\-]\s*(\d+[.,]?\d*)\s*(ng/mL)?",
        "default_unit": "ng/mL",
        "ref_text": "Desejável: 30 a 60 ng/mL",
        "min": 30.0,
        "max": 60.0,
    },
    {
        "code": "POTASSIO",
        "label": "Potássio Sérico",
        "regex": r"pot[aá]ssio(?:\s+s[eé]rico)?\s*[:\-]\s*(\d+[.,]\d+|\d+)\s*(mEq/L|mmol/L)?",
        "default_unit": "mEq/L",
        "ref_text": "3,5 a 5,1 mEq/L",
        "min": 3.5,
        "max": 5.1,
    },
]

GEMINI_EXTRACTION_PROMPT = """Você é um extrator documental clínico de alta precisão para laudos laboratoriais brasileiros.
REGRAS RÍGIDAS DE SEGURANÇA:
1. Extraia SOMENTE resultados claramente presentes no documento (PDF ou imagem).
2. NUNCA invente, complete ou deduza valores ausentes ou ilegíveis.
3. NUNCA emita diagnóstico médico ou sugestão terapêutica.
4. Preserve exatamente as unidades originais e o texto de referência do laboratório.
5. Para cada exame, informe a página exata (source_page, começando em 1) e confidence_score (0.0 a 1.0).
6. Se um número estiver borrado ou ambíguo, coloque flag="review" e confidence_score <= 0.70.
7. Normalize analyte_canonical_code em MAIÚSCULAS sem acentos (ex: HBA1C, GLICEMIA_JEJUM, TSH, T4_LIVRE, COLESTEROL_LDL, COLESTEROL_HDL, TRIGLICERIDEOS, CREATININA, VITAMINA_D, POTASSIO, HEMOGLOBINA, FERRITINA, UREIA, TGO, TGP).
"""

GEMINI_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "lab_name": {"type": "STRING"},
        "exam_date_iso": {"type": "STRING", "description": "Data da coleta no formato YYYY-MM-DD ou vazio"},
        "exams": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "analyte_raw_name": {"type": "STRING"},
                    "analyte_canonical_code": {"type": "STRING"},
                    "value_numeric": {"type": "NUMBER", "nullable": True},
                    "value_text": {"type": "STRING"},
                    "unit": {"type": "STRING"},
                    "ref_raw_text": {"type": "STRING"},
                    "flag": {"type": "STRING", "enum": ["normal", "high", "low", "review"]},
                    "source_page": {"type": "INTEGER"},
                    "confidence_score": {"type": "NUMBER"},
                },
                "required": [
                    "analyte_raw_name",
                    "analyte_canonical_code",
                    "value_text",
                    "unit",
                    "ref_raw_text",
                    "flag",
                    "source_page",
                    "confidence_score",
                ],
            },
        },
    },
    "required": ["lab_name", "exams"],
}


def _parse_br_float(raw: str) -> Optional[float]:
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return None


def _compute_flag(val: Optional[float], low: Optional[float], high: Optional[float]) -> str:
    if val is None:
        return "review"
    if high is not None and val > high:
        return "high"
    if low is not None and val < low:
        return "low"
    return "normal"


def _detect_exam_date(text: str) -> date:
    match = re.search(
        r"(?:data\s+da\s+coleta|coleta|data)\s*[:\-]?\s*(\d{2})/(\d{2})/(\d{4})",
        text,
        re.IGNORECASE,
    )
    if match:
        d, m, y = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            return date(y, m, d)
        except ValueError:
            pass
    return date.today()


def _detect_lab_name(text: str) -> str:
    for lab in [
        "Laboratório Fleury",
        "Laboratório Delboni",
        "Laboratório Sabin",
        "Laboratório Lavoisier",
        "Laboratório Hermes Pardini",
        "Laboratório Modelo SP",
        "Dasa",
    ]:
        if lab.lower() in text.lower():
            return lab
    match = re.search(r"(laborat[oó]rio\s+[A-Za-zÀ-ÿ0-9\s]{3,40})", text, re.IGNORECASE)
    if match:
        return match.group(1).strip().splitlines()[0]
    return "Laboratório Clínico"


def _parse_iso_date_safe(raw: Optional[str]) -> date:
    if raw:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(raw.strip(), fmt).date()
            except ValueError:
                continue
    return date.today()


def extract_with_gemini_multimodal(
    content: bytes,
    mime_type: str,
    file_name: str,
    page_count: int,
) -> Tuple[List[ExtractedExamItem], str, str]:
    """
    Call Gemini / Vertex AI multimodal REST API with strict JSON schema.
    Works for BOTH complex/scanned PDFs and mobile photos (JPEG/PNG/WEBP).
    """
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY não configurada.")

    model = settings.gemini_model.strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    b64_data = base64.b64encode(content).decode("ascii")
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": GEMINI_EXTRACTION_PROMPT},
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_data,
                        }
                    },
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "responseSchema": GEMINI_RESPONSE_SCHEMA,
        },
    }

    with httpx.Client(timeout=45.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()

    candidates = data.get("candidates", [])
    if not candidates:
        return [], "needs_review", "Modelo multimodal não retornou resultados. Revisar documento original."

    raw_text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "{}")
    parsed = json.loads(raw_text)

    lab_name = (parsed.get("lab_name") or "Laboratório Clínico").strip()
    exam_date = _parse_iso_date_safe(parsed.get("exam_date_iso"))
    items: List[ExtractedExamItem] = []

    for row in parsed.get("exams", []):
        conf = float(row.get("confidence_score", 0.85))
        flag = row.get("flag", "review")
        if conf < 0.80:
            flag = "review"
        src_page = max(1, min(int(row.get("source_page", 1)), max(1, page_count)))
        raw_val_text = str(row.get("value_text", "")).strip()
        val_num = row.get("value_numeric")
        if val_num is None and raw_val_text:
            val_num = _parse_br_float(raw_val_text)

        items.append(
            ExtractedExamItem(
                exam_date=exam_date,
                lab_name=lab_name,
                analyte_raw_name=str(row.get("analyte_raw_name", "Exame")).strip(),
                analyte_canonical_code=re.sub(
                    r"[^A-Z0-9_]", "_", str(row.get("analyte_canonical_code", "OUTRO")).upper()
                ),
                value_numeric=float(val_num) if val_num is not None else None,
                value_text=raw_val_text.replace(".", ","),
                unit=str(row.get("unit", "")).strip(),
                ref_raw_text=str(row.get("ref_raw_text", "")).strip(),
                flag=flag,
                source_page=src_page,
                confidence_score=round(conf, 2),
            )
        )

    if not items:
        return (
            [],
            "needs_review",
            f"IA Multimodal ({model}) analisou '{file_name}' sem encontrar exames legíveis. Revisar documento original.",
        )

    altered = sum(1 for i in items if i.flag in ("high", "low"))
    low_conf = sum(1 for i in items if i.flag == "review")
    summary = (
        f"[IA Multimodal {model}] {len(items)} exames extraídos de {file_name} ({lab_name}, {exam_date.strftime('%d/%m/%Y')}). "
        f"{altered} fora da referência, {low_conf} com baixa confiança — conferência médica obrigatória."
    )
    status = "needs_review" if low_conf > 0 else "ready"
    return items, status, summary


def _parse_multiline_fallback(
    page_num: int,
    page_text: str,
    exam_date: date,
    lab_name: str,
    found_codes: set[str],
) -> List[ExtractedExamItem]:
    """Secondary flexible parser for Brazilian lab PDFs where result is on the next line after 'Resultado:'."""
    extra: List[ExtractedExamItem] = []
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    for idx, line in enumerate(lines):
        low_line = line.lower()
        for spec in CANONICAL_PATTERNS:
            if spec["code"] in found_codes:
                continue
            label_key = spec["label"].split("(")[0].strip().lower()
            if label_key in low_line:
                window = " ".join(lines[idx : idx + 3])
                m = re.search(r"resultado\s*[:\-]?\s*(\d+[.,]\d+|\d+)\s*(%|mg/dL|mUI/L|uUI/mL|ng/dL|ng/mL|mEq/L)?", window, re.IGNORECASE)
                if m:
                    raw_val = m.group(1)
                    unit = m.group(2) or spec["default_unit"]
                    num_val = _parse_br_float(raw_val)
                    flag = _compute_flag(num_val, spec["min"], spec["max"])
                    extra.append(
                        ExtractedExamItem(
                            exam_date=exam_date,
                            lab_name=lab_name,
                            analyte_raw_name=spec["label"],
                            analyte_canonical_code=spec["code"],
                            value_numeric=num_val,
                            value_text=raw_val.replace(".", ","),
                            unit=unit,
                            ref_raw_text=spec["ref_text"],
                            flag=flag,
                            source_page=page_num,
                            confidence_score=0.90,
                        )
                    )
                    found_codes.add(spec["code"])
    return extra


def parse_document_bytes(
    content: bytes,
    mime_type: str,
    file_name: str,
) -> Tuple[int, List[ExtractedExamItem], str, str]:
    """
    Hybrid extraction pipeline:
    1) Determine page count for PDFs (1 for images)
    2) If AI_PROVIDER=gemini and GEMINI_API_KEY is configured:
       - Use Gemini multimodal directly for images, scanned PDFs, or complex layouts
    3) Otherwise (or fallback on provider error):
       - Use fast deterministic native PDF text extraction (pypdf) + multiline lab heuristics
    Returns: (page_count, extracted_items, ocr_status, summary_text)
    """
    page_count = 1
    pages_text: List[Tuple[int, str]] = []
    if mime_type == "application/pdf":
        reader = PdfReader(io.BytesIO(content))
        page_count = len(reader.pages)
        pages_text = [(idx + 1, (page.extract_text() or "")) for idx, page in enumerate(reader.pages)]

    use_gemini = settings.ai_provider.lower() in ("gemini", "vertex") and bool(settings.gemini_api_key.strip())
    if use_gemini:
        try:
            items, ocr_status, summary = extract_with_gemini_multimodal(
                content=content,
                mime_type=mime_type,
                file_name=file_name,
                page_count=page_count,
            )
            return page_count, items, ocr_status, summary
        except Exception as exc:
            logger.warning("gemini_extraction_failed fallback=heuristic error_type=%s", type(exc).__name__)

    if mime_type == "application/pdf":
        full_text = "\n".join(t for _, t in pages_text)
        if not full_text.strip():
            return (
                page_count,
                [],
                "needs_review",
                "PDF escaneado sem texto nativo. Configure AI_PROVIDER=gemini e GEMINI_API_KEY para extração multimodal automática.",
            )

        exam_date = _detect_exam_date(full_text)
        lab_name = _detect_lab_name(full_text)
        found_codes: set[str] = set()
        results: List[ExtractedExamItem] = []

        for page_num, page_text in pages_text:
            for spec in CANONICAL_PATTERNS:
                if spec["code"] in found_codes:
                    continue
                m = re.search(spec["regex"], page_text, re.IGNORECASE)
                if m:
                    raw_val = m.group(1)
                    unit = m.group(2) or spec["default_unit"]
                    num_val = _parse_br_float(raw_val)
                    flag = _compute_flag(num_val, spec["min"], spec["max"])
                    results.append(
                        ExtractedExamItem(
                            exam_date=exam_date,
                            lab_name=lab_name,
                            analyte_raw_name=spec["label"],
                            analyte_canonical_code=spec["code"],
                            value_numeric=num_val,
                            value_text=raw_val.replace(".", ","),
                            unit=unit,
                            ref_raw_text=spec["ref_text"],
                            flag=flag,
                            source_page=page_num,
                            confidence_score=0.96,
                        )
                    )
                    found_codes.add(spec["code"])

            results.extend(_parse_multiline_fallback(page_num, page_text, exam_date, lab_name, found_codes))

        if results:
            altered = [r for r in results if r.flag in ("high", "low")]
            summary = (
                f"[Parser Local PDF] {len(results)} exames extraídos de {file_name} ({lab_name}, {exam_date.strftime('%d/%m/%Y')}). "
                f"{len(altered)} resultado(s) fora da faixa de referência — aguardando conferência médica."
            )
            return page_count, results, "ready", summary

        return (
            page_count,
            [],
            "needs_review",
            f"PDF anexado ({page_count} pág.), mas o layout não correspondeu ao dicionário local. Ative AI_PROVIDER=gemini para leitura universal.",
        )

    return (
        1,
        [],
        "needs_review",
        f"Foto/imagem '{file_name}' recebida e anexada à ficha. Ative AI_PROVIDER=gemini (com GEMINI_API_KEY) para extração automática de fotos de exames.",
    )


def generate_synthetic_lab_pdf(
    *,
    patient_name: str,
    exam_date_str: str,
    lab_name: str,
    page1_rows: List[Tuple[str, str, str, str]],
    page2_rows: List[Tuple[str, str, str, str]],
) -> bytes:
    """Generate a realistic 2-page synthetic Brazilian lab PDF for local testing and demos."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    def draw_header(page_num: int, total_pages: int) -> float:
        c.setFillColor(colors.HexColor("#0F4C5C"))
        c.rect(0, height - 2.6 * cm, width, 2.6 * cm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(1.8 * cm, height - 1.3 * cm, lab_name)
        c.setFont("Helvetica", 9)
        c.drawString(1.8 * cm, height - 1.9 * cm, "LAUDO LABORATORIAL SINTÉTICO (AMBIENTE DE DEMONSTRAÇÃO)")
        c.drawRightString(width - 1.8 * cm, height - 1.9 * cm, f"Página {page_num} de {total_pages}")

        c.setFillColor(colors.HexColor("#1E293B"))
        c.setFont("Helvetica-Bold", 10)
        c.drawString(1.8 * cm, height - 3.6 * cm, f"Paciente: {patient_name}")
        c.setFont("Helvetica", 10)
        c.drawString(1.8 * cm, height - 4.2 * cm, f"Data da Coleta: {exam_date_str}")
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.line(1.8 * cm, height - 4.6 * cm, width - 1.8 * cm, height - 4.6 * cm)
        return height - 5.5 * cm

    def draw_rows(y_start: float, section_title: str, rows: List[Tuple[str, str, str, str]]) -> None:
        y = y_start
        c.setFillColor(colors.HexColor("#0F4C5C"))
        c.setFont("Helvetica-Bold", 12)
        c.drawString(1.8 * cm, y, section_title)
        y -= 1.0 * cm

        for analyte, value, unit, ref in rows:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.roundRect(1.8 * cm, y - 1.2 * cm, width - 3.6 * cm, 1.8 * cm, 6, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont("Helvetica-Bold", 11)
            c.drawString(2.2 * cm, y, f"{analyte}: {value} {unit}")
            c.setFillColor(colors.HexColor("#475569"))
            c.setFont("Helvetica", 9)
            c.drawString(2.2 * cm, y - 0.65 * cm, f"Valor de referência do laboratório: {ref}")
            y -= 2.4 * cm

        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica-Oblique", 8)
        c.drawString(
            1.8 * cm,
            1.6 * cm,
            "Documento fictício gerado exclusivamente para validação técnica do NM Health AI. Não representa paciente real.",
        )

    y1 = draw_header(1, 2)
    draw_rows(y1, "PERFIL METABÓLICO E TIREOIDIANO", page1_rows)
    c.showPage()

    y2 = draw_header(2, 2)
    draw_rows(y2, "PERFIL LIPÍDICO, RENAL E MICRONUTRIENTES", page2_rows)
    c.showPage()
    c.save()
    return buffer.getvalue()

# NM Health AI — MVP WhatsApp-First

Plataforma modular de produtividade médica e continuidade do cuidado centrada no WhatsApp:

- **Agendamento automático via WhatsApp** (máquina de estados + trava anti-conflito + guardrail clínico/emergência com transferência humana)
- **Alertas de consulta e coleta de exames** (48h/24h/2h)
- **Envio de exames pelo WhatsApp direto na ficha do paciente** (suporte a telefone familiar compartilhado, extração estruturada de resultados e vínculo com a página original do PDF)
- **Prescrição médica detalhada** (cronograma claro de horários/refeições, anexo de PDF assinado, encaixe pronto para Memed/Mevo e link seguro temporário com 2º fator leve)
- **Retorno programado automático** (disparo proativo no WhatsApp antes da data prevista)

> **Aviso de conformidade:** Este ambiente de desenvolvimento utiliza exclusivamente **dados sintéticos**. Nunca utilize dados reais de pacientes sem concluir os gates jurídicos/regulatórios (LGPD, CFM, Anvisa) e de segurança.

---

## Como rodar localmente (sem Docker)

### 1. Backend (FastAPI)

```powershell
cd apps\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

API disponível em `http://localhost:8000` (Swagger em `http://localhost:8000/docs`).

### 2. Frontend (Next.js)

```powershell
cd apps\web
npm install
npm run dev
```

Portal Médico + Simulador de WhatsApp disponíveis em `http://localhost:3000`.

---

## Como rodar com Docker (PostgreSQL 16 + RLS + Redis + MinIO)

```powershell
docker compose -f infra/docker-compose.yml up --build
```

Ao utilizar PostgreSQL em staging/produção, aplique também `infra/sql/001_postgres_rls_and_constraints.sql` para ativar **Row-Level Security (RLS)** e a trava **GiST anti-overbooking**.

---

## Integrações prontas para ativar em piloto/produção

- **WhatsApp Business Cloud API (Meta):** configure `WHATSAPP_MODE=meta`, `META_VERIFY_TOKEN`, `META_APP_SECRET`, `META_PHONE_NUMBER_ID` e `META_ACCESS_TOKEN` em `apps/api/.env`.
- **IA/OCR Corporativo (Vertex AI / Gemini):** configure `AI_PROVIDER=vertex` ou `gemini` com credenciais corporativas Zero Data Retention.
- **Prescrição Legal (Memed / Mevo):** o modelo `Prescription` já possui `external_provider` e `external_prescription_id` preparados para plugar o SDK.

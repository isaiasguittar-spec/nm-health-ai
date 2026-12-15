# Deploy em Produção na VPS — `https://health.networkmachine.com.br/`

Guia passo a passo para publicar o **NM Health AI** em uma VPS Linux (Ubuntu 22.04 / 24.04 ou Debian 12) com **HTTPS automático (Caddy + Let's Encrypt)**, **PostgreSQL 16 (RLS)**, **Redis**, **FastAPI** e **Next.js**.

---

## 1. Configurar o DNS (antes de subir o Caddy)

No painel do domínio `networkmachine.com.br` (Registro.br, Cloudflare, Hostinger, etc.), crie o registro:

| Tipo | Nome / Host | Valor / Destino | Proxy (se Cloudflare) |
| :--- | :--- | :--- | :--- |
| **`A`** | `health` | `IP_PUBLICO_DA_SUA_VPS` | **Desligado (DNS only / nuvem cinza)** na 1ª emissão SSL *(depois pode ligar em modo Full Strict)* |

Teste se propagou:
```bash
ping -c 2 health.networkmachine.com.br
```

---

## 2. Preparar a VPS (Ubuntu / Debian)

Acesse a VPS via SSH (`ssh root@IP_DA_VPS`) e instale o Docker + Docker Compose + Firewall UFW:

```bash
apt update && apt upgrade -y
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker

# Firewall: liberar apenas SSH (22), HTTP (80) e HTTPS (443)
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable
```

> **Segurança:** o PostgreSQL (`5432`), Redis (`6379`), FastAPI (`8000`) e Next.js (`3000`) ficam **100% fechados na rede interna Docker** — somente o Caddy expõe as portas `80` e `443`.

---

## 3. Enviar o projeto para a VPS

No seu computador Windows (PowerShell), envie a pasta `nm-health-ai` para `/opt/nm-health-ai` na VPS *(ou clone de um repositório Git privado)*:

```powershell
# Exemplo via SCP (PowerShell no Windows, excluindo node_modules e .venv)
ssh root@IP_DA_VPS "mkdir -p /opt/nm-health-ai"
scp -r C:\Users\GAMER\.gemini\antigravity\scratch\nm-health-ai\infra root@IP_DA_VPS:/opt/nm-health-ai/
scp -r C:\Users\GAMER\.gemini\antigravity\scratch\nm-health-ai\apps\api\app C:\Users\GAMER\.gemini\antigravity\scratch\nm-health-ai\apps\api\requirements.txt C:\Users\GAMER\.gemini\antigravity\scratch\nm-health-ai\apps\api\Dockerfile root@IP_DA_VPS:/opt/nm-health-ai/apps/api/
```

*(Mais prático ainda: suba o projeto em um repositório **privado** no GitHub e na VPS rode `git clone <url> /opt/nm-health-ai` — facilita muito futuras atualizações com `git pull`!)*

---

## 4. Criar o arquivo de segredos `infra/.env.prod`

Na VPS:

```bash
cd /opt/nm-health-ai
cp infra/.env.prod.example infra/.env.prod

# Gerar chaves fortes automaticamente (copie as saídas para o .env.prod)
openssl rand -hex 32   # -> cole em APP_SECRET_KEY
openssl rand -hex 24   # -> cole em POSTGRES_PASSWORD
openssl rand -hex 20   # -> cole em META_VERIFY_TOKEN

nano infra/.env.prod
```

> **Dica de 1º acesso (MFA):**
> - Em `APP_ENV=production` com `SHOW_DEV_MFA_HINT=false`, a tela de login exibe a chave manual para você cadastrar no **Google Authenticator / Authy** no 1º acesso.
> - Se preferir manter o botão auxiliar `"Preencher"` apenas durante sua fase de demonstração fechada, defina `SHOW_DEV_MFA_HINT=true` e volte para `false` antes de liberar para clientes reais.

---

## 5. Subir toda a plataforma com HTTPS automático

```bash
cd /opt/nm-health-ai
docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod up -d --build
```

Acompanhe os logs para confirmar o certificado SSL emitido pelo Caddy e o startup da API:

```bash
docker compose -f infra/docker-compose.prod.yml logs -f caddy api web
```

Verifique o health check:
```bash
curl https://health.networkmachine.com.br/health
# Esperado: {"status":"ok","service":"nm-health-ai-api"}
```

---

## 6. Ativar Row-Level Security (RLS) no PostgreSQL 16

Após o 1º boot (quando a API já tiver criado todas as tabelas no PostgreSQL), aplique a blindagem multi-tenant no banco:

```bash
docker exec -i nm-health-postgres psql -U nmhealth -d nmhealth < /opt/nm-health-ai/infra/sql/001_postgres_rls_and_constraints.sql
```

---

## 7. Acessos no ar

- **Portal das Clínicas (clientes):** `https://health.networkmachine.com.br/`
- **Painel Gestor Network Machine (Super Admin):** `https://health.networkmachine.com.br/admin`
  - **1º acesso (troque a senha imediatamente após entrar!):** `admin@networkmachine.example` / `AdminNM@2026`
- **Webhook Oficial Meta WhatsApp:** `https://health.networkmachine.com.br/api/webhooks/whatsapp`

---

## 8. Backup diário automático do PostgreSQL e PDFs (Cron)

Na VPS, crie um backup diário às 03:00 da manhã:

```bash
mkdir -p /opt/backups/nm-health
crontab -e
```

Adicione esta linha no final:
```cron
0 3 * * * docker exec nm-health-postgres pg_dump -U nmhealth nmhealth | gzip > /opt/backups/nm-health/db_$(date +\%F).sql.gz && find /opt/backups/nm-health -name "*.sql.gz" -mtime +14 -delete
```

---

## 9. Como atualizar o sistema depois (sem perder dados)

Os dados do PostgreSQL (`pg_data`), PDFs/exames (`api_storage`) e certificados SSL (`caddy_data`) ficam em **volumes Docker persistentes**. Para atualizar o código:

```bash
cd /opt/nm-health-ai
git pull
docker compose -f infra/docker-compose.prod.yml --env-file infra/.env.prod up -d --build
```

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine, ensure_schema_columns
from app.routers import admin, auth, clinic, encounters, patients, prescriptions, secure_portal, whatsapp
from app.services.platform_settings import load_platform_settings_into_runtime
from app.services.seed import ensure_seed_data
from app.services.whatsapp_engine import run_automated_scheduler_cycle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("nm_health.scheduler")


async def _reminder_scheduler_loop() -> None:
    """Runs every 60s in background to auto-send due 24h reminders & follow-ups (08h-20h BRT)."""
    while True:
        try:
            await asyncio.sleep(60)
            db = SessionLocal()
            try:
                stats = run_automated_scheduler_cycle(db)
                if stats["reminders_sent"] > 0 or stats["followups_sent"] > 0:
                    logger.info(
                        "auto_scheduler dispatched reminders=%s followups=%s",
                        stats["reminders_sent"],
                        stats["followups_sent"],
                    )
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("auto_scheduler cycle error: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()
    db = SessionLocal()
    try:
        ensure_seed_data(db)
        load_platform_settings_into_runtime(db)
    finally:
        db.close()

    scheduler_task = asyncio.create_task(_reminder_scheduler_loop())
    try:
        yield
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="NM Health AI — API MVP",
    description=(
        "Plataforma WhatsApp-First de produtividade médica: agendamento automático, alertas de consulta, "
        "recebimento de exames via WhatsApp direto na ficha do paciente com extração estruturada, "
        "prescrição médica detalhada com link seguro e retorno programado."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(clinic.router)
app.include_router(encounters.router)
app.include_router(patients.router)
app.include_router(prescriptions.router)
app.include_router(secure_portal.router)
app.include_router(whatsapp.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "nm-health-ai-api"}

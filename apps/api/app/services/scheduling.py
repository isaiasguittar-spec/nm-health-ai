from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.security import record_audit, utc_now
from app.models.domain import (
    Appointment,
    AppointmentReminder,
    DoctorSchedule,
    Patient,
    PatientContact,
)

BRT = timezone(timedelta(hours=-3))

WEEKDAY_NAMES_PT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def list_available_slots(
    db: Session,
    *,
    clinic_id: str,
    doctor_id: str,
    days_ahead: int = 7,
    limit: int = 8,
) -> List[dict]:
    """Compute real free slots from DoctorSchedule minus active Appointments (timezone-safe)."""
    schedules = db.scalars(
        select(DoctorSchedule).where(
            DoctorSchedule.clinic_id == clinic_id,
            DoctorSchedule.doctor_id == doctor_id,
            DoctorSchedule.active.is_(True),
        )
    ).all()
    by_weekday = {s.weekday: s for s in schedules}

    now_brt = datetime.now(BRT)
    start_day = now_brt.date()
    end_day = start_day + timedelta(days=days_ahead)

    existing = db.scalars(
        select(Appointment).where(
            Appointment.clinic_id == clinic_id,
            Appointment.doctor_id == doctor_id,
            Appointment.status.in_(["scheduled", "confirmed", "checked_in"]),
            Appointment.starts_at >= _as_utc(datetime.combine(start_day, time.min, tzinfo=BRT)),
            Appointment.starts_at <= _as_utc(datetime.combine(end_day, time.max, tzinfo=BRT)),
        )
    ).all()

    busy_ranges = [(_as_utc(a.starts_at), _as_utc(a.ends_at)) for a in existing]

    slots: List[dict] = []
    for offset in range(0, days_ahead + 1):
        current_date = start_day + timedelta(days=offset)
        sched = by_weekday.get(current_date.weekday())
        if not sched:
            continue

        cursor = datetime.combine(current_date, sched.start_time, tzinfo=BRT)
        day_end = datetime.combine(current_date, sched.end_time, tzinfo=BRT)
        delta = timedelta(minutes=sched.slot_duration_min)

        while cursor + delta <= day_end:
            slot_end = cursor + delta
            if cursor > now_brt + timedelta(minutes=30):
                c_utc = _as_utc(cursor)
                e_utc = _as_utc(slot_end)
                overlaps = any(c_utc < b_end and e_utc > b_start for b_start, b_end in busy_ranges)
                if not overlaps:
                    day_label = f"{WEEKDAY_NAMES_PT[current_date.weekday()]} {current_date.strftime('%d/%m')} às {cursor.strftime('%H:%M')}"
                    slots.append(
                        {
                            "starts_at": cursor,
                            "ends_at": slot_end,
                            "label": day_label,
                        }
                    )
                    if len(slots) >= limit:
                        return slots
            cursor = slot_end

    return slots


def book_appointment(
    db: Session,
    *,
    clinic_id: str,
    doctor_id: str,
    patient_id: str,
    starts_at: datetime,
    duration_min: int = 30,
    appointment_type: str = "consulta",
    source: str = "whatsapp_ai",
    notes: Optional[str] = None,
    actor_type: str = "system",
    actor_id: str = "whatsapp_bot",
) -> Appointment:
    """Book an appointment safely in normalized UTC, rejecting any overlapping active slot."""
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=BRT)
    starts_utc = _as_utc(starts_at)
    ends_utc = starts_utc + timedelta(minutes=duration_min)

    conflict = db.scalar(
        select(Appointment).where(
            and_(
                Appointment.clinic_id == clinic_id,
                Appointment.doctor_id == doctor_id,
                Appointment.status.in_(["scheduled", "confirmed", "checked_in"]),
                Appointment.starts_at < ends_utc,
                Appointment.ends_at > starts_utc,
            )
        )
    )
    if conflict:
        raise ValueError("Este horário acabou de ser ocupado. Por favor, escolha outro horário disponível.")

    appt = Appointment(
        clinic_id=clinic_id,
        doctor_id=doctor_id,
        patient_id=patient_id,
        starts_at=starts_utc,
        ends_at=ends_utc,
        status="scheduled",
        appointment_type=appointment_type,
        source=source,
        notes=notes,
    )
    db.add(appt)
    db.flush()

    # Schedule 1 clean automatic confirmation reminder (24h before appointment, Option 3)
    db.add(
        AppointmentReminder(
            clinic_id=clinic_id,
            appointment_id=appt.id,
            reminder_type="confirm_24h",
            scheduled_for=starts_utc - timedelta(hours=24),
            status="pending",
        )
    )

    record_audit(
        db,
        clinic_id=clinic_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action="book_appointment",
        resource_type="appointment",
        resource_id=appt.id,
    )
    return appt


def get_primary_phone(db: Session, patient_id: str) -> Optional[str]:
    contact = db.scalar(
        select(PatientContact)
        .where(PatientContact.patient_id == patient_id)
        .order_by(PatientContact.relationship_type.asc())
    )
    return contact.phone_e164 if contact else None


def find_next_active_appointment(db: Session, clinic_id: str, patient_id: str) -> Optional[Appointment]:
    now = utc_now()
    return db.scalar(
        select(Appointment)
        .where(
            Appointment.clinic_id == clinic_id,
            Appointment.patient_id == patient_id,
            Appointment.status.in_(["scheduled", "confirmed"]),
            Appointment.starts_at >= now - timedelta(hours=2),
        )
        .order_by(Appointment.starts_at.asc())
    )

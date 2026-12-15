"""SaaS subscription plan catalog and per-doctor seat billing calculator.

Reference pricing aligned with NM Health AI Projeto Executivo (p. 12):
- Essential: R$ 99/mês (1º médico) + R$ 99/mês por médico adicional
- Professional: R$ 199/mês (1º médico) + R$ 199/mês por médico adicional
- Premium: R$ 399/mês (1º médico) + R$ 399/mês por médico adicional
- Clínica: R$ 699/mês (até 4 médicos inclusos) + R$ 149/mês por médico adicional (5º em diante)
Secretaries/receptionists are included at no extra per-seat charge.
"""

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class PlanDefinition:
    tier: str
    label: str
    description: str
    base_price_brl: float
    included_doctors: int
    extra_doctor_price_brl: float


PLAN_CATALOG: Dict[str, PlanDefinition] = {
    "essential": PlanDefinition(
        tier="essential",
        label="Essential",
        description="Consultório essencial (1.000 min IA) • R$ 99/médico",
        base_price_brl=99.0,
        included_doctors=1,
        extra_doctor_price_brl=99.0,
    ),
    "professional": PlanDefinition(
        tier="professional",
        label="Professional",
        description="Consultório completo (3.000 min IA) • R$ 199/médico",
        base_price_brl=199.0,
        included_doctors=1,
        extra_doctor_price_brl=199.0,
    ),
    "premium": PlanDefinition(
        tier="premium",
        label="Premium",
        description="Alto volume + áudios e diário (5.000 min IA) • R$ 399/médico",
        base_price_brl=399.0,
        included_doctors=1,
        extra_doctor_price_brl=399.0,
    ),
    "clinica": PlanDefinition(
        tier="clinica",
        label="Clínica",
        description="Pacote multi-médicos (até 4 inclusos) • +R$ 149/médico extra",
        base_price_brl=699.0,
        included_doctors=4,
        extra_doctor_price_brl=149.0,
    ),
}


def get_plan_definition(plan_tier: str | None) -> PlanDefinition:
    key = (plan_tier or "professional").strip().lower()
    return PLAN_CATALOG.get(key, PLAN_CATALOG["professional"])


def calculate_clinic_billing(plan_tier: str | None, active_doctors_count: int) -> dict:
    """Compute current monthly price and exact increment for adding 1 more doctor."""
    plan = get_plan_definition(plan_tier)
    docs = max(1, int(active_doctors_count))

    extra_doctors = max(0, docs - plan.included_doctors)
    monthly_total = round(plan.base_price_brl + extra_doctors * plan.extra_doctor_price_brl, 2)

    next_docs = docs + 1
    next_extra = max(0, next_docs - plan.included_doctors)
    next_monthly_total = round(plan.base_price_brl + next_extra * plan.extra_doctor_price_brl, 2)
    next_increment = round(next_monthly_total - monthly_total, 2)

    return {
        "plan_tier": plan.tier,
        "plan_label": plan.label,
        "plan_description": plan.description,
        "base_price_brl": plan.base_price_brl,
        "included_doctors": plan.included_doctors,
        "extra_doctor_price_brl": plan.extra_doctor_price_brl,
        "active_doctors_count": docs,
        "extra_doctors_count": extra_doctors,
        "monthly_total_brl": monthly_total,
        "next_doctor_increment_brl": next_increment,
        "next_monthly_total_brl": next_monthly_total,
    }

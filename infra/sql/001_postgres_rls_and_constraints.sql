-- ============================================================================
-- NM Health AI — PostgreSQL 16 Production Hardening
-- 1) Extensões para busca vetorial e trava anti-conflito de agenda
-- 2) Row-Level Security (RLS) multi-tenant por clinic_id
-- 3) Proteção contra double-booking em consultas ativas
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE EXTENSION IF NOT EXISTS vector;

-- Execute este bloco após a criação das tabelas pelo SQLAlchemy/Alembic.
-- Em produção, a API executa `SET LOCAL app.current_clinic_id = '<uuid>';`
-- no início de cada transação autenticada.

DO $$
DECLARE
    tbl TEXT;
    tenant_tables TEXT[] := ARRAY[
        'patients',
        'patient_contacts',
        'patient_consents',
        'appointments',
        'appointment_reminders',
        'patient_documents',
        'exam_results',
        'encounters',
        'prescriptions',
        'prescription_items',
        'follow_up_plans',
        'waitlist_entries',
        'patient_vital_logs',
        'secure_links',
        'whatsapp_channels',
        'whatsapp_messages',
        'conversation_sessions',
        'audit_logs'
    ];
BEGIN
    FOREACH tbl IN ARRAY tenant_tables LOOP
        IF EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = tbl
        ) THEN
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('DROP POLICY IF EXISTS tenant_isolation_%I ON %I;', tbl, tbl);
            EXECUTE format(
                'CREATE POLICY tenant_isolation_%I ON %I
                 USING (clinic_id = current_setting(''app.current_clinic_id'', true))
                 WITH CHECK (clinic_id = current_setting(''app.current_clinic_id'', true));',
                tbl, tbl
            );
        END IF;
    END LOOP;
END $$;

-- Trava de concorrência no banco contra double-booking para o mesmo médico
-- (aplicar após criação da tabela appointments)
-- ALTER TABLE appointments
-- ADD CONSTRAINT no_overlapping_active_appointments
-- EXCLUDE USING gist (
--     clinic_id WITH =,
--     doctor_id WITH =,
--     tstzrange(starts_at, ends_at, '[)') WITH &&
-- )
-- WHERE (status IN ('scheduled', 'confirmed', 'checked_in'));

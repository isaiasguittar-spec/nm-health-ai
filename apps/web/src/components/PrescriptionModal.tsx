"use client";

import React, { useState } from "react";
import { CalendarClock, Plus, ShieldCheck, Trash2, X } from "lucide-react";
import { api, PatientSummary, PrescriptionOut } from "@/lib/api";

interface Props {
  patient: PatientSummary;
  appointmentId?: string;
  onClose: () => void;
  onCreated: (rx: PrescriptionOut) => void;
}

interface DraftItem {
  medication_name: string;
  dosage: string;
  route: string;
  frequency_text: string;
  schedule_times_raw: string;
  meal_relation: string;
  duration_days: number;
  friendly_instructions: string;
}

export default function PrescriptionModal({ patient, appointmentId, onClose, onCreated }: Props) {
  const [title, setTitle] = useState("Prescrição Detalhada e Plano Terapêutico");
  const [chiefComplaint, setChiefComplaint] = useState("Acompanhamento metabólico e revisão de exames");
  const [generalInstructions, setGeneralInstructions] = useState(
    "Manter hidratação adequada, atividade física regular (150 min/semana) e anotar aferições de glicemia capilar quando solicitado."
  );
  const [followUpDays, setFollowUpDays] = useState(60);
  const [followUpExams, setFollowUpExams] = useState(
    "Hemoglobina Glicada (HbA1c), Glicemia de Jejum, Perfil Lipídico, TSH e Creatinina"
  );
  const [sendWhatsApp, setSendWhatsApp] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [items, setItems] = useState<DraftItem[]>([
    {
      medication_name: "Metformina XR",
      dosage: "500 mg",
      route: "Via oral",
      frequency_text: "1 comprimido 2x ao dia",
      schedule_times_raw: "08:00, 20:00",
      meal_relation: "Junto às refeições",
      duration_days: 60,
      friendly_instructions: "Tomar logo após o café da manhã e o jantar para evitar desconforto gástrico.",
    },
    {
      medication_name: "Levotiroxina Sódica",
      dosage: "50 mcg",
      route: "Via oral",
      frequency_text: "1 comprimido 1x ao dia",
      schedule_times_raw: "06:30",
      meal_relation: "Em jejum",
      duration_days: 60,
      friendly_instructions: "Tomar com água pura e aguardar 30 a 45 minutos antes do café da manhã.",
    },
  ]);

  const updateItem = (idx: number, field: keyof DraftItem, value: string | number) => {
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, [field]: value } : it)));
  };

  const addItem = () => {
    setItems((prev) => [
      ...prev,
      {
        medication_name: "",
        dosage: "",
        route: "Via oral",
        frequency_text: "1 comprimido 1x ao dia",
        schedule_times_raw: "21:00",
        meal_relation: "Após jantar",
        duration_days: 30,
        friendly_instructions: "",
      },
    ]);
  };

  const removeItem = (idx: number) => {
    setItems((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const validItems = items.filter((it) => it.medication_name.trim() && it.dosage.trim());
    if (validItems.length === 0) {
      alert("Adicione ao menos um medicamento válido.");
      return;
    }
    setSubmitting(true);
    try {
      const rx = await api.createPrescription({
        patient_id: patient.id,
        appointment_id: appointmentId || null,
        title,
        chief_complaint: chiefComplaint,
        general_instructions: generalInstructions,
        external_provider: "internal_pdf",
        items: validItems.map((it) => ({
          medication_name: it.medication_name,
          dosage: it.dosage,
          route: it.route,
          frequency_text: it.frequency_text,
          schedule_times: it.schedule_times_raw
            .split(",")
            .map((t) => t.trim())
            .filter(Boolean),
          meal_relation: it.meal_relation,
          duration_days: Number(it.duration_days) || null,
          friendly_instructions: it.friendly_instructions || null,
        })),
        follow_up_days: followUpDays,
        follow_up_exams_text: followUpExams,
        send_whatsapp_link: sendWhatsApp,
      });
      onCreated(rx);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao emitir prescrição");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-3xl max-h-[92vh] flex flex-col overflow-hidden">
        <div className="px-6 py-4 bg-brand-700 text-white flex items-center justify-between">
          <div>
            <h3 className="text-base font-semibold">Emitir Prescrição Detalhada + Retorno</h3>
            <p className="text-xs text-cyan-100">
              Paciente: {patient.full_name} • Data nasc.:{" "}
              {new Date(patient.birth_date + "T12:00:00").toLocaleDateString("pt-BR")}
            </p>
          </div>
          <button onClick={onClose} className="p-1.5 hover:bg-white/10 rounded-lg">
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-6 space-y-5">
          {patient.allergies_text && (
            <div className="bg-rose-50 border border-rose-200 text-rose-900 rounded-xl px-4 py-2.5 text-xs">
              <span className="font-semibold">Alerta de Alergias:</span> {patient.allergies_text}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Título do Documento</label>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Motivo / Queixa</label>
              <input
                value={chiefComplaint}
                onChange={(e) => setChiefComplaint(e.target.value)}
                className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
              />
            </div>
          </div>

          {/* Medications */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-semibold text-slate-800">Medicamentos e Cronograma de Horários</h4>
              <button
                type="button"
                onClick={addItem}
                className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:text-brand-900 bg-brand-50 px-2.5 py-1.5 rounded-lg"
              >
                <Plus className="w-3.5 h-3.5" />
                Adicionar item
              </button>
            </div>

            {items.map((it, idx) => (
              <div key={idx} className="p-4 rounded-xl border border-slate-200 bg-slate-50 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-brand-700">Medicamento #{idx + 1}</span>
                  {items.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removeItem(idx)}
                      className="text-slate-400 hover:text-rose-600"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                  <input
                    placeholder="Nome do medicamento"
                    value={it.medication_name}
                    onChange={(e) => updateItem(idx, "medication_name", e.target.value)}
                    className="text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                    required
                  />
                  <input
                    placeholder="Dose (ex: 500 mg)"
                    value={it.dosage}
                    onChange={(e) => updateItem(idx, "dosage", e.target.value)}
                    className="text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                    required
                  />
                  <input
                    placeholder="Posologia (ex: 1 cp 2x/dia)"
                    value={it.frequency_text}
                    onChange={(e) => updateItem(idx, "frequency_text", e.target.value)}
                    className="text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                    required
                  />
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                  <input
                    placeholder="Horários (ex: 08:00, 20:00)"
                    value={it.schedule_times_raw}
                    onChange={(e) => updateItem(idx, "schedule_times_raw", e.target.value)}
                    className="text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                  />
                  <select
                    value={it.meal_relation}
                    onChange={(e) => updateItem(idx, "meal_relation", e.target.value)}
                    className="text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                  >
                    <option value="Em jejum">Em jejum</option>
                    <option value="Junto às refeições">Junto às refeições</option>
                    <option value="Após refeições">Após refeições</option>
                    <option value="Antes de dormir">Antes de dormir</option>
                    <option value="Qualquer horário">Qualquer horário</option>
                  </select>
                  <input
                    type="number"
                    min={1}
                    placeholder="Duração (dias)"
                    value={it.duration_days}
                    onChange={(e) => updateItem(idx, "duration_days", Number(e.target.value))}
                    className="text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                  />
                </div>
                <input
                  placeholder="Orientação amigável para o paciente..."
                  value={it.friendly_instructions}
                  onChange={(e) => updateItem(idx, "friendly_instructions", e.target.value)}
                  className="w-full text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                />
              </div>
            ))}
          </div>

          {/* General Instructions */}
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Orientações Gerais Aprovadas pelo Médico
            </label>
            <textarea
              rows={2}
              value={generalInstructions}
              onChange={(e) => setGeneralInstructions(e.target.value)}
              className="w-full text-xs border border-slate-300 rounded-lg px-3 py-2"
            />
          </div>

          {/* Follow-up Plan */}
          <div className="p-4 rounded-xl bg-cyan-50/70 border border-cyan-200 space-y-3">
            <div className="flex items-center gap-2 text-brand-800">
              <CalendarClock className="w-4 h-4" />
              <h4 className="text-xs font-bold">Retorno Programado Automático</h4>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-[11px] font-medium text-slate-700 mb-1">Retornar em (dias)</label>
                <select
                  value={followUpDays}
                  onChange={(e) => setFollowUpDays(Number(e.target.value))}
                  className="w-full text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                >
                  <option value={30}>30 dias</option>
                  <option value={60}>60 dias</option>
                  <option value={90}>90 dias</option>
                  <option value={180}>180 dias</option>
                  <option value={0}>Sem retorno programado</option>
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="block text-[11px] font-medium text-slate-700 mb-1">
                  Exames de controle solicitados para o retorno
                </label>
                <input
                  value={followUpExams}
                  onChange={(e) => setFollowUpExams(e.target.value)}
                  className="w-full text-xs bg-white border border-slate-300 rounded-lg px-2.5 py-2"
                />
              </div>
            </div>
          </div>

          {/* Compliance / WhatsApp dispatch */}
          <label className="flex items-start gap-2.5 p-3 rounded-xl border border-slate-200 bg-slate-50 cursor-pointer">
            <input
              type="checkbox"
              checked={sendWhatsApp}
              onChange={(e) => setSendWhatsApp(e.target.checked)}
              className="mt-0.5 rounded border-slate-300 text-brand-700"
            />
            <div className="text-xs">
              <span className="font-semibold text-slate-800 flex items-center gap-1">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                Enviar link seguro protegido (LGPD) no WhatsApp do paciente
              </span>
              <p className="text-[11px] text-slate-500 mt-0.5">
                Nenhum dado clínico vai em texto aberto no chat. O paciente desbloqueia com a data de nascimento (
                {new Date(patient.birth_date + "T12:00:00").toLocaleDateString("pt-BR")}). Integração Memed/Mevo
                pronta via adapter.
              </p>
            </div>
          </label>
        </form>

        <div className="px-6 py-3.5 bg-slate-50 border-t border-slate-200 flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            className="text-xs font-medium text-slate-600 hover:text-slate-900 px-4 py-2 rounded-lg"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={handleSubmit}
            disabled={submitting}
            className="text-xs font-semibold bg-brand-700 hover:bg-brand-800 text-white px-5 py-2 rounded-lg shadow-sm transition disabled:opacity-50"
          >
            {submitting ? "Emitindo e gerando link..." : "Aprovar e Enviar ao Paciente"}
          </button>
        </div>
      </div>
    </div>
  );
}

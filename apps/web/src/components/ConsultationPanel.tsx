"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  CalendarClock,
  CheckCircle2,
  ClipboardList,
  Clock,
  FlaskConical,
  Mic,
  MicOff,
  Pill,
  Plus,
  Send,
  Stethoscope,
  Trash2,
  X,
} from "lucide-react";
import { api, EncounterItem, PatientSummary } from "@/lib/api";

interface Props {
  patient: PatientSummary;
  encounter: EncounterItem;
  appointmentId?: string;
  onFinalized: (enc: EncounterItem) => void;
  onCancelled: () => void;
}

interface DraftMed {
  medication_name: string;
  dosage: string;
  route: string;
  frequency_text: string;
  schedule_times: string;
  meal_relation: string;
  duration_days: string;
  friendly_instructions: string;
}

const COMMON_EXAMS = [
  "Hemograma completo",
  "Glicemia de Jejum",
  "Hemoglobina Glicada (HbA1c)",
  "Perfil Lipídico Completo",
  "TSH e T4 Livre",
  "Creatinina e Ureia",
  "TGO / TGP",
  "Vitamina D (25-OH)",
  "Eletrocardiograma (ECG)",
  "Ecocardiograma Transtorácico",
  "MAPA 24h",
  "Urina Tipo I",
];

const QUICK_MED_PRESETS: DraftMed[] = [
  {
    medication_name: "Metformina XR",
    dosage: "500 mg",
    route: "Via oral",
    frequency_text: "2 comprimidos ao jantar",
    schedule_times: "20:00",
    meal_relation: "Durante ou após o jantar",
    duration_days: "60",
    friendly_instructions: "Engolir inteiro sem partir ou mastigar.",
  },
  {
    medication_name: "Losartana Potássica",
    dosage: "50 mg",
    route: "Via oral",
    frequency_text: "1 comprimido pela manhã",
    schedule_times: "08:00",
    meal_relation: "Qualquer horário",
    duration_days: "60",
    friendly_instructions: "Manter uso diário mesmo com pressão controlada.",
  },
  {
    medication_name: "Rosuvastatina",
    dosage: "10 mg",
    route: "Via oral",
    frequency_text: "1 comprimido à noite",
    schedule_times: "21:00",
    meal_relation: "Após o jantar",
    duration_days: "60",
    friendly_instructions: "Tomar preferencialmente no mesmo horário.",
  },
];

export default function ConsultationPanel({
  patient,
  encounter,
  appointmentId,
  onFinalized,
  onCancelled,
}: Props) {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [chiefComplaint, setChiefComplaint] = useState(encounter.chief_complaint || "");
  const [clinicalNotes, setClinicalNotes] = useState(encounter.clinical_notes || "");
  const [assessmentPlan, setAssessmentPlan] = useState(encounter.assessment_plan || "");
  const [patientOrientations, setPatientOrientations] = useState(encounter.patient_orientations || "");

  // Exam request state
  const [selectedExams, setSelectedExams] = useState<string[]>(encounter.requested_exams || []);
  const [customExamInput, setCustomExamInput] = useState("");
  const [examIndication, setExamIndication] = useState(encounter.exam_request_indication || "");

  // Medications state (optional)
  const [meds, setMeds] = useState<DraftMed[]>([]);
  const [externalProvider, setExternalProvider] = useState("internal_pdf");
  const [externalRxId, setExternalRxId] = useState("");

  // Follow-up & WhatsApp delivery
  const [followUpDays, setFollowUpDays] = useState<string>("60");
  const [sendWhatsapp, setSendWhatsapp] = useState(true);

  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [dictating, setDictating] = useState(false);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);
  const panelTopRef = useRef<HTMLFormElement | null>(null);
  const chiefComplaintRef = useRef<HTMLInputElement | null>(null);

  // Pin viewport to the very top so Navbar + Patient Banner + Section 1 (Anamnese) are always framed cleanly
  useEffect(() => {
    const scrollToTop = () => {
      window.scrollTo({ top: 0, behavior: "auto" });
      document.documentElement.scrollTop = 0;
      document.body.scrollTop = 0;
      const mainEl = panelTopRef.current?.closest("main");
      if (mainEl) mainEl.scrollTop = 0;
      chiefComplaintRef.current?.focus({ preventScroll: true });
    };
    const raf = requestAnimationFrame(scrollToTop);
    const t1 = window.setTimeout(scrollToTop, 120);
    const t2 = window.setTimeout(scrollToTop, 320);
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [encounter.id]);

  // Live consultation timer
  useEffect(() => {
    const startMs = new Date(encounter.started_at).getTime();
    const tick = () => {
      const diff = Math.max(0, Math.floor((Date.now() - startMs) / 1000));
      setElapsedSeconds(diff);
    };
    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, [encounter.started_at]);

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
    };
  }, []);

  const formatTimer = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };

  const toggleDictation = () => {
    if (dictating) {
      recognitionRef.current?.stop();
      setDictating(false);
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        continuous: boolean;
        interimResults: boolean;
        onresult: (ev: { results: ArrayLike<{ 0: { transcript: string }; isFinal: boolean }> }) => void;
        onend: () => void;
        onerror: () => void;
        start: () => void;
        stop: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        continuous: boolean;
        interimResults: boolean;
        onresult: (ev: { results: ArrayLike<{ 0: { transcript: string }; isFinal: boolean }> }) => void;
        onend: () => void;
        onerror: () => void;
        start: () => void;
        stop: () => void;
      };
    };
    const SR = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SR) {
      alert("Ditado por voz não suportado neste navegador (disponível no Chrome/Edge).");
      return;
    }
    const rec = new SR();
    rec.lang = "pt-BR";
    rec.continuous = true;
    rec.interimResults = false;
    rec.onresult = (ev) => {
      let appended = "";
      for (let i = 0; i < ev.results.length; i++) {
        if (ev.results[i].isFinal) {
          appended += ev.results[i][0].transcript + " ";
        }
      }
      if (appended.trim()) {
        setClinicalNotes((prev) => (prev ? `${prev.trim()} ${appended.trim()}` : appended.trim()));
      }
    };
    rec.onend = () => setDictating(false);
    rec.onerror = () => setDictating(false);
    recognitionRef.current = rec;
    setDictating(true);
    rec.start();
  };

  const toggleExam = (exam: string) => {
    setSelectedExams((prev) => (prev.includes(exam) ? prev.filter((x) => x !== exam) : [...prev, exam]));
  };

  const handleAddCustomExam = () => {
    const clean = customExamInput.trim();
    if (!clean) return;
    if (!selectedExams.includes(clean)) {
      setSelectedExams((prev) => [...prev, clean]);
    }
    setCustomExamInput("");
  };

  const addEmptyMed = () => {
    setMeds((prev) => [
      ...prev,
      {
        medication_name: "",
        dosage: "",
        route: "Via oral",
        frequency_text: "1 comprimido ao dia",
        schedule_times: "08:00",
        meal_relation: "Após o café da manhã",
        duration_days: "30",
        friendly_instructions: "",
      },
    ]);
  };

  const addPresetMed = (preset: DraftMed) => {
    setMeds((prev) => [...prev, { ...preset }]);
  };

  const updateMed = (index: number, field: keyof DraftMed, value: string) => {
    setMeds((prev) => prev.map((m, i) => (i === index ? { ...m, [field]: value } : m)));
  };

  const removeMed = (index: number) => {
    setMeds((prev) => prev.filter((_, i) => i !== index));
  };

  const handleDiscard = async () => {
    if (!confirm("Descartar este atendimento em andamento?")) return;
    setCancelling(true);
    try {
      await api.cancelEncounter(encounter.id);
      onCancelled();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao descartar atendimento");
    } finally {
      setCancelling(false);
    }
  };

  const handleFinalize = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const validMeds = meds
        .filter((m) => m.medication_name.trim().length >= 2)
        .map((m) => ({
          medication_name: m.medication_name.trim(),
          dosage: m.dosage.trim() || "Conforme posologia",
          route: m.route.trim() || "Via oral",
          frequency_text: m.frequency_text.trim() || "Conforme orientação médica",
          schedule_times: m.schedule_times
            .split(",")
            .map((t) => t.trim())
            .filter(Boolean),
          meal_relation: m.meal_relation.trim() || "Qualquer horário",
          duration_days: m.duration_days ? Number(m.duration_days) : null,
          friendly_instructions: m.friendly_instructions.trim() || undefined,
        }));

      const finalized = await api.finalizeEncounter(encounter.id, {
        appointment_id: appointmentId || encounter.appointment_id || undefined,
        chief_complaint: chiefComplaint.trim() || undefined,
        clinical_notes: clinicalNotes.trim() || undefined,
        assessment_plan: assessmentPlan.trim() || undefined,
        patient_orientations: patientOrientations.trim() || undefined,
        requested_exams: selectedExams,
        exam_request_indication: examIndication.trim() || undefined,
        external_provider: externalProvider,
        external_prescription_id: externalRxId.trim() || undefined,
        prescription_items: validMeds,
        follow_up_days: followUpDays ? Number(followUpDays) : null,
        send_whatsapp_link: sendWhatsapp,
      });
      onFinalized(finalized);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao finalizar atendimento");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form
      ref={panelTopRef}
      onSubmit={handleFinalize}
      className="bg-white rounded-2xl border-2 border-emerald-500 shadow-lg overflow-hidden scroll-mt-4"
    >
      {/* Live Consultation Header */}
      <div className="bg-gradient-to-r from-emerald-900 via-brand-900 to-brand-800 text-white px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-emerald-400/20 border border-emerald-300/40 flex items-center justify-center">
            <Stethoscope className="w-5 h-5 text-emerald-200" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider bg-emerald-500/30 text-emerald-100 border border-emerald-300/40 px-2 py-0.5 rounded-full">
                <span className="w-2 h-2 rounded-full bg-emerald-300 animate-pulse" />
                Atendimento em Andamento
              </span>
              <span className="inline-flex items-center gap-1 text-xs font-mono bg-white/10 px-2 py-0.5 rounded-md text-cyan-100">
                <Clock className="w-3.5 h-3.5" />
                {formatTimer(elapsedSeconds)}
              </span>
            </div>
            <p className="text-xs text-cyan-100/90 mt-0.5">
              Paciente: <strong>{patient.full_name}</strong> — preencha evolução, receitas, pedido de exames e finalize
              em 1 clique.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleDiscard}
            disabled={cancelling || submitting}
            className="text-xs font-medium text-cyan-100 hover:bg-white/10 px-3 py-2 rounded-xl transition"
          >
            Descartar
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold px-4 py-2 rounded-xl shadow transition disabled:opacity-50"
          >
            <CheckCircle2 className="w-4 h-4" />
            {submitting ? "Finalizando..." : "Finalizar Atendimento"}
          </button>
        </div>
      </div>

      <div className="p-5 space-y-5">
        {/* 1. Anamnese, Evolução & Orientações */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold text-slate-800 uppercase tracking-wider flex items-center gap-1.5">
              <ClipboardList className="w-4 h-4 text-brand-700" />
              1. Anamnese, Evolução Clínica & Orientações
            </h4>
            <button
              type="button"
              onClick={toggleDictation}
              className={`inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-lg border transition ${
                dictating
                  ? "bg-rose-600 text-white border-rose-600 animate-pulse"
                  : "bg-slate-50 text-slate-700 border-slate-300 hover:bg-slate-100"
              }`}
            >
              {dictating ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5 text-brand-700" />}
              {dictating ? "Parar ditado" : "Ditar evolução (Voz)"}
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Queixa Principal / Motivo</label>
              <input
                ref={chiefComplaintRef}
                value={chiefComplaint}
                onChange={(e) => setChiefComplaint(e.target.value)}
                placeholder="Ex: Retorno para avaliação de controle glicêmico e PA"
                className="w-full border border-slate-300 rounded-xl px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Hipótese Diagnóstica / Conduta</label>
              <input
                value={assessmentPlan}
                onChange={(e) => setAssessmentPlan(e.target.value)}
                placeholder="Ex: DM2 em melhora; ajustar dose e solicitar exames de controle"
                className="w-full border border-slate-300 rounded-xl px-3 py-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">
                Evolução Clínica / Exame Físico (Restrito ao Prontuário)
              </label>
              <textarea
                rows={3}
                value={clinicalNotes}
                onChange={(e) => setClinicalNotes(e.target.value)}
                placeholder="Anote história clínica, exame físico, sinais vitais e avaliação..."
                className="w-full border border-slate-300 rounded-xl px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">
                Orientações Gerais ao Paciente (Vai para o WhatsApp / PDF)
              </label>
              <textarea
                rows={3}
                value={patientOrientations}
                onChange={(e) => setPatientOrientations(e.target.value)}
                placeholder="Ex: Manter caminhada 30 min/dia, dieta pobre em sódio e enviar exames no WhatsApp assim que prontos."
                className="w-full border border-emerald-300 bg-emerald-50/30 rounded-xl px-3 py-2"
              />
            </div>
          </div>
        </div>

        {/* 2. Pedido de Exames (SADT PDF) */}
        <div className="pt-4 border-t border-slate-200 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-xs font-bold text-slate-800 uppercase tracking-wider flex items-center gap-1.5">
              <FlaskConical className="w-4 h-4 text-brand-700" />
              2. Pedido de Exames (Gera PDF + Link Seguro) — {selectedExams.length} selecionado(s)
            </h4>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {COMMON_EXAMS.map((exam) => {
              const active = selectedExams.includes(exam);
              return (
                <button
                  key={exam}
                  type="button"
                  onClick={() => toggleExam(exam)}
                  className={`text-[11px] font-medium px-2.5 py-1 rounded-full border transition ${
                    active
                      ? "bg-brand-700 text-white border-brand-700 shadow-xs"
                      : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                  }`}
                >
                  {active ? "✓ " : "+ "}
                  {exam}
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
            <div className="flex gap-1.5">
              <input
                value={customExamInput}
                onChange={(e) => setCustomExamInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleAddCustomExam();
                  }
                }}
                placeholder="Outro exame (ex: Ultrassom de Tireoide)..."
                className="flex-1 border border-slate-300 rounded-lg px-3 py-1.5"
              />
              <button
                type="button"
                onClick={handleAddCustomExam}
                className="bg-slate-800 hover:bg-slate-900 text-white font-semibold px-3 py-1.5 rounded-lg"
              >
                Incluir
              </button>
            </div>
            <input
              value={examIndication}
              onChange={(e) => setExamIndication(e.target.value)}
              placeholder="Indicação clínica para o laboratório / convênio (opcional)"
              className="border border-slate-300 rounded-lg px-3 py-1.5"
            />
          </div>

          {selectedExams.length > 0 && (
            <div className="flex flex-wrap gap-1.5 bg-cyan-50/70 border border-cyan-200 rounded-xl p-2.5">
              {selectedExams.map((ex) => (
                <span
                  key={ex}
                  className="inline-flex items-center gap-1 bg-white border border-cyan-300 text-brand-900 text-[11px] font-semibold px-2.5 py-0.5 rounded-full"
                >
                  {ex}
                  <button type="button" onClick={() => toggleExam(ex)} className="text-slate-400 hover:text-rose-600">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>

        {/* 3. Medicações / Prescrição Detalhada (Opcional) */}
        <div className="pt-4 border-t border-slate-200 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-xs font-bold text-slate-800 uppercase tracking-wider flex items-center gap-1.5">
              <Pill className="w-4 h-4 text-brand-700" />
              3. Prescrição / Medicações ({meds.length})
            </h4>
            <div className="flex flex-wrap items-center gap-1.5">
              {QUICK_MED_PRESETS.map((p) => (
                <button
                  key={p.medication_name}
                  type="button"
                  onClick={() => addPresetMed(p)}
                  className="text-[11px] bg-slate-100 hover:bg-slate-200 text-slate-700 px-2 py-1 rounded-lg font-medium"
                >
                  + {p.medication_name}
                </button>
              ))}
              <button
                type="button"
                onClick={addEmptyMed}
                className="inline-flex items-center gap-1 text-[11px] font-semibold bg-brand-50 text-brand-800 border border-brand-200 hover:bg-brand-100 px-2.5 py-1 rounded-lg"
              >
                <Plus className="w-3.5 h-3.5" />
                Medicamento livre
              </button>
            </div>
          </div>

          {meds.length === 0 ? (
            <p className="text-xs text-slate-500 bg-slate-50 border border-dashed border-slate-300 rounded-xl px-3.5 py-3">
              Nenhuma medicação adicionada (opcional). Clique em um modelo rápido acima ou em{" "}
              <strong>+ Medicamento livre</strong> se desejar emitir receita neste atendimento.
            </p>
          ) : (
            <div className="space-y-2.5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs bg-slate-50 border border-slate-200 rounded-xl p-2.5">
                <select
                  value={externalProvider}
                  onChange={(e) => setExternalProvider(e.target.value)}
                  className="border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                >
                  <option value="internal_pdf">PDF Detalhado Interno (MVP)</option>
                  <option value="memed">Memed (Assinatura ICP-Brasil)</option>
                  <option value="mevo">Mevo (Assinatura ICP-Brasil)</option>
                </select>
                {externalProvider !== "internal_pdf" && (
                  <input
                    value={externalRxId}
                    onChange={(e) => setExternalRxId(e.target.value)}
                    placeholder="ID da receita externa (Memed/Mevo)"
                    className="border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white font-mono"
                  />
                )}
              </div>

              {meds.map((m, idx) => (
                <div
                  key={idx}
                  className="border border-slate-200 rounded-xl p-3 bg-slate-50/70 space-y-2 text-xs relative"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-brand-800">Medicamento #{idx + 1}</span>
                    <button
                      type="button"
                      onClick={() => removeMed(idx)}
                      className="text-rose-600 hover:text-rose-800 p-0.5"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <input
                      value={m.medication_name}
                      onChange={(e) => updateMed(idx, "medication_name", e.target.value)}
                      placeholder="Nome do medicamento"
                      className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                      required
                    />
                    <input
                      value={m.dosage}
                      onChange={(e) => updateMed(idx, "dosage", e.target.value)}
                      placeholder="Dose (ex: 500 mg)"
                      className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                      required
                    />
                    <input
                      value={m.frequency_text}
                      onChange={(e) => updateMed(idx, "frequency_text", e.target.value)}
                      placeholder="Posologia (ex: 1 cp 12/12h)"
                      className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                      required
                    />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <input
                      value={m.schedule_times}
                      onChange={(e) => updateMed(idx, "schedule_times", e.target.value)}
                      placeholder="Horários (ex: 08:00, 20:00)"
                      className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                    />
                    <input
                      value={m.meal_relation}
                      onChange={(e) => updateMed(idx, "meal_relation", e.target.value)}
                      placeholder="Refeição (ex: Em jejum)"
                      className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                    />
                    <input
                      type="number"
                      min={1}
                      value={m.duration_days}
                      onChange={(e) => updateMed(idx, "duration_days", e.target.value)}
                      placeholder="Duração em dias (vazio = contínuo)"
                      className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                    />
                  </div>
                  <input
                    value={m.friendly_instructions}
                    onChange={(e) => updateMed(idx, "friendly_instructions", e.target.value)}
                    placeholder="Orientação simples para o paciente (ex: Não partir o comprimido)"
                    className="w-full bg-white border border-slate-300 rounded-lg px-2.5 py-1.5"
                  />
                </div>
              ))}
            </div>
          )}
        </div>

        {/* 4. Retorno Programado & Entrega WhatsApp */}
        <div className="pt-4 border-t border-slate-200 flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-bold text-slate-700 flex items-center gap-1">
              <CalendarClock className="w-4 h-4 text-brand-700" />
              Retorno programado:
            </span>
            {[
              { label: "Sem retorno", val: "" },
              { label: "30 dias", val: "30" },
              { label: "60 dias", val: "60" },
              { label: "90 dias", val: "90" },
              { label: "180 dias", val: "180" },
            ].map((opt) => (
              <button
                key={opt.label}
                type="button"
                onClick={() => setFollowUpDays(opt.val)}
                className={`px-2.5 py-1 rounded-lg border font-semibold transition ${
                  followUpDays === opt.val
                    ? "bg-brand-700 text-white border-brand-700"
                    : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <label className="flex items-center gap-2 text-xs font-semibold text-slate-800 cursor-pointer">
            <input
              type="checkbox"
              checked={sendWhatsapp}
              onChange={(e) => setSendWhatsapp(e.target.checked)}
              className="rounded border-slate-300 text-brand-700 focus:ring-brand-600"
            />
            <Send className="w-3.5 h-3.5 text-emerald-600" />
            Enviar Link Seguro (PDFs + orientações) no WhatsApp
          </label>
        </div>

        <div className="flex justify-end pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold px-6 py-2.5 rounded-xl shadow-md transition disabled:opacity-50"
          >
            <CheckCircle2 className="w-4 h-4" />
            {submitting ? "Finalizando e enviando..." : "Finalizar Atendimento e Salvar no Prontuário"}
          </button>
        </div>
      </div>
    </form>
  );
}

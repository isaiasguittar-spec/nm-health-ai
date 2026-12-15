"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  CalendarClock,
  Check,
  CheckCircle2,
  ClipboardCopy,
  ClipboardList,
  Download,
  ExternalLink,
  FileText,
  FileUp,
  FlaskConical,
  HeartPulse,
  Lock,
  Pencil,
  Pill,
  Play,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import {
  api,
  AuthUser,
  EncounterItem,
  ExamResultItem,
  PatientChart,
  PatientDocumentItem,
  PrescriptionOut,
  withAuthUrl,
} from "@/lib/api";
import ConsultationPanel from "./ConsultationPanel";
import PrescriptionModal from "./PrescriptionModal";

interface Props {
  chart: PatientChart;
  user: AuthUser;
  onRefresh: () => void;
  compactLayout?: boolean;
}

export default function PatientChartView({ chart, user, onRefresh, compactLayout = false }: Props) {
  const [selectedDocId, setSelectedDocId] = useState<string>(chart.documents[0]?.id ?? "");
  const [selectedPage, setSelectedPage] = useState<number>(1);
  const [showRxModal, setShowRxModal] = useState(false);
  const [activeEncounter, setActiveEncounter] = useState<EncounterItem | null>(
    chart.encounters?.find((e) => e.status === "in_progress") || null
  );
  const [startingEncounter, setStartingEncounter] = useState(false);
  const [lastFinalizedEncounter, setLastFinalizedEncounter] = useState<EncounterItem | null>(null);
  const [lastCreatedLink, setLastCreatedLink] = useState<string | null>(null);
  const [reviewingId, setReviewingId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [copiedBriefing, setCopiedBriefing] = useState(false);

  useEffect(() => {
    const ongoing = chart.encounters?.find((e) => e.status === "in_progress") || null;
    setActiveEncounter(ongoing);
    setLastFinalizedEncounter(null);
    setLastCreatedLink(null);
  }, [chart.patient.id]);

  const activeAppointment = chart.appointments.find(
    (a) => a.status === "checked_in" || a.status === "confirmed" || a.status === "scheduled"
  );

  const handleStartConsultation = async () => {
    setStartingEncounter(true);
    setLastFinalizedEncounter(null);
    setLastCreatedLink(null);
    try {
      const enc = await api.startEncounter({
        patient_id: chart.patient.id,
        appointment_id: activeAppointment?.id,
      });
      setActiveEncounter(enc);
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao iniciar atendimento");
    } finally {
      setStartingEncounter(false);
    }
  };

  const handleCopyBriefing = async () => {
    if (!chart.briefing?.clipboard_text) return;
    try {
      await navigator.clipboard.writeText(chart.briefing.clipboard_text);
      setCopiedBriefing(true);
      setTimeout(() => setCopiedBriefing(false), 2500);
    } catch {
      alert("Não foi possível copiar automaticamente. Verifique a permissão da área de transferência.");
    }
  };

  // Inline exam correction state
  const [editingExamId, setEditingExamId] = useState<string | null>(null);
  const [editValueText, setEditValueText] = useState("");
  const [editFlag, setEditFlag] = useState("normal");

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (chart.documents.length > 0) {
      const exists = chart.documents.some((d) => d.id === selectedDocId);
      if (!exists) {
        setSelectedDocId(chart.documents[0].id);
        setSelectedPage(1);
      }
    } else {
      setSelectedDocId("");
    }
  }, [chart.patient.id, chart.documents, selectedDocId]);

  const activeDoc: PatientDocumentItem | undefined =
    chart.documents.find((d) => d.id === selectedDocId) ?? chart.documents[0];

  const handleReviewExam = async (examId: string) => {
    setReviewingId(examId);
    try {
      await api.reviewExam(examId);
      onRefresh();
    } finally {
      setReviewingId(null);
    }
  };

  const startEditExam = (ex: ExamResultItem) => {
    setEditingExamId(ex.id);
    setEditValueText(ex.value_text);
    setEditFlag(ex.flag);
  };

  const handleSaveExamEdit = async (examId: string) => {
    setReviewingId(examId);
    try {
      await api.correctExam(examId, { value_text: editValueText, flag: editFlag });
      setEditingExamId(null);
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao corrigir exame");
    } finally {
      setReviewingId(null);
    }
  };

  const handleDirectUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const doc = await api.uploadPatientDocument(chart.patient.id, file);
      setSelectedDocId(doc.id);
      setSelectedPage(1);
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao enviar exame");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const flagBadge = (flag: string) => {
    if (flag === "high") return "bg-rose-100 text-rose-800 border-rose-200";
    if (flag === "low" || flag === "review") return "bg-amber-100 text-amber-800 border-amber-200";
    return "bg-emerald-50 text-emerald-800 border-emerald-200";
  };

  const flagLabel = (flag: string) => {
    if (flag === "high") return "Acima ref.";
    if (flag === "low") return "Abaixo ref.";
    if (flag === "review") return "Revisar";
    return "Na faixa";
  };

  // Longitudinal comparison
  const evolutionMap = new Map<
    string,
    { name: string; unit: string; points: { date: string; val: string; flag: string }[] }
  >();
  for (const ex of chart.exam_timeline) {
    const entry = evolutionMap.get(ex.analyte_canonical_code) || {
      name: ex.analyte_raw_name,
      unit: ex.unit,
      points: [],
    };
    entry.points.push({ date: ex.exam_date, val: ex.value_text, flag: ex.flag });
    evolutionMap.set(ex.analyte_canonical_code, entry);
  }
  const longitudinalRows = Array.from(evolutionMap.entries()).filter(([, v]) => v.points.length >= 2);

  return (
    <div className="space-y-5">
      {/* RBAC notice for secretary role */}
      {!user.can_prescribe && (
        <div className="bg-amber-50 border border-amber-200 text-amber-950 rounded-2xl px-4 py-3 text-xs flex items-center gap-2.5">
          <Lock className="w-4 h-4 text-amber-700 shrink-0" />
          <div>
            <strong>Modo Secretária (RBAC / LGPD):</strong> você pode gerenciar agenda, cadastros e anexar exames, mas
            resultados laboratoriais, PDFs clínicos e prescrições ficam restritos ao médico.
          </div>
        </div>
      )}

      {/* Patient Banner */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-xl font-bold text-slate-900">{chart.patient.full_name}</h2>
              <span className="text-xs bg-slate-100 text-slate-600 px-2 py-0.5 rounded-full">
                {chart.patient.sex === "F" ? "Feminino" : "Masculino"} • Nasc.{" "}
                {new Date(chart.patient.birth_date + "T12:00:00").toLocaleDateString("pt-BR")}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              WhatsApp: <span className="font-mono text-slate-700">{chart.patient.primary_phone || "Não informado"}</span>{" "}
              • CPF: {chart.patient.cpf_masked}
            </p>
            <div className="flex flex-wrap gap-2 mt-3">
              {chart.patient.allergies_text && (
                <span className="inline-flex items-center gap-1 text-xs bg-rose-50 text-rose-800 border border-rose-200 px-2.5 py-1 rounded-lg">
                  <ShieldAlert className="w-3.5 h-3.5" />
                  Alergias: {chart.patient.allergies_text}
                </span>
              )}
              {chart.patient.chronic_conditions_text && (
                <span className="inline-flex items-center gap-1 text-xs bg-slate-100 text-slate-700 px-2.5 py-1 rounded-lg">
                  Condições: {chart.patient.chronic_conditions_text}
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
              className="inline-flex items-center gap-1.5 bg-white hover:bg-slate-100 text-slate-700 border border-slate-300 text-xs font-semibold px-3.5 py-2.5 rounded-xl transition disabled:opacity-50"
            >
              <FileUp className="w-4 h-4 text-brand-700" />
              {uploading ? "Processando..." : "Subir Exame (PDF/Foto)"}
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept="application/pdf,.pdf,image/*"
              onChange={handleDirectUpload}
              className="hidden"
            />

            {user.can_prescribe && (
              <a
                href={withAuthUrl(`/api/patients/${chart.patient.id}/export-zip`)}
                download
                title="Baixar prontuário completo em PDF + exames originais (.ZIP) para guarda CFM / portabilidade LGPD"
                className="inline-flex items-center gap-1.5 bg-white hover:bg-slate-100 text-slate-700 border border-slate-300 text-xs font-semibold px-3.5 py-2.5 rounded-xl transition"
              >
                <Download className="w-4 h-4 text-brand-700" />
                Baixar Prontuário (.ZIP)
              </a>
            )}

            {user.can_prescribe && !activeEncounter && (
              <button
                onClick={handleStartConsultation}
                disabled={startingEncounter}
                className="inline-flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold px-4 py-2.5 rounded-xl shadow-sm transition disabled:opacity-50"
              >
                <Play className="w-4 h-4 fill-current" />
                {startingEncounter ? "Iniciando..." : "Iniciar Atendimento"}
              </button>
            )}

            {user.can_prescribe && (
              <button
                onClick={() => setShowRxModal(true)}
                className="inline-flex items-center gap-2 bg-brand-700 hover:bg-brand-800 text-white text-xs font-semibold px-3.5 py-2.5 rounded-xl shadow-sm transition"
              >
                <Pill className="w-4 h-4" />
                Prescrição Rápida
              </button>
            )}
          </div>
        </div>

        {(lastFinalizedEncounter || lastCreatedLink) && (
          <div className="mt-4 bg-emerald-50 border border-emerald-200 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs text-emerald-900">
            <div>
              <span className="font-bold">
                {lastFinalizedEncounter
                  ? "Atendimento finalizado e salvo no prontuário!"
                  : "Prescrição emitida e enviada ao WhatsApp!"}
              </span>{" "}
              {(lastFinalizedEncounter?.secure_link_url || lastCreatedLink) && (
                <>
                  Link seguro:{" "}
                  <a
                    href={lastFinalizedEncounter?.secure_link_url || lastCreatedLink || "#"}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline font-mono font-semibold"
                  >
                    {lastFinalizedEncounter?.secure_link_url || lastCreatedLink}
                  </a>
                </>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {lastFinalizedEncounter?.exam_request_pdf_url && (
                <a
                  href={withAuthUrl(lastFinalizedEncounter.exam_request_pdf_url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 bg-white border border-emerald-300 text-emerald-900 px-3 py-1.5 rounded-lg font-semibold hover:bg-emerald-100"
                >
                  <FlaskConical className="w-3.5 h-3.5" />
                  Pedido de Exames (PDF)
                </a>
              )}
              {lastFinalizedEncounter?.prescription_pdf_url && (
                <a
                  href={withAuthUrl(lastFinalizedEncounter.prescription_pdf_url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 bg-white border border-emerald-300 text-emerald-900 px-3 py-1.5 rounded-lg font-semibold hover:bg-emerald-100"
                >
                  <Pill className="w-3.5 h-3.5" />
                  Receita (PDF)
                </a>
              )}
              {(lastFinalizedEncounter?.secure_link_url || lastCreatedLink) && (
                <a
                  href={lastFinalizedEncounter?.secure_link_url || lastCreatedLink || "#"}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 bg-emerald-700 text-white px-3 py-1.5 rounded-lg font-medium hover:bg-emerald-800"
                >
                  Abrir visão do paciente <ExternalLink className="w-3.5 h-3.5" />
                </a>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Live Active Consultation Workspace */}
      {user.can_prescribe && activeEncounter && (
        <ConsultationPanel
          patient={chart.patient}
          encounter={activeEncounter}
          appointmentId={activeAppointment?.id}
          onFinalized={(fin) => {
            setActiveEncounter(null);
            setLastFinalizedEncounter(fin);
            setLastCreatedLink(fin.secure_link_url || null);
            onRefresh();
          }}
          onCancelled={() => {
            setActiveEncounter(null);
            onRefresh();
          }}
        />
      )}

      {/* Pre-Consult 30-Second Briefing + 1-Click Copy for External EHR + Home Vital Diary */}
      {user.can_edit_exams && chart.briefing && (
        <div className="bg-gradient-to-br from-brand-50/90 to-white rounded-2xl border border-cyan-200 p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-brand-700" />
              <div>
                <h3 className="text-sm font-bold text-brand-900">Briefing Pré-Consulta (30 segundos)</h3>
                <p className="text-[11px] text-slate-600">
                  Resumo pronto para colar no seu prontuário (iClinic, Feegow, HiDoctor) sem redigitar.
                </p>
              </div>
            </div>
            <button
              onClick={handleCopyBriefing}
              className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3.5 py-2 rounded-xl shadow-sm transition ${
                copiedBriefing
                  ? "bg-emerald-600 text-white"
                  : "bg-brand-700 hover:bg-brand-800 text-white"
              }`}
            >
              {copiedBriefing ? (
                <>
                  <Check className="w-3.5 h-3.5" />
                  Copiado para o Prontuário!
                </>
              ) : (
                <>
                  <ClipboardCopy className="w-3.5 h-3.5" />
                  Copiar Resumo para Prontuário (1 clique)
                </>
              )}
            </button>
          </div>

          {/* Exam Deltas */}
          {chart.briefing.exam_deltas.length > 0 && (
            <div>
              <div className="text-[11px] font-bold text-slate-500 uppercase tracking-wider mb-2">
                Variação de Exames (Anterior → Atual)
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2">
                {chart.briefing.exam_deltas.map((d) => (
                  <div
                    key={d.analyte_canonical_code}
                    className="bg-white border border-slate-200 rounded-xl p-2.5 flex items-center justify-between gap-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-800 truncate">{d.analyte_name}</div>
                      <div className="text-[11px] text-slate-500">
                        {d.previous_value} → <strong className="text-slate-900">{d.latest_value} {d.unit}</strong>
                      </div>
                    </div>
                    <span
                      className={`inline-flex items-center gap-0.5 text-[11px] font-bold px-2 py-0.5 rounded-full shrink-0 ${
                        d.direction === "down"
                          ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                          : d.direction === "up"
                          ? "bg-rose-50 text-rose-700 border border-rose-200"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {d.direction === "down" && <ArrowDownRight className="w-3 h-3" />}
                      {d.direction === "up" && <ArrowUpRight className="w-3 h-3" />}
                      {d.delta_text}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Home Vital Diary Summary (WhatsApp BP / Glucose / Weight) */}
          <div className="bg-white rounded-xl border border-slate-200 p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                <HeartPulse className="w-4 h-4 text-rose-600" />
                Diário Domiciliar via WhatsApp (Pressão, Glicemia e Peso)
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                {chart.briefing.vital_summary.bp_count > 0 && (
                  <span className="bg-rose-50 border border-rose-200 text-rose-900 font-semibold px-2.5 py-0.5 rounded-full">
                    Média PA: {chart.briefing.vital_summary.bp_avg_systolic}x{chart.briefing.vital_summary.bp_avg_diastolic} mmHg ({chart.briefing.vital_summary.bp_count}x)
                  </span>
                )}
                {chart.briefing.vital_summary.glucose_count > 0 && (
                  <span className="bg-amber-50 border border-amber-200 text-amber-900 font-semibold px-2.5 py-0.5 rounded-full">
                    Média Glicemia: {String(chart.briefing.vital_summary.glucose_avg).replace(".", ",")} mg/dL ({chart.briefing.vital_summary.glucose_count}x)
                  </span>
                )}
                {chart.briefing.vital_summary.weight_latest !== null && chart.briefing.vital_summary.weight_latest !== undefined && (
                  <span className="bg-slate-100 text-slate-800 font-semibold px-2.5 py-0.5 rounded-full">
                    Peso: {String(chart.briefing.vital_summary.weight_latest).replace(".", ",")} kg
                  </span>
                )}
              </div>
            </div>

            {chart.vital_logs.length === 0 ? (
              <p className="text-[11px] text-slate-500">
                Nenhum registro domiciliar ainda. Peça ao paciente para enviar no WhatsApp (ex.: &quot;pressão 13 por 8 manhã&quot; ou &quot;glicemia jejum 112&quot;).
              </p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {chart.vital_logs.slice(0, 8).map((v) => (
                  <span
                    key={v.id}
                    className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg border ${
                      v.alert_flag === "emergency"
                        ? "bg-rose-100 border-rose-300 text-rose-900 font-bold"
                        : v.alert_flag === "attention"
                        ? "bg-amber-50 border-amber-200 text-amber-900 font-medium"
                        : "bg-slate-50 border-slate-200 text-slate-700"
                    }`}
                  >
                    <Activity className="w-3 h-3 shrink-0" />
                    {v.metric_type === "blood_pressure"
                      ? `PA ${v.systolic}x${v.diastolic} mmHg`
                      : v.metric_type === "glucose"
                      ? `Glicemia ${v.value_numeric} mg/dL`
                      : `Peso ${v.value_numeric} kg`}
                    <span className="text-slate-400">
                      ({v.period} • {new Date(v.recorded_at).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })})
                    </span>
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Longitudinal Evolution Comparison */}
      {user.can_edit_exams && longitudinalRows.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
          <h3 className="text-sm font-bold text-slate-800 mb-2.5">
            Evolução Longitudinal de Exames (Comparativo entre Datas)
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
            {longitudinalRows.map(([code, data]) => {
              const sorted = [...data.points].sort((a, b) => a.date.localeCompare(b.date));
              return (
                <div key={code} className="border border-slate-200 rounded-xl p-3 bg-slate-50/70">
                  <div className="text-xs font-semibold text-slate-800">{data.name}</div>
                  <div className="mt-2 flex items-center flex-wrap gap-2 text-xs">
                    {sorted.map((pt, i) => (
                      <React.Fragment key={i}>
                        <div className="bg-white border border-slate-200 rounded-lg px-2 py-1">
                          <div className="text-[10px] text-slate-400">
                            {new Date(pt.date + "T12:00:00").toLocaleDateString("pt-BR")}
                          </div>
                          <div
                            className={`font-bold ${
                              pt.flag === "high"
                                ? "text-rose-700"
                                : pt.flag === "low"
                                ? "text-amber-700"
                                : "text-emerald-700"
                            }`}
                          >
                            {pt.val} {data.unit}
                          </div>
                        </div>
                        {i < sorted.length - 1 && <span className="text-slate-400">→</span>}
                      </React.Fragment>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Exam Center */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-brand-700" />
            <h3 className="text-sm font-bold text-slate-800">
              Central de Exames Recebidos (WhatsApp & Upload → Ficha com Fonte Original)
            </h3>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {chart.documents.map((doc) => (
              <button
                key={doc.id}
                onClick={() => {
                  setSelectedDocId(doc.id);
                  setSelectedPage(1);
                }}
                className={`text-xs px-2.5 py-1 rounded-lg border transition ${
                  doc.id === selectedDocId
                    ? "bg-brand-700 text-white border-brand-700 font-semibold"
                    : "bg-white text-slate-700 border-slate-300 hover:bg-slate-100"
                }`}
              >
                {doc.file_name}
              </button>
            ))}
          </div>
        </div>

        {!activeDoc ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Nenhum exame enviado ainda para este paciente. Envie pelo <strong>Simulador WhatsApp</strong> ao lado ou
            clique em <strong>Subir Exame (PDF/Foto)</strong> acima!
          </div>
        ) : !user.can_edit_exams ? (
          <div className="p-6 text-xs text-slate-600 flex items-center gap-2">
            <Lock className="w-4 h-4 text-slate-400" />
            <span>
              Arquivo <strong>{activeDoc.file_name}</strong> recebido ({activeDoc.source}) e vinculado à ficha.
              Visualização clínica liberada exclusivamente para o médico.
            </span>
          </div>
        ) : (
          <div className={`grid grid-cols-1 ${compactLayout ? "" : "xl:grid-cols-12"}`}>
            {/* Extracted Structured Table */}
            <div
              className={`${
                compactLayout ? "border-b" : "xl:col-span-7 border-b xl:border-b-0 xl:border-r"
              } p-4 border-slate-200 space-y-3`}
            >
              {activeDoc.extracted_summary && (
                <div className="text-xs bg-cyan-50 border border-cyan-200 text-cyan-950 rounded-xl px-3.5 py-2.5">
                  {activeDoc.extracted_summary}
                </div>
              )}

              {activeDoc.exam_results.length === 0 ? (
                <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>
                    Documento salvo na ficha sem extração automática de analitos. Confira o documento original abaixo ou
                    ative o <strong>Gemini Multimodal</strong> na aba <em>Clínica & Integrações</em>.
                  </span>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="py-2 pr-2 font-semibold">Exame</th>
                        <th className="py-2 px-2 font-semibold">Resultado</th>
                        <th className="py-2 px-2 font-semibold">Ref. Lab</th>
                        <th className="py-2 px-2 font-semibold">Fonte</th>
                        <th className="py-2 pl-2 font-semibold text-right">Conferência</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {activeDoc.exam_results.map((ex) => {
                        const isEditing = editingExamId === ex.id;
                        return (
                          <tr
                            key={ex.id}
                            onClick={() => !isEditing && setSelectedPage(ex.source_page)}
                            className="hover:bg-cyan-50/50 cursor-pointer transition"
                          >
                            <td className="py-2.5 pr-2 font-medium text-slate-800">{ex.analyte_raw_name}</td>
                            <td className="py-2.5 px-2 whitespace-nowrap">
                              {isEditing ? (
                                <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                                  <input
                                    value={editValueText}
                                    onChange={(e) => setEditValueText(e.target.value)}
                                    className="w-16 border border-brand-600 rounded px-1.5 py-0.5 text-xs font-bold"
                                  />
                                  <select
                                    value={editFlag}
                                    onChange={(e) => setEditFlag(e.target.value)}
                                    className="border border-slate-300 rounded px-1 py-0.5 text-[11px]"
                                  >
                                    <option value="normal">Na faixa</option>
                                    <option value="high">Acima</option>
                                    <option value="low">Abaixo</option>
                                    <option value="review">Revisar</option>
                                  </select>
                                </div>
                              ) : (
                                <>
                                  <span className="font-bold text-slate-900">
                                    {ex.value_text} {ex.unit}
                                  </span>
                                  <span
                                    className={`ml-1.5 inline-block text-[10px] font-semibold px-1.5 py-0.5 rounded border ${flagBadge(
                                      ex.flag
                                    )}`}
                                  >
                                    {flagLabel(ex.flag)}
                                  </span>
                                </>
                              )}
                            </td>
                            <td className="py-2.5 px-2 text-slate-500">{ex.ref_raw_text}</td>
                            <td className="py-2.5 px-2">
                              <span className="text-[11px] font-mono bg-slate-100 text-brand-700 px-1.5 py-0.5 rounded">
                                Pág. {ex.source_page}
                              </span>
                            </td>
                            <td className="py-2.5 pl-2 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                              {isEditing ? (
                                <div className="inline-flex items-center gap-1">
                                  <button
                                    onClick={() => handleSaveExamEdit(ex.id)}
                                    disabled={reviewingId === ex.id}
                                    className="p-1 bg-emerald-600 text-white rounded hover:bg-emerald-700"
                                    title="Salvar correção"
                                  >
                                    <Check className="w-3.5 h-3.5" />
                                  </button>
                                  <button
                                    onClick={() => setEditingExamId(null)}
                                    className="p-1 bg-slate-200 text-slate-700 rounded hover:bg-slate-300"
                                    title="Cancelar"
                                  >
                                    <X className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              ) : (
                                <div className="inline-flex items-center gap-1.5">
                                  {ex.reviewed ? (
                                    <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700 font-medium">
                                      <CheckCircle2 className="w-3.5 h-3.5" /> Conferido
                                    </span>
                                  ) : (
                                    <button
                                      onClick={() => handleReviewExam(ex.id)}
                                      disabled={reviewingId === ex.id}
                                      className="text-[11px] font-semibold bg-amber-100 hover:bg-amber-200 text-amber-900 px-2 py-1 rounded-md transition"
                                    >
                                      {reviewingId === ex.id ? "..." : "Confirmar"}
                                    </button>
                                  )}
                                  <button
                                    onClick={() => startEditExam(ex)}
                                    title="Corrigir valor extraído"
                                    className="p-1 text-slate-400 hover:text-brand-700 rounded"
                                  >
                                    <Pencil className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Original Document Viewer */}
            <div className={`${compactLayout ? "" : "xl:col-span-5"} bg-slate-100 flex flex-col min-h-[420px]`}>
              <div className="px-3 py-2 bg-slate-200/80 border-b border-slate-300 flex items-center justify-between text-[11px] text-slate-700">
                <span className="font-semibold truncate">{activeDoc.file_name}</span>
                <div className="flex items-center gap-2 shrink-0">
                  <span>Página {selectedPage}</span>
                  <a
                    href={withAuthUrl(activeDoc.preview_url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-brand-700 hover:underline font-semibold inline-flex items-center gap-0.5"
                  >
                    Abrir <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              </div>
              {activeDoc.mime_type === "application/pdf" ? (
                <iframe
                  key={`${activeDoc.id}-p${selectedPage}`}
                  src={`${withAuthUrl(activeDoc.preview_url)}#page=${selectedPage}`}
                  className="w-full flex-1 min-h-[380px] bg-white"
                  title={activeDoc.file_name}
                />
              ) : (
                <div className="p-4 flex-1 flex items-center justify-center">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={withAuthUrl(activeDoc.preview_url)}
                    alt={activeDoc.file_name}
                    className="max-h-[380px] rounded-lg shadow"
                  />
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Clinical Encounters / Evolutions Timeline (Doctors Only) */}
      {user.can_prescribe && (
        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ClipboardList className="w-4 h-4 text-brand-700" />
              <h3 className="text-sm font-bold text-slate-800">
                Histórico de Atendimentos & Evoluções ({chart.encounters?.filter((e) => e.status === "finalized").length || 0})
              </h3>
            </div>
          </div>

          {!chart.encounters || chart.encounters.filter((e) => e.status === "finalized").length === 0 ? (
            <p className="text-xs text-slate-500">
              Nenhum atendimento finalizado registrado ainda. Clique em <strong>Iniciar Atendimento</strong> acima
              quando o paciente entrar no consultório.
            </p>
          ) : (
            <div className="space-y-3">
              {chart.encounters
                .filter((e) => e.status === "finalized")
                .map((enc) => (
                  <div key={enc.id} className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-bold text-slate-900">
                          {new Date(enc.finished_at || enc.created_at).toLocaleString("pt-BR")}
                        </span>
                        <span className="text-slate-500">
                          {" "}
                          • {enc.doctor_name} {enc.doctor_crm ? `(${enc.doctor_crm})` : ""}
                          {enc.duration_minutes ? ` • ${enc.duration_minutes} min` : ""}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {enc.exam_request_pdf_url && (
                          <a
                            href={withAuthUrl(enc.exam_request_pdf_url)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[11px] font-semibold bg-cyan-50 text-brand-800 border border-cyan-200 px-2.5 py-1 rounded-lg hover:bg-cyan-100"
                          >
                            <FlaskConical className="w-3.5 h-3.5" />
                            Pedido de Exames (PDF)
                          </a>
                        )}
                        {enc.prescription_pdf_url && (
                          <a
                            href={withAuthUrl(enc.prescription_pdf_url)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[11px] font-semibold bg-white text-brand-700 border border-slate-200 px-2.5 py-1 rounded-lg hover:bg-slate-100"
                          >
                            <Pill className="w-3.5 h-3.5" />
                            Receita (PDF)
                          </a>
                        )}
                      </div>
                    </div>

                    {enc.chief_complaint && (
                      <p className="text-slate-800">
                        <strong className="text-slate-600">Queixa / Motivo:</strong> {enc.chief_complaint}
                      </p>
                    )}
                    {enc.clinical_notes && (
                      <p className="text-slate-700 whitespace-pre-wrap">
                        <strong className="text-slate-600">Evolução:</strong> {enc.clinical_notes}
                      </p>
                    )}
                    {enc.assessment_plan && (
                      <p className="text-slate-800">
                        <strong className="text-slate-600">Conduta:</strong> {enc.assessment_plan}
                      </p>
                    )}
                    {enc.patient_orientations && (
                      <p className="text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-lg px-2.5 py-1.5">
                        <strong>Orientações ao paciente:</strong> {enc.patient_orientations}
                      </p>
                    )}
                    {enc.requested_exams.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <span className="font-semibold text-slate-600">Exames pedidos:</span>
                        {enc.requested_exams.map((ex) => (
                          <span
                            key={ex}
                            className="bg-white border border-cyan-200 text-brand-900 text-[11px] font-medium px-2 py-0.5 rounded-full"
                          >
                            {ex}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
            </div>
          )}
        </div>
      )}

      {/* Prescriptions & Follow-ups */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Pill className="w-4 h-4 text-brand-700" />
            <h3 className="text-sm font-bold text-slate-800">Prescrições Detalhadas Emitidas</h3>
          </div>
          {!user.can_prescribe ? (
            <p className="text-xs text-slate-500">Acesso restrito ao médico (RBAC / LGPD).</p>
          ) : chart.prescriptions.length === 0 ? (
            <p className="text-xs text-slate-500">Nenhuma prescrição emitida ainda.</p>
          ) : (
            <div className="space-y-2.5">
              {chart.prescriptions.map((rx) => (
                <div key={rx.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-slate-900">{rx.title}</span>
                    {rx.pdf_url && (
                      <a
                        href={withAuthUrl(rx.pdf_url)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[11px] text-brand-700 hover:underline font-semibold"
                      >
                        Ver PDF
                      </a>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-500">
                    {new Date(rx.approved_at).toLocaleString("pt-BR")} • {rx.items.length} medicamento(s)
                  </div>
                  <ul className="space-y-1 pt-1">
                    {rx.items.map((it) => (
                      <li key={it.id} className="text-xs text-slate-700">
                        <span className="font-semibold">{it.medication_name}</span> ({it.dosage}) —{" "}
                        {it.schedule_times.join(", ")} ({it.meal_relation})
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <CalendarClock className="w-4 h-4 text-brand-700" />
            <h3 className="text-sm font-bold text-slate-800">Retornos Programados</h3>
          </div>
          {chart.follow_ups.length === 0 ? (
            <p className="text-xs text-slate-500">Nenhum retorno programado.</p>
          ) : (
            <div className="space-y-2.5">
              {chart.follow_ups.map((fu) => (
                <div key={fu.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-800">
                      Previsto: {new Date(fu.target_date + "T12:00:00").toLocaleDateString("pt-BR")}
                    </span>
                    <span className="text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full bg-cyan-100 text-cyan-800">
                      {fu.status}
                    </span>
                  </div>
                  {fu.expected_exams_text && (
                    <p className="text-slate-600">Exames de controle: {fu.expected_exams_text}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {showRxModal && (
        <PrescriptionModal
          patient={chart.patient}
          appointmentId={chart.appointments[0]?.id}
          onClose={() => setShowRxModal(false)}
          onCreated={(rx: PrescriptionOut) => {
            setShowRxModal(false);
            setLastCreatedLink(rx.secure_link_url || null);
            onRefresh();
          }}
        />
      )}
    </div>
  );
}

"use client";

import React, { useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import {
  CalendarClock,
  Clock,
  Coffee,
  Download,
  FlaskConical,
  Lock,
  Moon,
  Pill,
  Share2,
  ShieldCheck,
  Sun,
  Sunrise,
  Utensils,
  Volume2,
  VolumeX,
} from "lucide-react";
import { API_BASE, api, PrescriptionItemOut, SecureLinkMeta, SecureLinkPayload } from "@/lib/api";

interface DaySlotEntry {
  time: string;
  item: PrescriptionItemOut;
}

interface DayBucket {
  id: string;
  label: string;
  subtitle: string;
  entries: DaySlotEntry[];
}

function classifyBucket(timeStr: string, mealRelation: string): string {
  const lowMeal = mealRelation.toLowerCase();
  if (lowMeal.includes("jejum")) return "acordar";
  if (lowMeal.includes("dormir")) return "dormir";
  const [hStr, mStr] = timeStr.split(":");
  const mins = (parseInt(hStr || "8", 10) || 8) * 60 + (parseInt(mStr || "0", 10) || 0);
  if (mins < 450) return "acordar"; // < 07:30
  if (mins < 690) return "manha"; // 07:30 - 11:29
  if (mins < 1050) return "almoco"; // 11:30 - 17:29
  if (mins < 1290) return "jantar"; // 17:30 - 21:29
  return "dormir"; // >= 21:30
}

export default function PatientSecureLinkPage() {
  const params = useParams<{ token: string }>();
  const token = params?.token || "";

  const [meta, setMeta] = useState<SecureLinkMeta | null>(null);
  const [payload, setPayload] = useState<SecureLinkPayload | null>(null);
  const [birthDate, setBirthDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);

  // Accessibility: TTS voice readout & large font toggle
  const [speaking, setSpeaking] = useState(false);
  const [largeText, setLargeText] = useState(false);

  useEffect(() => {
    if (!token) return;
    api
      .getSecureLinkMeta(token)
      .then((m) => setMeta(m))
      .catch((err) => setError(err instanceof Error ? err.message : "Link indisponível"))
      .finally(() => setLoading(false));

    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [token]);

  const dayBuckets: DayBucket[] = useMemo(() => {
    if (!payload?.prescription) return [];
    const map: Record<string, DayBucket> = {
      acordar: { id: "acordar", label: "Ao Acordar / Em Jejum", subtitle: "Início do dia", entries: [] },
      manha: { id: "manha", label: "Manhã / Café da Manhã", subtitle: "07:30 – 11:30", entries: [] },
      almoco: { id: "almoco", label: "Almoço / Tarde", subtitle: "11:30 – 17:30", entries: [] },
      jantar: { id: "jantar", label: "Jantar / Noite", subtitle: "17:30 – 21:30", entries: [] },
      dormir: { id: "dormir", label: "Antes de Dormir", subtitle: "Fim da noite", entries: [] },
    };

    for (const item of payload.prescription.items) {
      const times = item.schedule_times.length > 0 ? item.schedule_times : ["08:00"];
      for (const t of times) {
        const bId = classifyBucket(t, item.meal_relation);
        map[bId].entries.push({ time: t, item });
      }
    }

    return Object.values(map)
      .filter((b) => b.entries.length > 0)
      .map((b) => ({ ...b, entries: b.entries.sort((a, b2) => a.time.localeCompare(b2.time)) }));
  }, [payload]);

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!birthDate.trim()) return;
    setVerifying(true);
    setError(null);
    try {
      const unlocked = await api.verifySecureLink(token, birthDate);
      setPayload(unlocked);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na verificação");
    } finally {
      setVerifying(false);
    }
  };

  const handleToggleSpeech = () => {
    if (typeof window === "undefined" || !("speechSynthesis" in window) || !payload) {
      alert("Seu navegador não suporta leitura em voz alta.");
      return;
    }
    if (speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }

    const parts: string[] = [
      `Olá ${payload.patient_name}. Aqui está o resumo das orientações aprovadas por ${payload.doctor_name}.`,
    ];
    for (const bucket of dayBuckets) {
      parts.push(`Período: ${bucket.label}.`);
      for (const entry of bucket.entries) {
        parts.push(
          `Às ${entry.time}: tomar ${entry.item.medication_name}, dose de ${entry.item.dosage}. ${entry.item.frequency_text}. ${entry.item.meal_relation}. ${
            entry.item.friendly_instructions || ""
          }`
        );
      }
    }
    const orientationsText = payload.patient_orientations || payload.prescription?.general_instructions;
    if (orientationsText) {
      parts.push(`Orientações gerais: ${orientationsText}`);
    }
    if (payload.requested_exams && payload.requested_exams.length > 0) {
      parts.push(`Exames solicitados pelo médico: ${payload.requested_exams.join(", ")}.`);
    }
    if (payload.next_follow_up) {
      const dt = new Date(payload.next_follow_up.target_date + "T12:00:00").toLocaleDateString("pt-BR");
      parts.push(`Seu retorno programado está previsto para ${dt}.`);
    }

    const utterance = new SpeechSynthesisUtterance(parts.join(" "));
    utterance.lang = "pt-BR";
    utterance.rate = 0.95;
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.cancel();
    setSpeaking(true);
    window.speechSynthesis.speak(utterance);
  };

  const handleShareFamily = () => {
    if (typeof window === "undefined" || !payload) return;
    const msg = encodeURIComponent(
      `Olá! Compartilho o link seguro das orientações médicas de ${payload.patient_name} (${payload.clinic_name}). Para abrir, informe a data de nascimento do paciente: ${window.location.href}`
    );
    window.open(`https://wa.me/?text=${msg}`, "_blank", "noopener,noreferrer");
  };

  const bucketIcon = (id: string) => {
    if (id === "acordar") return <Sunrise className="w-5 h-5 text-amber-600" />;
    if (id === "manha") return <Coffee className="w-5 h-5 text-orange-600" />;
    if (id === "almoco") return <Sun className="w-5 h-5 text-yellow-600" />;
    if (id === "jantar") return <Utensils className="w-5 h-5 text-brand-700" />;
    return <Moon className="w-5 h-5 text-indigo-700" />;
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-600">
        Verificando link seguro...
      </div>
    );
  }

  return (
    <div className={`min-h-screen bg-slate-50 py-8 px-4 ${largeText ? "text-lg" : "text-base"}`}>
      <div className="max-w-2xl mx-auto space-y-5">
        {/* Header */}
        <div className="bg-[#0B415D] text-white rounded-2xl p-6 shadow-md space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/logo-full.png" alt="NM Health AI" className="h-7 w-auto object-contain" />
            <div className="flex items-center gap-2">
              <span className="hidden sm:inline-flex items-center gap-1 text-cyan-200 text-[11px] font-semibold uppercase tracking-wider">
                <ShieldCheck className="w-3.5 h-3.5" />
                Acesso Protegido LGPD
              </span>
              <button
                type="button"
                onClick={() => setLargeText((v) => !v)}
                className="text-xs font-bold bg-white/15 hover:bg-white/25 px-3 py-1 rounded-full transition"
              >
                {largeText ? "Fonte Normal (A-)" : "Ampliar Fonte (A+)"}
              </button>
            </div>
          </div>
          <div className="pt-2 border-t border-cyan-300/20">
            <h1 className="text-xl font-bold">{payload?.clinic_name || meta?.clinic_name || "Portal Seguro"}</h1>
            <p className="text-sm text-cyan-100 mt-0.5">
              {payload
                ? `${payload.doctor_name} (${payload.doctor_crm})`
                : meta
                ? `Documento enviado por ${meta.doctor_name}`
                : "Documento clínico protegido"}
            </p>
          </div>
        </div>

        {/* Step 1: 2FA Light Verification */}
        {!payload && meta && (
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
            <div className="flex items-start gap-3">
              <div className="p-2.5 rounded-xl bg-brand-50 text-brand-700">
                <Lock className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  Olá, {meta.patient_first_name}! Confirme sua identidade
                </h2>
                <p className="text-sm text-slate-600 mt-1">
                  Para proteger sua privacidade, informe a data de nascimento do paciente para visualizar seu mapa de
                  horários, prescrição e orientações.
                </p>
              </div>
            </div>

            {error && (
              <div className="bg-rose-50 border border-rose-200 text-rose-800 text-sm rounded-xl px-4 py-3">
                {error}
              </div>
            )}

            <form onSubmit={handleVerify} className="space-y-4">
              <div>
                <label className="block text-sm font-semibold text-slate-700 mb-1.5">
                  Data de nascimento (DD/MM/AAAA)
                </label>
                <input
                  type="text"
                  placeholder="Ex: 14/05/1972"
                  value={birthDate}
                  onChange={(e) => setBirthDate(e.target.value)}
                  className="w-full text-base border border-slate-300 rounded-xl px-4 py-3 focus:outline-none focus:ring-2 focus:ring-brand-600"
                  required
                />
              </div>
              <button
                type="submit"
                disabled={verifying || meta.locked}
                className="w-full bg-brand-700 hover:bg-brand-800 text-white text-base font-semibold py-3 rounded-xl shadow-sm transition disabled:opacity-50"
              >
                {verifying ? "Validando..." : "Desbloquear Prescrição e Mapa do Dia"}
              </button>
            </form>
          </div>
        )}

        {!payload && !meta && error && (
          <div className="bg-white rounded-2xl border border-rose-200 p-6 text-center text-rose-800 text-sm">
            {error}
          </div>
        )}

        {/* Step 2: Unlocked Accessible Patient View */}
        {payload && (
          <>
            {/* Quick Accessibility & Action Bar */}
            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={handleToggleSpeech}
                className={`flex-1 min-w-[160px] flex items-center justify-center gap-2 font-bold text-sm px-4 py-3 rounded-2xl shadow-sm transition ${
                  speaking
                    ? "bg-rose-600 hover:bg-rose-700 text-white"
                    : "bg-emerald-700 hover:bg-emerald-800 text-white"
                }`}
              >
                {speaking ? <VolumeX className="w-5 h-5" /> : <Volume2 className="w-5 h-5" />}
                {speaking ? "Parar leitura" : "Ouvir em voz alta"}
              </button>

              {payload.pdf_download_url && (
                <a
                  href={`${API_BASE}${payload.pdf_download_url}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex-1 min-w-[160px] flex items-center justify-center gap-2 bg-brand-700 hover:bg-brand-800 text-white text-sm font-bold px-4 py-3 rounded-2xl shadow-sm"
                >
                  <Download className="w-5 h-5" />
                  Receita (PDF)
                </a>
              )}

              {payload.exam_request_pdf_url && (
                <a
                  href={`${API_BASE}${payload.exam_request_pdf_url}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex-1 min-w-[180px] flex items-center justify-center gap-2 bg-cyan-700 hover:bg-cyan-800 text-white text-sm font-bold px-4 py-3 rounded-2xl shadow-sm"
                >
                  <FlaskConical className="w-5 h-5" />
                  Pedido de Exames (PDF)
                </a>
              )}

              <button
                type="button"
                onClick={handleShareFamily}
                className="flex-1 min-w-[150px] flex items-center justify-center gap-2 bg-white hover:bg-slate-100 text-slate-800 border border-slate-300 text-sm font-bold px-4 py-3 rounded-2xl shadow-sm"
              >
                <Share2 className="w-5 h-5 text-brand-700" />
                Avisar familiar
              </button>
            </div>

            {/* Visual Day Map (when prescription exists) */}
            {payload.prescription && dayBuckets.length > 0 && (
            <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
              <div className="border-b border-slate-100 pb-3">
                <h2 className="text-lg font-bold text-slate-900">Mapa Visual do Seu Dia</h2>
                <p className="text-sm text-slate-600">
                  Paciente: <strong>{payload.patient_name}</strong> • Organizado por horário para facilitar o uso
                </p>
              </div>

              <div className="space-y-3.5">
                {dayBuckets.map((bucket) => (
                  <div
                    key={bucket.id}
                    className="rounded-2xl border border-slate-200 bg-slate-50/70 overflow-hidden"
                  >
                    <div className="px-4 py-2.5 bg-white border-b border-slate-200 flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        {bucketIcon(bucket.id)}
                        <span className="font-bold text-slate-900">{bucket.label}</span>
                      </div>
                      <span className="text-xs text-slate-500">{bucket.subtitle}</span>
                    </div>

                    <div className="p-3.5 space-y-2.5">
                      {bucket.entries.map((entry, i) => (
                        <div
                          key={`${bucket.id}-${entry.item.id}-${i}`}
                          className="bg-white rounded-xl border border-slate-200 p-3.5 flex items-start gap-3"
                        >
                          <div className="bg-brand-700 text-white font-bold text-sm px-2.5 py-1.5 rounded-xl shrink-0 flex items-center gap-1">
                            <Clock className="w-3.5 h-3.5" />
                            {entry.time}
                          </div>
                          <div className="space-y-1 flex-1">
                            <div className="flex flex-wrap items-center justify-between gap-1">
                              <div className="font-bold text-slate-900 flex items-center gap-1.5">
                                <Pill className="w-4 h-4 text-brand-700" />
                                {entry.item.medication_name} — {entry.item.dosage}
                              </div>
                              <span className="text-xs font-semibold bg-cyan-50 text-brand-800 px-2 py-0.5 rounded-full">
                                {entry.item.meal_relation}
                              </span>
                            </div>
                            <p className="text-sm text-slate-700">
                              {entry.item.frequency_text} ({entry.item.route}) •{" "}
                              {entry.item.duration_days ? `${entry.item.duration_days} dias` : "Uso contínuo"}
                            </p>
                            {entry.item.friendly_instructions && (
                              <p className="text-sm text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-2.5">
                                {entry.item.friendly_instructions}
                              </p>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
            )}

            {/* Patient Orientations */}
            {(payload.patient_orientations || payload.prescription?.general_instructions) && (
              <div className="p-5 rounded-2xl bg-amber-50 border border-amber-200 text-sm text-amber-950 shadow-sm">
                <div className="font-bold text-base mb-1">Orientações Gerais do Médico</div>
                <p className="whitespace-pre-wrap">
                  {payload.patient_orientations || payload.prescription?.general_instructions}
                </p>
              </div>
            )}

            {/* Requested Exams Card */}
            {payload.requested_exams && payload.requested_exams.length > 0 && (
              <div className="bg-white rounded-2xl border border-cyan-200 p-6 shadow-sm space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FlaskConical className="w-5 h-5 text-brand-700" />
                    <h2 className="text-lg font-bold text-slate-900">Pedido de Exames Solicitados</h2>
                  </div>
                  {payload.exam_request_pdf_url && (
                    <a
                      href={`${API_BASE}${payload.exam_request_pdf_url}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 text-xs font-bold bg-brand-700 hover:bg-brand-800 text-white px-3 py-2 rounded-xl"
                    >
                      <Download className="w-4 h-4" />
                      Baixar Guia (PDF)
                    </a>
                  )}
                </div>
                {payload.exam_request_indication && (
                  <p className="text-xs text-slate-600">
                    <strong>Indicação clínica:</strong> {payload.exam_request_indication}
                  </p>
                )}
                <ul className="space-y-2">
                  {payload.requested_exams.map((ex, i) => (
                    <li
                      key={`${ex}-${i}`}
                      className="flex items-center gap-2.5 bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-sm font-medium text-slate-800"
                    >
                      <span className="w-6 h-6 rounded-full bg-brand-100 text-brand-800 text-xs font-bold flex items-center justify-center shrink-0">
                        {i + 1}
                      </span>
                      <span>{ex}</span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-slate-500">
                  Assim que os resultados ficarem prontos, envie o PDF ou foto direto no WhatsApp da clínica para o
                  médico conferir antes do seu retorno.
                </p>
              </div>
            )}

            {payload.next_follow_up && (
              <div className="bg-cyan-50 border border-cyan-200 rounded-2xl p-5 flex items-start gap-3">
                <CalendarClock className="w-6 h-6 text-brand-700 shrink-0 mt-0.5" />
                <div className="text-sm text-cyan-950">
                  <div className="font-bold text-base">
                    Retorno Programado:{" "}
                    {new Date(payload.next_follow_up.target_date + "T12:00:00").toLocaleDateString("pt-BR")}
                  </div>
                  {payload.next_follow_up.expected_exams_text && (
                    <p className="mt-1">
                      <strong>Exames para levar no retorno:</strong> {payload.next_follow_up.expected_exams_text}
                    </p>
                  )}
                  <p className="text-xs text-cyan-800 mt-1.5">
                    Você receberá um lembrete automático pelo WhatsApp alguns dias antes para escolher seu horário.
                  </p>
                </div>
              </div>
            )}

            <p className="text-center text-xs text-slate-500 pb-6">
              Nunca altere doses por conta própria nem compense doses esquecidas. Em caso de emergência, procure o
              pronto-socorro ou ligue 192.
            </p>
          </>
        )}
      </div>
    </div>
  );
}

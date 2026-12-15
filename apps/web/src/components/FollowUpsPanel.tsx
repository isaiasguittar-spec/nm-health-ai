"use client";

import React, { useState } from "react";
import { BellRing, CalendarClock, ListChecks, Plus, Send, Trash2 } from "lucide-react";
import { api, FollowUpItem, PatientSummary, ReminderItem, WaitlistItem } from "@/lib/api";

interface Props {
  patients: PatientSummary[];
  waitlist: WaitlistItem[];
  followUps: FollowUpItem[];
  reminders: ReminderItem[];
  onRefresh: () => void;
}

export default function FollowUpsPanel({
  patients,
  waitlist,
  followUps,
  reminders,
  onRefresh,
}: Props) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const [sendingRemId, setSendingRemId] = useState<string | null>(null);
  const [dispatching, setDispatching] = useState(false);
  const [wlPatientId, setWlPatientId] = useState(patients[0]?.id || "");
  const [wlNotes, setWlNotes] = useState("Deseja adiantar caso haja desistência");
  const [addingWl, setAddingWl] = useState(false);

  const handleNotifyFollowUp = async (id: string) => {
    setBusyId(id);
    try {
      await api.notifyFollowUp(id);
      onRefresh();
    } finally {
      setBusyId(null);
    }
  };

  const handleDispatchReminders = async () => {
    setDispatching(true);
    try {
      const res = await api.dispatchReminders();
      alert(`${res.sent_count} alerta(s) de consulta disparado(s) no WhatsApp!`);
      onRefresh();
    } finally {
      setDispatching(false);
    }
  };

  const handleSendSingleReminder = async (id: string) => {
    setSendingRemId(id);
    try {
      await api.sendSingleReminder(id);
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Não foi possível enviar o alerta.");
    } finally {
      setSendingRemId(null);
    }
  };

  const reminderTypeLabel = (t: string) => {
    if (t === "confirm_24h") return "Confirmação 24h antes";
    if (t === "confirm_48h") return "Confirmação 48h antes";
    if (t === "alert_24h") return "Alerta 24h antes";
    if (t === "alert_2h") return "Lembrete 2h antes";
    return t;
  };

  const reminderStatusBadge = (s: string) => {
    if (s === "sent") return { label: "Enviado", cls: "bg-emerald-100 text-emerald-800" };
    if (s === "skipped") return { label: "Já confirmada", cls: "bg-cyan-100 text-cyan-800" };
    if (s === "cancelled") return { label: "Cancelado", cls: "bg-slate-200 text-slate-600" };
    return { label: "Aguardando horário", cls: "bg-amber-100 text-amber-800" };
  };

  const handleAddWaitlist = async (e: React.FormEvent) => {
    e.preventDefault();
    const pid = wlPatientId || patients[0]?.id;
    if (!pid) return;
    setAddingWl(true);
    try {
      await api.addToWaitlist({ patient_id: pid, preferred_period: "qualquer", notes: wlNotes });
      setWlNotes("");
      onRefresh();
    } finally {
      setAddingWl(false);
    }
  };

  const handleRemoveWaitlist = async (id: string) => {
    await api.removeFromWaitlist(id);
    onRefresh();
  };

  return (
    <div className="space-y-5">
      {/* Smart Waitlist */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ListChecks className="w-5 h-5 text-brand-700" />
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Lista de Espera Inteligente (Auto-preenchimento no Cancelamento)
              </h3>
              <p className="text-xs text-slate-500">
                Quando qualquer consulta é cancelada (no WhatsApp ou no botão × da agenda à esquerda), o sistema
                oferece a vaga automaticamente no WhatsApp dos pacientes abaixo.
              </p>
            </div>
          </div>
        </div>

        <form onSubmit={handleAddWaitlist} className="grid grid-cols-1 md:grid-cols-12 gap-2 text-xs">
          <select
            value={wlPatientId || patients[0]?.id || ""}
            onChange={(e) => setWlPatientId(e.target.value)}
            className="md:col-span-4 border border-slate-300 rounded-lg px-2.5 py-2 bg-white"
          >
            {patients.map((p) => (
              <option key={p.id} value={p.id}>
                {p.full_name}
              </option>
            ))}
          </select>
          <input
            value={wlNotes}
            onChange={(e) => setWlNotes(e.target.value)}
            placeholder="Observação (ex: prefere manhã)"
            className="md:col-span-5 border border-slate-300 rounded-lg px-3 py-2"
          />
          <button
            type="submit"
            disabled={addingWl}
            className="md:col-span-3 inline-flex items-center justify-center gap-1 bg-brand-700 hover:bg-brand-800 text-white font-semibold px-3 py-2 rounded-lg disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" />
            Colocar na fila
          </button>
        </form>

        <div className="space-y-2">
          {waitlist.length === 0 ? (
            <p className="text-xs text-slate-500">Nenhum paciente na lista de espera.</p>
          ) : (
            waitlist.map((w) => (
              <div
                key={w.id}
                className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-slate-900">{w.patient_name}</span>
                    <span className="font-mono text-[11px] text-slate-500">{w.patient_phone}</span>
                    <span
                      className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                        w.status === "booked"
                          ? "bg-emerald-100 text-emerald-800"
                          : w.status === "offered"
                          ? "bg-amber-100 text-amber-800"
                          : "bg-cyan-100 text-cyan-800"
                      }`}
                    >
                      {w.status === "waiting"
                        ? "Aguardando vaga"
                        : w.status === "offered"
                        ? "Vaga oferecida no WhatsApp"
                        : w.status === "booked"
                        ? "Encaixe confirmado!"
                        : w.status}
                    </span>
                  </div>
                  {w.notes && <p className="text-slate-600 mt-0.5">{w.notes}</p>}
                  {w.offered_slot_starts_at && (
                    <p className="text-[11px] text-brand-700 font-medium mt-0.5">
                      Horário oferecido: {new Date(w.offered_slot_starts_at).toLocaleString("pt-BR")}
                    </p>
                  )}
                </div>
                <button
                  onClick={() => handleRemoveWaitlist(w.id)}
                  title="Remover da lista"
                  className="p-1.5 text-slate-400 hover:text-rose-600 rounded"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Follow-up Automation */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <CalendarClock className="w-5 h-5 text-brand-700" />
            <div>
              <h3 className="text-sm font-bold text-slate-900">Retornos Programados (Proativo via WhatsApp)</h3>
              <p className="text-xs text-slate-500">
                Dispare o convite de retorno para ver a mensagem chegando no Simulador WhatsApp ao lado.
              </p>
            </div>
          </div>
        </div>

        <div className="space-y-2.5">
          {followUps.map((fu) => (
            <div
              key={fu.id}
              className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl border border-slate-200 bg-slate-50"
            >
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-bold text-slate-900">{fu.patient_name}</span>
                  <span className="text-[11px] font-mono text-slate-500">{fu.patient_phone}</span>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                      fu.status === "booked"
                        ? "bg-emerald-100 text-emerald-800"
                        : fu.status === "notified"
                        ? "bg-amber-100 text-amber-800"
                        : "bg-slate-200 text-slate-700"
                    }`}
                  >
                    {fu.status}
                  </span>
                </div>
                <p className="text-xs text-slate-600">
                  Data prevista:{" "}
                  <strong>{new Date(fu.target_date + "T12:00:00").toLocaleDateString("pt-BR")}</strong>
                  {fu.expected_exams_text ? ` • Exames: ${fu.expected_exams_text}` : ""}
                </p>
              </div>
              <button
                onClick={() => handleNotifyFollowUp(fu.id)}
                disabled={busyId === fu.id}
                className="inline-flex items-center gap-1.5 text-xs font-semibold bg-brand-700 hover:bg-brand-800 text-white px-3.5 py-2 rounded-lg transition disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" />
                {busyId === fu.id ? "Enviando..." : "Disparar aviso WhatsApp"}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Appointment Reminders */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2">
            <BellRing className="w-5 h-5 text-brand-700" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-bold text-slate-900">Alertas de Consulta (Automático 24h + Manual)</h3>
                <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                  Automático 24h • 08h–20h
                </span>
              </div>
              <p className="text-xs text-slate-500">
                1 aviso enxuto dispara sozinho 24h antes (pulando quem já confirmou). Você também pode enviar manualmente abaixo.
              </p>
            </div>
          </div>
          <button
            onClick={handleDispatchReminders}
            disabled={dispatching}
            className="text-xs font-semibold bg-emerald-700 hover:bg-emerald-800 text-white px-3.5 py-2 rounded-lg transition disabled:opacity-50"
          >
            {dispatching ? "Disparando..." : "Enviar todos os pendentes agora"}
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2 pr-3">Paciente</th>
                <th className="py-2 px-3">Tipo</th>
                <th className="py-2 px-3">Disparo automático previsto</th>
                <th className="py-2 px-3">Status</th>
                <th className="py-2 pl-3 text-right">Envio manual</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {reminders.map((r) => {
                const st = reminderStatusBadge(r.status);
                return (
                  <tr key={r.id}>
                    <td className="py-2.5 pr-3 font-medium text-slate-800">{r.patient_name}</td>
                    <td className="py-2.5 px-3 text-slate-700 font-medium">{reminderTypeLabel(r.reminder_type)}</td>
                    <td className="py-2.5 px-3 text-slate-600">
                      {new Date(r.scheduled_for).toLocaleString("pt-BR")}
                    </td>
                    <td className="py-2.5 px-3">
                      <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${st.cls}`}>
                        {st.label}
                      </span>
                    </td>
                    <td className="py-2.5 pl-3 text-right">
                      {r.status === "pending" ? (
                        <button
                          type="button"
                          onClick={() => handleSendSingleReminder(r.id)}
                          disabled={sendingRemId === r.id}
                          className="inline-flex items-center gap-1 text-[11px] font-semibold bg-brand-700 hover:bg-brand-800 text-white px-2.5 py-1 rounded-lg disabled:opacity-50"
                        >
                          <Send className="w-3 h-3" />
                          {sendingRemId === r.id ? "Enviando..." : "Enviar agora"}
                        </button>
                      ) : (
                        <span className="text-[11px] text-slate-400">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

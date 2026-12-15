"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  BellRing,
  BookOpen,
  Calendar,
  FileCheck2,
  Headphones,
  LogOut,
  MessageSquare,
  RefreshCw,
  Settings,
  ShieldCheck,
  UserPlus,
  Users,
  XCircle,
} from "lucide-react";
import {
  api,
  AppointmentItem,
  AuthUser,
  ClinicContext,
  DoctorItem,
  FollowUpItem,
  getStoredToken,
  InboxConversationItem,
  PatientChart,
  PatientSummary,
  ReminderItem,
  setStoredToken,
  WaitlistItem,
} from "@/lib/api";
import FollowUpsPanel from "@/components/FollowUpsPanel";
import HumanInboxPanel from "@/components/HumanInboxPanel";
import LoginScreen from "@/components/LoginScreen";
import PatientChartView from "@/components/PatientChartView";
import PatientModal from "@/components/PatientModal";
import PwaInstallButton from "@/components/PwaInstallButton";
import SettingsPanel from "@/components/SettingsPanel";
import WhatsAppSimulator from "@/components/WhatsAppSimulator";

export default function HomePage() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState(true);

  const [context, setContext] = useState<ClinicContext | null>(null);
  const [doctors, setDoctors] = useState<DoctorItem[]>([]);
  const [filterDoctorId, setFilterDoctorId] = useState<string>("");
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState<string>("");
  const [chart, setChart] = useState<PatientChart | null>(null);
  const [followUps, setFollowUps] = useState<FollowUpItem[]>([]);
  const [waitlist, setWaitlist] = useState<WaitlistItem[]>([]);
  const [inboxConversations, setInboxConversations] = useState<InboxConversationItem[]>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [activeTab, setActiveTab] = useState<"clinical" | "inbox" | "automation" | "settings">("clinical");
  const [showSimulator, setShowSimulator] = useState(true);
  const [showNewPatient, setShowNewPatient] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    api
      .getMe()
      .then((me) => setUser(me))
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setAuthChecking(false));
  }, []);

  const loadAll = useCallback(
    async (patientToLoad?: string, doctorFilterOverride?: string) => {
      if (!user) return;
      const activeDocFilter = doctorFilterOverride !== undefined ? doctorFilterOverride : filterDoctorId;
      try {
        setError(null);
        const [ctx, docs, pts, appts, fus, wl, inbox, rems] = await Promise.all([
          api.getContext(),
          api.getDoctors(),
          api.getPatients(activeDocFilter || undefined),
          api.getAppointments(activeDocFilter || undefined),
          api.getFollowUps(),
          api.getWaitlist(),
          api.getInboxConversations(),
          api.getReminders(),
        ]);
        setContext(ctx);
        setDoctors(docs);
        setPatients(pts);
        setAppointments(appts);
        setFollowUps(fus);
        setWaitlist(wl);
        setInboxConversations(inbox);
        setReminders(rems);

        const preferredId = patientToLoad || (pts.some((p) => p.id === selectedPatientId) ? selectedPatientId : pts[0]?.id ?? "");
        if (preferredId) {
          setSelectedPatientId(preferredId);
          const ch = await api.getPatientChart(preferredId);
          setChart(ch);
        } else {
          setSelectedPatientId("");
          setChart(null);
        }
      } catch (err) {
        const e = err as Error & { status?: number };
        if (e.status === 401) {
          setStoredToken(null);
          setUser(null);
          return;
        }
        setError(e.message || "Erro ao carregar dados da clínica.");
      }
    },
    [user, selectedPatientId, filterDoctorId]
  );

  useEffect(() => {
    if (user) {
      loadAll();
    }
  }, [user, loadAll]);

  const handleSelectPatient = async (patientId: string) => {
    setSelectedPatientId(patientId);
    setActiveTab("clinical");
    const ch = await api.getPatientChart(patientId);
    setChart(ch);
  };

  const handleGlobalRefresh = () => {
    loadAll(selectedPatientId);
    setRefreshTick((t) => t + 1);
  };

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
    setContext(null);
    setDoctors([]);
    setFilterDoctorId("");
    setPatients([]);
    setAppointments([]);
    setSelectedPatientId("");
    setChart(null);
    setFollowUps([]);
    setWaitlist([]);
    setInboxConversations([]);
    setReminders([]);
    setActiveTab("clinical");
    setError(null);
  };

  const handleCheckInAppointment = async (e: React.MouseEvent, appt: AppointmentItem) => {
    e.stopPropagation();
    try {
      await api.updateAppointmentStatus(appt.id, "checked_in");
      await loadAll(appt.patient_id, filterDoctorId);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao registrar chegada");
    }
  };

  const handleCancelAppointment = async (e: React.MouseEvent, appt: AppointmentItem) => {
    e.stopPropagation();
    const res = await api.updateAppointmentStatus(appt.id, "cancelled");
    if (res.waitlist_offered_count && res.waitlist_offered_count > 0) {
      alert(
        `Consulta de ${appt.patient_name} cancelada! A vaga liberada foi oferecida automaticamente no WhatsApp para ${res.waitlist_offered_count} paciente(s) da Lista de Espera.`
      );
    }
    handleGlobalRefresh();
  };

  if (authChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Verificando sessão segura...
      </div>
    );
  }

  if (!user) {
    return <LoginScreen onAuthenticated={(me) => setUser(me)} />;
  }

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Bar */}
      <header className="bg-[#0B415D] text-white px-5 py-3 flex flex-wrap items-center justify-between gap-3 shadow">
        <div className="flex items-center gap-3.5">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/logo-full.png" alt="NM Health AI" className="h-8 w-auto object-contain" />
          <div className="border-l border-cyan-300/25 pl-3">
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-semibold uppercase bg-cyan-400/20 text-cyan-100 px-2 py-0.5 rounded-full">
                {user.role === "secretary"
                  ? "Secretária • MFA"
                  : user.is_owner
                  ? "Diretor • MFA"
                  : "Médico • Isolado"}
              </span>
            </div>
            <p className="text-xs text-cyan-100/90 mt-0.5">
              {user.full_name} {user.crm ? `(${user.crm})` : ""} • {context?.clinic_name || user.clinic_name}
            </p>
          </div>
        </div>

        <div className="flex items-center flex-wrap gap-2">
          <span className="hidden xl:inline-flex items-center gap-1 text-[11px] bg-emerald-500/20 text-emerald-100 border border-emerald-400/30 px-2.5 py-1 rounded-full">
            <ShieldCheck className="w-3.5 h-3.5" />
            IA: {context?.ai_provider || "local"} • WA: {context?.whatsapp_mode || "sim"}
          </span>

          <button
            onClick={() => setActiveTab("clinical")}
            className={`text-xs font-semibold px-3 py-1.5 rounded-lg transition ${
              activeTab === "clinical" ? "bg-white text-brand-900" : "text-cyan-100 hover:bg-white/10"
            }`}
          >
            Agenda & Ficha
          </button>
          <button
            onClick={() => setActiveTab("inbox")}
            className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg transition ${
              activeTab === "inbox" ? "bg-white text-brand-900" : "text-cyan-100 hover:bg-white/10"
            }`}
          >
            <Headphones className="w-3.5 h-3.5" />
            Atendimento
            {inboxConversations.filter((c) => c.needs_human).length > 0 && (
              <span className="bg-amber-400 text-slate-900 text-[10px] font-bold px-1.5 py-0.2 rounded-full">
                {inboxConversations.filter((c) => c.needs_human).length}
              </span>
            )}
          </button>
          <button
            onClick={() => setActiveTab("automation")}
            className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg transition ${
              activeTab === "automation" ? "bg-white text-brand-900" : "text-cyan-100 hover:bg-white/10"
            }`}
          >
            <BellRing className="w-3.5 h-3.5" />
            Alertas & Retornos
          </button>
          <button
            onClick={() => setActiveTab("settings")}
            className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg transition ${
              activeTab === "settings" ? "bg-white text-brand-900" : "text-cyan-100 hover:bg-white/10"
            }`}
          >
            <Settings className="w-3.5 h-3.5" />
            Minha Clínica & Agenda
          </button>
          <button
            onClick={() => setShowSimulator((s) => !s)}
            className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg border transition ${
              showSimulator
                ? "bg-emerald-600 border-emerald-500 text-white"
                : "border-cyan-300/40 text-cyan-100 hover:bg-white/10"
            }`}
          >
            <MessageSquare className="w-3.5 h-3.5" />
            WhatsApp
          </button>
          <PwaInstallButton variant="header" />
          <a
            href="/manuais/Manual_Portal_Clinica_NM_Health_AI.pdf"
            download="Manual_Portal_Clinica_NM_Health_AI.pdf"
            title="Baixar Manual Ilustrado do Portal das Clínicas (PDF)"
            className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg border border-cyan-300/40 text-cyan-100 hover:bg-white/10 transition"
          >
            <BookOpen className="w-3.5 h-3.5" />
            Manual (PDF)
          </a>
          <button
            onClick={handleGlobalRefresh}
            title="Atualizar dados"
            className="p-1.5 text-cyan-100 hover:bg-white/10 rounded-lg"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
          <button
            onClick={handleLogout}
            title="Trocar usuário / Sair"
            className="inline-flex items-center gap-1 text-xs text-cyan-100 hover:bg-white/10 px-2.5 py-1.5 rounded-lg"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sair
          </button>
        </div>
      </header>

      {error && (
        <div className="bg-rose-50 border-b border-rose-200 text-rose-900 px-5 py-3 text-xs">
          <strong>Erro:</strong> {error}
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 min-h-0">
        {/* Left Sidebar: Doctor Filter (Owner/Secretary) or Strict Doctor Badge */}
        <aside className="lg:col-span-3 xl:col-span-2 bg-white border-r border-slate-200 p-3.5 space-y-5 overflow-y-auto">
          {user.can_view_all_doctors && doctors.length > 1 ? (
            <div>
              <label className="block text-[10px] font-bold text-slate-500 uppercase tracking-wider mb-1">
                Filtrar por Médico
              </label>
              <select
                value={filterDoctorId}
                onChange={(e) => {
                  const val = e.target.value;
                  setFilterDoctorId(val);
                  loadAll(undefined, val);
                }}
                className="w-full text-xs border border-slate-300 rounded-lg px-2 py-1.5 bg-slate-50 font-medium text-slate-800"
              >
                <option value="">Todos da clínica ({doctors.length})</option>
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            !user.can_view_all_doctors && (
              <div className="bg-cyan-50 border border-cyan-200 rounded-xl px-3 py-2 text-[11px] text-brand-900">
                <div className="font-bold flex items-center gap-1">
                  <ShieldCheck className="w-3.5 h-3.5 text-brand-700" />
                  Sigilo Médico Ativo
                </div>
                <p className="text-slate-600 mt-0.5">Exibindo apenas seus pacientes, consultas e retornos.</p>
              </div>
            )
          )}

          <div>
            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-700 uppercase tracking-wider mb-2.5">
              <Calendar className="w-3.5 h-3.5 text-brand-700" />
              Consultas ({appointments.filter((a) => a.status !== "cancelled").length})
            </div>
            <div className="space-y-2">
              {appointments
                .filter((a) => a.status !== "cancelled")
                .map((a) => (
                  <button
                    key={a.id}
                    onClick={() => handleSelectPatient(a.patient_id)}
                    className={`w-full text-left p-2.5 rounded-xl border transition ${
                      selectedPatientId === a.patient_id && activeTab === "clinical"
                        ? "border-brand-600 bg-brand-50/60"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-xs font-bold text-slate-900 truncate">{a.patient_name}</span>
                      <div className="flex items-center gap-1 shrink-0">
                        <span
                          className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${
                            a.status === "checked_in"
                              ? "bg-cyan-100 text-cyan-900 border border-cyan-300"
                              : a.status === "confirmed"
                              ? "bg-emerald-100 text-emerald-800"
                              : a.status === "completed"
                              ? "bg-slate-200 text-slate-700"
                              : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {a.status === "checked_in"
                            ? "Na espera"
                            : a.status === "confirmed"
                            ? "Confirmada"
                            : a.status === "completed"
                            ? "Concluída"
                            : "Agendada"}
                        </span>
                        {a.status !== "completed" && (
                          <span
                            role="button"
                            tabIndex={0}
                            title="Cancelar e oferecer vaga à Lista de Espera"
                            onClick={(e) => handleCancelAppointment(e, a)}
                            className="text-slate-400 hover:text-rose-600 p-0.5"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      {new Date(a.starts_at).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} às{" "}
                      {new Date(a.starts_at).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })} •{" "}
                      {a.appointment_type}
                    </div>
                    <div className="text-[10px] text-brand-700 font-medium truncate mt-0.5">{a.doctor_name}</div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1">
                      {(a.status === "scheduled" || a.status === "confirmed") && (
                        <span
                          role="button"
                          tabIndex={0}
                          onClick={(e) => handleCheckInAppointment(e, a)}
                          className="inline-flex items-center gap-1 text-[10px] font-bold text-cyan-900 bg-cyan-50 hover:bg-cyan-100 border border-cyan-300 px-2 py-0.5 rounded-md transition"
                        >
                          ✓ Chegou (Check-in)
                        </span>
                      )}
                      {a.unreviewed_exams_count > 0 && (
                        <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-amber-800 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded">
                          <FileCheck2 className="w-3 h-3" />
                          {a.unreviewed_exams_count} exame(s) novo(s)
                        </span>
                      )}
                    </div>
                  </button>
                ))}
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2.5">
              <div className="flex items-center gap-1.5 text-xs font-bold text-slate-700 uppercase tracking-wider">
                <Users className="w-3.5 h-3.5 text-brand-700" />
                Pacientes ({patients.length})
              </div>
              <button
                onClick={() => setShowNewPatient(true)}
                title="Cadastrar novo paciente"
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-brand-700 hover:bg-brand-50 px-2 py-0.5 rounded-md"
              >
                <UserPlus className="w-3.5 h-3.5" />
                Novo
              </button>
            </div>
            <div className="space-y-1.5">
              {patients.map((p) => (
                <button
                  key={p.id}
                  onClick={() => handleSelectPatient(p.id)}
                  className={`w-full text-left px-3 py-2 rounded-xl border text-xs transition ${
                    selectedPatientId === p.id && activeTab === "clinical"
                      ? "bg-brand-700 text-white border-brand-700 font-semibold"
                      : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="truncate">{p.full_name}</span>
                    {p.documents_count > 0 && (
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded-full ${
                          selectedPatientId === p.id && activeTab === "clinical"
                            ? "bg-white/20 text-white"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {p.documents_count} PDF
                      </span>
                    )}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </aside>

        {/* Center Workspace */}
        <main
          className={`${
            showSimulator ? "lg:col-span-5 xl:col-span-6" : "lg:col-span-9 xl:col-span-10"
          } p-5 overflow-y-auto [overflow-anchor:none]`}
        >
          {activeTab === "clinical" && chart ? (
            <PatientChartView
              chart={chart}
              user={user}
              onRefresh={handleGlobalRefresh}
              compactLayout={showSimulator}
            />
          ) : activeTab === "inbox" ? (
            <HumanInboxPanel
              user={user}
              conversations={inboxConversations}
              refreshTick={refreshTick}
              onRefresh={handleGlobalRefresh}
            />
          ) : activeTab === "automation" ? (
            <FollowUpsPanel
              patients={patients}
              waitlist={waitlist}
              followUps={followUps}
              reminders={reminders}
              onRefresh={handleGlobalRefresh}
            />
          ) : activeTab === "settings" ? (
            <SettingsPanel user={user} doctors={doctors} onRefresh={handleGlobalRefresh} />
          ) : (
            <div className="bg-white rounded-2xl border border-slate-200 p-10 text-center space-y-3 shadow-sm">
              <h3 className="text-base font-bold text-slate-900">
                Bem-vindo(a) ao painel da {context?.clinic_name || user.clinic_name}!
              </h3>
              <p className="text-xs text-slate-600 max-w-md mx-auto">
                Este painel é 100% isolado para a sua clínica. Cadastre seu primeiro paciente ou clique em{" "}
                <strong>Novo nº</strong> no Simulador WhatsApp ao lado para testar o auto-cadastro guiado.
              </p>
              <button
                onClick={() => setShowNewPatient(true)}
                className="inline-flex items-center gap-1.5 bg-brand-700 hover:bg-brand-800 text-white text-xs font-semibold px-4 py-2.5 rounded-xl"
              >
                <UserPlus className="w-4 h-4" />
                Cadastrar 1º Paciente
              </button>
            </div>
          )}
        </main>

        {/* Right Docked WhatsApp Simulator */}
        {showSimulator && (
          <section className="lg:col-span-4 xl:col-span-4 h-[calc(100vh-64px)] sticky top-0">
            <WhatsAppSimulator onDataChanged={handleGlobalRefresh} refreshTick={refreshTick} />
          </section>
        )}
      </div>

      {showNewPatient && (
        <PatientModal
          doctors={user.can_view_all_doctors ? doctors : doctors.filter((d) => d.id === user.id)}
          defaultDoctorId={filterDoctorId || (user.can_prescribe ? user.id : doctors[0]?.id)}
          onClose={() => setShowNewPatient(false)}
          onCreated={(created) => {
            setShowNewPatient(false);
            loadAll(created.id);
            setRefreshTick((t) => t + 1);
          }}
        />
      )}
    </div>
  );
}

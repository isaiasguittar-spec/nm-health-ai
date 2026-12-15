"use client";

import React, { useEffect, useState } from "react";
import {
  Calendar,
  Check,
  CheckCircle2,
  Copy,
  CreditCard,
  Download,
  HardDriveDownload,
  KeyRound,
  PauseCircle,
  Pencil,
  PlayCircle,
  Plus,
  Save,
  ShieldCheck,
  Stethoscope,
} from "lucide-react";
import {
  api,
  AuthUser,
  ClinicBillingSummary,
  DoctorItem,
  DoctorScheduleDay,
  ResetPasswordResult,
  WhatsAppChannelItem,
  withAuthUrl,
} from "@/lib/api";

function formatBrl(value: number): string {
  return value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

interface Props {
  user: AuthUser;
  doctors: DoctorItem[];
  onRefresh: () => void;
}

export default function SettingsPanel({ user, doctors, onRefresh }: Props) {
  const [selectedDoctorId, setSelectedDoctorId] = useState<string>(
    doctors.find((d) => d.id === user.id)?.id || doctors[0]?.id || ""
  );
  const [schedules, setSchedules] = useState<DoctorScheduleDay[]>([]);
  const [channels, setChannels] = useState<WhatsAppChannelItem[]>([]);
  const [teamMembers, setTeamMembers] = useState<DoctorItem[]>(doctors);
  const [billing, setBilling] = useState<ClinicBillingSummary | null>(null);
  const [savingSched, setSavingSched] = useState(false);
  const [addingDoc, setAddingDoc] = useState(false);
  const [resettingId, setResettingId] = useState<string | null>(null);
  const [resetResult, setResetResult] = useState<ResetPasswordResult | null>(null);
  const [copiedReset, setCopiedReset] = useState(false);
  const [confirmBillingUpgrade, setConfirmBillingUpgrade] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Add Doctor / Secretary form state
  const [newMemberRole, setNewMemberRole] = useState<"doctor" | "secretary">("doctor");
  const [newDocName, setNewDocName] = useState("");
  const [newDocCrm, setNewDocCrm] = useState("");
  const [newDocSpec, setNewDocSpec] = useState("Clínica Médica");
  const [newDocEmail, setNewDocEmail] = useState("");
  const [newDocPassword, setNewDocPassword] = useState("");

  // Inline Edit & Deactivate-with-Transfer state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editSpec, setEditSpec] = useState("");
  const [editCrm, setEditCrm] = useState("");
  const [savingMemberId, setSavingMemberId] = useState<string | null>(null);
  const [deactivatingId, setDeactivatingId] = useState<string | null>(null);
  const [transferToId, setTransferToId] = useState<string>("");

  useEffect(() => {
    Promise.all([
      api.getWhatsAppChannels(),
      api.getBillingSummary(),
      user.is_owner ? api.getClinicTeam() : Promise.resolve(doctors),
    ])
      .then(([chs, bill, team]) => {
        setChannels(chs);
        setBilling(bill);
        setTeamMembers(team);
      })
      .catch(() => {});
  }, [user.is_owner, doctors]);

  const handleResetMemberPassword = async (member: DoctorItem, resetMfaOnly = false) => {
    const msg = resetMfaOnly
      ? `Redefinir o MFA (QR Code do autenticador) de ${member.full_name}?`
      : `Gerar uma nova senha temporária para ${member.full_name} (${member.email})?`;
    if (!confirm(msg)) return;
    setResettingId(member.id);
    setFeedback(null);
    try {
      const res = await api.ownerResetMemberPassword(member.id, { reset_mfa: resetMfaOnly });
      if (res.temporary_password) {
        setResetResult(res);
        setCopiedReset(false);
      } else {
        setFeedback(res.message);
      }
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao redefinir acesso");
    } finally {
      setResettingId(null);
    }
  };

  const startEditMember = (member: DoctorItem) => {
    setEditingId(member.id);
    setDeactivatingId(null);
    setEditName(member.full_name);
    setEditEmail(member.email);
    setEditSpec(member.specialty || "");
    setEditCrm(member.crm || "");
  };

  const handleSaveEditMember = async (member: DoctorItem) => {
    setSavingMemberId(member.id);
    setFeedback(null);
    try {
      const updated = await api.ownerUpdateTeamMember(member.id, {
        full_name: editName.trim(),
        email: editEmail.trim().toLowerCase(),
        specialty: editSpec.trim(),
        crm: member.role === "secretary" ? undefined : editCrm.trim(),
      });
      setTeamMembers((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
      setEditingId(null);
      setFeedback(`Dados de ${updated.full_name} atualizados com sucesso.`);
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao atualizar profissional");
    } finally {
      setSavingMemberId(null);
    }
  };

  const startDeactivateMember = (member: DoctorItem) => {
    setEditingId(null);
    if (member.role === "secretary") {
      if (!confirm(`Desativar a secretária ${member.full_name} (${member.email})? Ela perderá o acesso imediatamente.`)) {
        return;
      }
      handleToggleMemberActive(member, false, null);
      return;
    }
    const otherActiveDocs = teamMembers.filter(
      (m) => m.id !== member.id && m.active !== false && (m.role === "owner" || m.role === "doctor")
    );
    setDeactivatingId(member.id);
    setTransferToId(otherActiveDocs[0]?.id || "");
  };

  const handleToggleMemberActive = async (
    member: DoctorItem,
    nextActive: boolean,
    transferDoctorId?: string | null
  ) => {
    setSavingMemberId(member.id);
    setFeedback(null);
    try {
      const updated = await api.ownerUpdateTeamMember(member.id, {
        active: nextActive,
        transfer_patients_to_doctor_id: nextActive ? undefined : transferDoctorId || undefined,
      });
      setTeamMembers((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
      const updatedBilling = await api.getBillingSummary();
      setBilling(updatedBilling);
      setDeactivatingId(null);
      setFeedback(
        nextActive
          ? `${updated.full_name} reativado(a)! Assinatura: ${updatedBilling.active_doctors_count} médico(s) ativo(s) (${formatBrl(
              updatedBilling.monthly_total_brl
            )}/mês).`
          : `${updated.full_name} desativado(a) com sucesso! Acesso revogado e assinatura atualizada para ${updatedBilling.active_doctors_count} médico(s) ativo(s) (${formatBrl(
              updatedBilling.monthly_total_brl
            )}/mês).`
      );
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao alterar status do profissional");
    } finally {
      setSavingMemberId(null);
    }
  };

  const copyResetCredentials = async () => {
    if (!resetResult?.temporary_password) return;
    const url = typeof window !== "undefined" ? `${window.location.origin}/` : "http://localhost:3000/";
    const text = `Novo acesso NM Health AI\nPortal: ${url}\nProfissional: ${resetResult.full_name}\nE-mail: ${resetResult.email}\nSenha temporária: ${resetResult.temporary_password}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedReset(true);
      setTimeout(() => setCopiedReset(false), 2500);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (doctors.length === 0) return;
    const valid = doctors.some((d) => d.id === selectedDoctorId);
    if (!valid) {
      setSelectedDoctorId(doctors[0].id);
      return;
    }
    api.getSchedules(selectedDoctorId).then(setSchedules).catch(() => {});
  }, [selectedDoctorId, doctors]);

  const handleAddDoctor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newMemberRole === "secretary") {
      setAddingDoc(true);
      setFeedback(null);
      try {
        await api.ownerAddSecretary({
          full_name: newDocName,
          email: newDocEmail,
          password: newDocPassword,
          specialty: "Recepção",
        });
        setNewDocName("");
        setNewDocEmail("");
        setNewDocPassword("");
        const team = await api.getClinicTeam();
        setTeamMembers(team);
        setFeedback("Nova secretária cadastrada com sucesso (inclusa no plano, sem custo extra)!");
        onRefresh();
      } catch (err) {
        alert(err instanceof Error ? err.message : "Erro ao adicionar secretária");
      } finally {
        setAddingDoc(false);
      }
      return;
    }

    const needsBillingConfirmation = Boolean(billing && billing.next_doctor_increment_brl > 0);
    if (needsBillingConfirmation && !confirmBillingUpgrade) {
      alert("Marque a caixa de confirmação do acréscimo na assinatura antes de cadastrar o novo médico.");
      return;
    }
    setAddingDoc(true);
    setFeedback(null);
    try {
      await api.addDoctor({
        full_name: newDocName,
        crm: newDocCrm,
        specialty: newDocSpec,
        email: newDocEmail,
        password: newDocPassword,
        confirm_billing_upgrade: needsBillingConfirmation ? confirmBillingUpgrade : true,
      });
      setNewDocName("");
      setNewDocCrm("");
      setNewDocEmail("");
      setNewDocPassword("");
      setConfirmBillingUpgrade(false);
      const [chs, updatedBilling, team] = await Promise.all([
        api.getWhatsAppChannels(),
        api.getBillingSummary(),
        api.getClinicTeam(),
      ]);
      setChannels(chs);
      setBilling(updatedBilling);
      setTeamMembers(team);
      setFeedback(
        `Novo médico cadastrado! Assinatura atualizada automaticamente para ${updatedBilling.active_doctors_count} médico(s) (${formatBrl(
          updatedBilling.monthly_total_brl
        )}/mês).`
      );
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao adicionar médico");
    } finally {
      setAddingDoc(false);
    }
  };

  const updateDay = (weekday: number, field: keyof DoctorScheduleDay, value: string | number | boolean) => {
    setSchedules((prev) => prev.map((d) => (d.weekday === weekday ? { ...d, [field]: value } : d)));
  };

  const handleSaveSchedules = async () => {
    setSavingSched(true);
    setFeedback(null);
    try {
      const updated = await api.updateSchedules(
        schedules.map(({ weekday, start_time, end_time, slot_duration_min, active }) => ({
          weekday,
          start_time,
          end_time,
          slot_duration_min,
          active,
        })),
        selectedDoctorId || undefined
      );
      setSchedules(updated);
      setFeedback("Grade semanal salva! O agendamento automático do WhatsApp já usa os novos horários.");
      onRefresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao salvar horários");
    } finally {
      setSavingSched(false);
    }
  };

  return (
    <div className="space-y-5">
      {feedback && (
        <div className="bg-emerald-50 border border-emerald-200 text-emerald-900 rounded-xl px-4 py-3 text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          <span>{feedback}</span>
        </div>
      )}

      {/* Clinic Medical Team & Subscription (Owner Only) */}
      {user.is_owner ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Stethoscope className="w-5 h-5 text-brand-700" />
              <div>
                <h3 className="text-sm font-bold text-slate-900">Equipe Médica & Assinatura da Clínica</h3>
                <p className="text-xs text-slate-500">
                  Cada médico possui agenda própria, login com MFA e sigilo isolado para seus pacientes.
                </p>
              </div>
            </div>

            {billing && (
              <div className="bg-slate-900 text-white rounded-xl px-3.5 py-2 text-xs flex items-center gap-3 shadow-sm">
                <CreditCard className="w-4 h-4 text-amber-300 shrink-0" />
                <div>
                  <div className="font-bold">
                    Plano {billing.plan_label} • {formatBrl(billing.monthly_total_brl)}/mês
                  </div>
                  <div className="text-[11px] text-slate-300">
                    {billing.active_doctors_count} médico(s) ativo(s) • Secretária inclusa sem custo extra
                  </div>
                </div>
              </div>
            )}
          </div>

          {resetResult && resetResult.temporary_password && (
            <div className="bg-emerald-50 border border-emerald-300 rounded-xl p-3.5 text-xs text-emerald-950 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold flex items-center gap-1.5">
                  <KeyRound className="w-4 h-4 text-emerald-700" />
                  Nova senha temporária gerada para {resetResult.full_name}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={copyResetCredentials}
                    className="inline-flex items-center gap-1 bg-emerald-700 hover:bg-emerald-800 text-white font-semibold px-2.5 py-1 rounded-lg"
                  >
                    {copiedReset ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                    {copiedReset ? "Copiado!" : "Copiar credenciais"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setResetResult(null)}
                    className="text-emerald-900 hover:underline px-1"
                  >
                    Fechar
                  </button>
                </div>
              </div>
              <div className="bg-white border border-emerald-200 rounded-lg p-2.5 flex flex-wrap gap-4 font-mono">
                <span>
                  E-mail: <strong>{resetResult.email}</strong>
                </span>
                <span>
                  Senha temporária: <strong>{resetResult.temporary_password}</strong>
                </span>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {teamMembers.map((doc) => {
              const isActive = doc.active !== false;
              const isSelf = doc.id === user.id;
              const isEditing = editingId === doc.id;
              const isDeactivating = deactivatingId === doc.id;
              const otherActiveDocs = teamMembers.filter(
                (m) => m.id !== doc.id && m.active !== false && (m.role === "owner" || m.role === "doctor")
              );
              return (
                <div
                  key={doc.id}
                  className={`p-3 rounded-xl border text-xs ${
                    isActive ? "border-slate-200 bg-slate-50" : "border-rose-200 bg-rose-50/40 opacity-85"
                  }`}
                >
                  {isEditing ? (
                    <div className="space-y-2">
                      <div className="font-bold text-slate-800 text-[11px] flex items-center justify-between">
                        <span>Editar profissional</span>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="text-slate-500 hover:text-slate-800"
                        >
                          Cancelar
                        </button>
                      </div>
                      <input
                        value={editName}
                        onChange={(e) => setEditName(e.target.value)}
                        placeholder="Nome completo"
                        className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                      />
                      <input
                        type="email"
                        value={editEmail}
                        onChange={(e) => setEditEmail(e.target.value)}
                        placeholder="E-mail de login"
                        className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white font-mono text-[11px]"
                      />
                      <div className="grid grid-cols-2 gap-1.5">
                        <input
                          value={editSpec}
                          onChange={(e) => setEditSpec(e.target.value)}
                          placeholder="Especialidade / Função"
                          className="w-full border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
                        />
                        {doc.role !== "secretary" && (
                          <input
                            value={editCrm}
                            onChange={(e) => setEditCrm(e.target.value)}
                            placeholder="CRM / UF"
                            className="w-full border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
                          />
                        )}
                      </div>
                      <div className="flex justify-end gap-1.5 pt-1">
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="px-2.5 py-1 rounded-md text-slate-600 hover:bg-slate-200 text-[11px]"
                        >
                          Cancelar
                        </button>
                        <button
                          type="button"
                          disabled={savingMemberId === doc.id}
                          onClick={() => handleSaveEditMember(doc)}
                          className="inline-flex items-center gap-1 bg-brand-700 hover:bg-brand-800 text-white font-semibold px-2.5 py-1 rounded-md text-[11px] disabled:opacity-50"
                        >
                          <Save className="w-3 h-3" />
                          {savingMemberId === doc.id ? "Salvando..." : "Salvar"}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-slate-900 truncate">{doc.full_name}</span>
                        <div className="flex items-center gap-1 shrink-0">
                          <span
                            className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                              doc.role === "secretary"
                                ? "bg-amber-100 text-amber-900"
                                : "bg-cyan-100 text-brand-800"
                            }`}
                          >
                            {doc.role === "secretary" ? "Secretária" : doc.crm || doc.role}
                          </span>
                          {!isActive && (
                            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-rose-100 text-rose-800">
                              Desativado
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="text-slate-600 mt-0.5">{doc.specialty || "Clínica Médica"}</div>
                      <div className="text-[11px] font-mono text-slate-500 truncate mt-0.5">{doc.email}</div>

                      {isDeactivating && (
                        <div className="mt-2.5 p-2.5 rounded-lg bg-rose-50 border border-rose-200 space-y-2">
                          <div className="text-[11px] font-bold text-rose-900">
                            Desativar {doc.full_name} e atualizar assinatura
                          </div>
                          {otherActiveDocs.length > 0 ? (
                            <>
                              <label className="block text-[10px] text-rose-900 font-semibold">
                                Transferir pacientes deste médico para:
                              </label>
                              <select
                                value={transferToId}
                                onChange={(e) => setTransferToId(e.target.value)}
                                className="w-full text-[11px] border border-rose-300 rounded-md px-2 py-1 bg-white"
                              >
                                {otherActiveDocs.map((d) => (
                                  <option key={d.id} value={d.id}>
                                    {d.full_name} ({d.crm || d.specialty || "Ativo"})
                                  </option>
                                ))}
                              </select>
                              <div className="flex justify-end gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => setDeactivatingId(null)}
                                  className="px-2 py-1 rounded text-[10px] text-slate-600 hover:bg-slate-200"
                                >
                                  Cancelar
                                </button>
                                <button
                                  type="button"
                                  disabled={savingMemberId === doc.id}
                                  onClick={() => handleToggleMemberActive(doc, false, transferToId)}
                                  className="px-2.5 py-1 rounded text-[10px] font-semibold bg-rose-700 hover:bg-rose-800 text-white disabled:opacity-50"
                                >
                                  {savingMemberId === doc.id ? "Desativando..." : "Confirmar desativação"}
                                </button>
                              </div>
                            </>
                          ) : (
                            <div className="text-[10px] text-rose-800">
                              Cadastre outro médico antes de desativar o único médico ativo da clínica.
                              <button
                                type="button"
                                onClick={() => setDeactivatingId(null)}
                                className="ml-2 underline font-semibold"
                              >
                                Entendi
                              </button>
                            </div>
                          )}
                        </div>
                      )}

                      <div className="mt-2 pt-2 border-t border-slate-200/80 flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          onClick={() => startEditMember(doc)}
                          className="inline-flex items-center gap-1 text-[10px] font-semibold bg-white hover:bg-cyan-50 text-brand-800 border border-cyan-200 px-2 py-1 rounded-md"
                        >
                          <Pencil className="w-3 h-3" />
                          Editar
                        </button>
                        <button
                          type="button"
                          disabled={resettingId === doc.id}
                          onClick={() => handleResetMemberPassword(doc, false)}
                          className="inline-flex items-center gap-1 text-[10px] font-semibold bg-white hover:bg-amber-50 text-amber-900 border border-amber-300 px-2 py-1 rounded-md disabled:opacity-50"
                        >
                          <KeyRound className="w-3 h-3" />
                          Resetar senha
                        </button>
                        <button
                          type="button"
                          disabled={resettingId === doc.id}
                          onClick={() => handleResetMemberPassword(doc, true)}
                          className="inline-flex items-center gap-1 text-[10px] font-semibold bg-white hover:bg-slate-100 text-slate-700 border border-slate-300 px-2 py-1 rounded-md disabled:opacity-50"
                        >
                          <ShieldCheck className="w-3 h-3" />
                          Resetar MFA
                        </button>
                        {!isSelf &&
                          (isActive ? (
                            <button
                              type="button"
                              disabled={savingMemberId === doc.id}
                              onClick={() => startDeactivateMember(doc)}
                              className="inline-flex items-center gap-1 text-[10px] font-semibold bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200 px-2 py-1 rounded-md disabled:opacity-50"
                            >
                              <PauseCircle className="w-3 h-3" />
                              Desativar
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={savingMemberId === doc.id}
                              onClick={() => handleToggleMemberActive(doc, true, null)}
                              className="inline-flex items-center gap-1 text-[10px] font-semibold bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200 px-2 py-1 rounded-md disabled:opacity-50"
                            >
                              <PlayCircle className="w-3 h-3" />
                              Reativar
                            </button>
                          ))}
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>

          {user.can_prescribe && (
            <form onSubmit={handleAddDoctor} autoComplete="off" className="pt-3 border-t border-slate-100 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold text-slate-800">Adicionar Novo Profissional à Clínica</div>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    onClick={() => setNewMemberRole("doctor")}
                    className={`px-2.5 py-1 rounded-lg font-semibold text-[11px] transition ${
                      newMemberRole === "doctor"
                        ? "bg-brand-700 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    Médico / Consultório
                  </button>
                  <button
                    type="button"
                    onClick={() => setNewMemberRole("secretary")}
                    className={`px-2.5 py-1 rounded-lg font-semibold text-[11px] transition ${
                      newMemberRole === "secretary"
                        ? "bg-brand-700 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    Secretária (Grátis)
                  </button>
                </div>
              </div>
              <div className={`grid grid-cols-1 ${newMemberRole === "doctor" ? "sm:grid-cols-3" : "sm:grid-cols-1"} gap-2`}>
                <input
                  name="clinic_new_member_name"
                  autoComplete="off"
                  value={newDocName}
                  onChange={(e) => setNewDocName(e.target.value)}
                  placeholder={newMemberRole === "doctor" ? "Nome (ex: Dr. Paulo Silva)" : "Nome (ex: Marina Recepção)"}
                  className="border border-slate-300 rounded-lg px-2.5 py-2"
                  required
                />
                {newMemberRole === "doctor" && (
                  <>
                    <input
                      name="clinic_new_member_crm"
                      autoComplete="off"
                      value={newDocCrm}
                      onChange={(e) => setNewDocCrm(e.target.value)}
                      placeholder="CRM-SP 112233"
                      className="border border-slate-300 rounded-lg px-2.5 py-2"
                      required
                    />
                    <input
                      name="clinic_new_member_spec"
                      autoComplete="off"
                      value={newDocSpec}
                      onChange={(e) => setNewDocSpec(e.target.value)}
                      placeholder="Especialidade"
                      className="border border-slate-300 rounded-lg px-2.5 py-2"
                      required
                    />
                  </>
                )}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input
                  type="email"
                  name="clinic_new_member_email"
                  autoComplete="off"
                  value={newDocEmail}
                  onChange={(e) => setNewDocEmail(e.target.value)}
                  placeholder="E-mail de login"
                  className="border border-slate-300 rounded-lg px-2.5 py-2"
                  required
                />
                <input
                  type="password"
                  name="clinic_new_member_password"
                  autoComplete="new-password"
                  minLength={6}
                  value={newDocPassword}
                  onChange={(e) => setNewDocPassword(e.target.value)}
                  placeholder="Senha inicial (6+ chars)"
                  className="border border-slate-300 rounded-lg px-2.5 py-2"
                  required
                />
              </div>

              {newMemberRole === "secretary" && (
                <div className="bg-emerald-50 border border-emerald-200 rounded-xl px-3 py-2 text-[11px] text-emerald-900">
                  <strong>Sem custo adicional:</strong> contas de secretária/recepção são inclusas no seu plano sem
                  alterar a mensalidade.
                </div>
              )}

              {newMemberRole === "doctor" && billing && billing.next_doctor_increment_brl > 0 && (
                <div className="bg-amber-50 border border-amber-300 rounded-xl p-3 space-y-2 text-amber-950">
                  <div className="font-bold text-xs">
                    Acréscimo automático por médico adicional (Plano {billing.plan_label}):
                  </div>
                  <p className="text-[11px] leading-relaxed">
                    Ao adicionar este profissional, sua clínica passará de{" "}
                    <strong>{billing.active_doctors_count}</strong> para{" "}
                    <strong>{billing.active_doctors_count + 1} médicos ativos</strong>, acrescentando{" "}
                    <strong>+{formatBrl(billing.next_doctor_increment_brl)}/mês</strong> (nova mensalidade:{" "}
                    <strong>{formatBrl(billing.next_monthly_total_brl)}/mês</strong>).
                  </p>
                  <label className="flex items-start gap-2 cursor-pointer text-[11px] font-semibold">
                    <input
                      type="checkbox"
                      checked={confirmBillingUpgrade}
                      onChange={(e) => setConfirmBillingUpgrade(e.target.checked)}
                      className="mt-0.5 rounded border-amber-400 text-brand-700 focus:ring-brand-600"
                    />
                    <span>
                      Estou ciente e autorizo o acréscimo automático de +{formatBrl(billing.next_doctor_increment_brl)}
                      /mês na assinatura da clínica (registrado em auditoria).
                    </span>
                  </label>
                </div>
              )}

              {newMemberRole === "doctor" && billing && billing.next_doctor_increment_brl === 0 && (
                <div className="bg-emerald-50 border border-emerald-200 rounded-xl px-3 py-2 text-[11px] text-emerald-900">
                  <strong>Sem custo adicional:</strong> este novo médico ainda está incluso no seu pacote{" "}
                  <strong>{billing.plan_label}</strong> (até {billing.included_doctors} médicos por{" "}
                  {formatBrl(billing.monthly_total_brl)}/mês).
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={
                    addingDoc ||
                    (newMemberRole === "doctor" &&
                      Boolean(billing && billing.next_doctor_increment_brl > 0 && !confirmBillingUpgrade))
                  }
                  className="inline-flex items-center gap-1.5 bg-brand-700 hover:bg-brand-800 text-white font-semibold px-3.5 py-2 rounded-lg disabled:opacity-50"
                >
                  <Plus className="w-3.5 h-3.5" />
                  {addingDoc
                    ? "Cadastrando..."
                    : newMemberRole === "secretary"
                    ? "Adicionar Secretária (Grátis)"
                    : billing && billing.next_doctor_increment_brl > 0
                    ? `Confirmar e Adicionar (+${formatBrl(billing.next_doctor_increment_brl)}/mês)`
                    : "Adicionar Médico"}
                </button>
              </div>
            </form>
          )}
        </div>
      ) : (
        <div className="bg-amber-50 border border-amber-200 text-amber-950 rounded-2xl p-4 text-xs">
          <strong>Gestão da Equipe restrita ao Diretor:</strong> você pode configurar abaixo{" "}
          {user.role === "doctor"
            ? "a sua própria grade semanal de horários."
            : "a grade de horários dos médicos da clínica."}
        </div>
      )}

      {/* Doctor Weekly Schedule */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2">
            <Calendar className="w-5 h-5 text-brand-700" />
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                {user.role === "doctor" ? `Minha Grade de Horários (${user.full_name})` : "Grade de Horários da Agenda"}
              </h3>
              <p className="text-xs text-slate-500">
                Define os horários livres oferecidos automaticamente no WhatsApp.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {user.can_view_all_doctors && (
              <select
                value={selectedDoctorId}
                onChange={(e) => setSelectedDoctorId(e.target.value)}
                className="text-xs border border-slate-300 rounded-lg px-2.5 py-2 bg-white font-medium"
              >
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
              </select>
            )}
            <button
              onClick={handleSaveSchedules}
              disabled={savingSched}
              className="inline-flex items-center gap-1.5 text-xs font-semibold bg-brand-700 hover:bg-brand-800 text-white px-3.5 py-2 rounded-lg disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              {savingSched ? "Salvando..." : "Salvar Grade"}
            </button>
          </div>
        </div>

        <div className="space-y-2">
          {schedules.map((day) => (
            <div
              key={day.weekday}
              className="grid grid-cols-12 items-center gap-2 p-2.5 rounded-xl border border-slate-200 bg-slate-50 text-xs"
            >
              <label className="col-span-4 flex items-center gap-2 font-medium text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={day.active}
                  onChange={(e) => updateDay(day.weekday, "active", e.target.checked)}
                  className="rounded border-slate-300"
                />
                {day.weekday_label}
              </label>
              <input
                type="time"
                disabled={!day.active}
                value={day.start_time}
                onChange={(e) => updateDay(day.weekday, "start_time", e.target.value)}
                className="col-span-3 border border-slate-300 rounded-lg px-2 py-1 bg-white disabled:opacity-40"
              />
              <input
                type="time"
                disabled={!day.active}
                value={day.end_time}
                onChange={(e) => updateDay(day.weekday, "end_time", e.target.value)}
                className="col-span-3 border border-slate-300 rounded-lg px-2 py-1 bg-white disabled:opacity-40"
              />
              <select
                disabled={!day.active}
                value={day.slot_duration_min}
                onChange={(e) => updateDay(day.weekday, "slot_duration_min", Number(e.target.value))}
                className="col-span-2 border border-slate-300 rounded-lg px-1.5 py-1 bg-white disabled:opacity-40"
              >
                <option value={20}>20m</option>
                <option value={30}>30m</option>
                <option value={45}>45m</option>
                <option value={60}>60m</option>
              </select>
            </div>
          ))}
        </div>
      </div>

      {/* Backup & LGPD Portability Card (Clinic Director Only) */}
      {user.is_owner && (
        <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3 max-w-2xl">
            <div className="p-2.5 rounded-xl bg-cyan-50 border border-cyan-200 text-brand-700 shrink-0">
              <HardDriveDownload className="w-5 h-5" />
            </div>
            <div className="text-xs space-y-1">
              <h3 className="text-sm font-bold text-slate-900">Backup & Portabilidade da Clínica (CFM / LGPD)</h3>
              <p className="text-slate-600 leading-relaxed">
                Seus dados já contam com <strong>backup automático diário</strong> (banco de dados + exames) gerenciado
                pela Network Machine. Além disso, os prontuários são 100% da clínica: baixe abaixo o pacote completo em{" "}
                <code>.ZIP</code> (organizado por paciente com <strong>Prontuário em PDF</strong> +{" "}
                <strong>exames originais</strong>) para arquivar no seu Google Drive ou HD externo sempre que quiser.
              </p>
            </div>
          </div>
          <a
            href={withAuthUrl("/api/clinic/backup-zip")}
            download
            className="inline-flex items-center gap-2 bg-[#0B415D] hover:bg-[#083248] text-white text-xs font-bold px-4 py-2.5 rounded-xl shadow-sm transition shrink-0"
          >
            <Download className="w-4 h-4" />
            Baixar Backup Completo (.ZIP)
          </a>
        </div>
      )}

      {/* Simple Managed Status Card (Technical Keys/Webhooks/Templates moved to /admin) */}
      <div className="bg-emerald-50/70 border border-emerald-200 rounded-2xl p-4 text-xs text-emerald-950 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <ShieldCheck className="w-5 h-5 text-emerald-700 shrink-0 mt-0.5" />
          <div>
            <div className="font-bold">WhatsApp Oficial & Automação IA gerenciados pela Network Machine</div>
            <p className="text-emerald-900/90 mt-0.5">
              {channels.length > 0
                ? `Número(s) ativo(s): ${channels.map((c) => c.display_phone).join(" • ")}. `
                : ""}
              Precisa alterar o número oficial de WhatsApp ou cadastrar uma recepcionista? Fale com o suporte Network
              Machine.
            </p>
          </div>
        </div>
        <span className="text-[11px] font-bold bg-emerald-700 text-white px-2.5 py-1 rounded-full">
          Serviço Ativo
        </span>
      </div>
    </div>
  );
}

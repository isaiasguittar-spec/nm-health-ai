"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  BookOpen,
  Building2,
  CalendarCheck,
  Check,
  CheckCircle2,
  Copy,
  Cpu,
  DollarSign,
  KeyRound,
  Lock,
  LogOut,
  MessageSquare,
  PauseCircle,
  Pencil,
  PlayCircle,
  Plus,
  RefreshCw,
  Save,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Stethoscope,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import {
  AdminAuditLogItem,
  AdminClinicSummary,
  AdminTeamMember,
  api,
  AuthUser,
  getStoredAdminToken,
  IntegrationSettings,
  LoginChallenge,
  setStoredAdminToken,
} from "@/lib/api";
import MfaSetupBox from "@/components/MfaSetupBox";
import PwaInstallButton from "@/components/PwaInstallButton";
import SuperAdminsPanel from "@/components/SuperAdminsPanel";

const PLAN_LABELS: Record<string, { label: string; price: string; badge: string }> = {
  essential: { label: "Essential", price: "R$ 99/médico", badge: "bg-slate-100 text-slate-700 border-slate-200" },
  professional: {
    label: "Professional",
    price: "R$ 199/médico",
    badge: "bg-sky-50 text-sky-800 border-sky-200",
  },
  premium: { label: "Premium", price: "R$ 399/médico", badge: "bg-violet-50 text-violet-800 border-violet-200" },
  clinica: {
    label: "Clínica",
    price: "R$ 699 (até 4) + R$ 149/extra",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
};

function formatBrl(value: number): string {
  return value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

export default function SuperAdminPage() {
  const [authReady, setAuthReady] = useState(false);
  const [adminUser, setAdminUser] = useState<AuthUser | null>(null);
  const [activeTab, setActiveTab] = useState<"clinics" | "infra" | "audit" | "admins">("clinics");

  // Platform LGPD Audit Logs state
  const [auditLogs, setAuditLogs] = useState<AdminAuditLogItem[]>([]);
  const [auditClinicFilter, setAuditClinicFilter] = useState<string>("");
  const [loadingAudit, setLoadingAudit] = useState(false);

  // Login + MFA state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<LoginChallenge | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authLoading, setAuthLoading] = useState(false);

  // Clinics dashboard state
  const [clinics, setClinics] = useState<AdminClinicSummary[]>([]);
  const [loadingClinics, setLoadingClinics] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [updatingClinicId, setUpdatingClinicId] = useState<string | null>(null);

  // Create new client clinic form state
  const [clinicName, setClinicName] = useState("");
  const [specialtyFocus, setSpecialtyFocus] = useState("Cardiologia e Clínica Médica");
  const [planTier, setPlanTier] = useState("professional");
  const [whatsappDisplay, setWhatsappDisplay] = useState("+55 11 95555-1000");
  const [ownerName, setOwnerName] = useState("");
  const [ownerCrm, setOwnerCrm] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [ownerPassword, setOwnerPassword] = useState("");
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Add Team Member Modal state (Super Admin adds doctor or secretary to an existing clinic)
  const [teamModalClinic, setTeamModalClinic] = useState<AdminClinicSummary | null>(null);
  const [teamMembers, setTeamMembers] = useState<AdminTeamMember[]>([]);
  const [loadingTeam, setLoadingTeam] = useState(false);
  const [memberRole, setMemberRole] = useState<"doctor" | "secretary">("doctor");
  const [memberName, setMemberName] = useState("");
  const [memberCrm, setMemberCrm] = useState("");
  const [memberSpecialty, setMemberSpecialty] = useState("Clínica Médica");
  const [memberEmail, setMemberEmail] = useState("");
  const [memberPassword, setMemberPassword] = useState("");
  const [memberPhoneId, setMemberPhoneId] = useState("");
  const [addingMember, setAddingMember] = useState(false);
  const [resettingUserId, setResettingUserId] = useState<string | null>(null);
  const [teamError, setTeamError] = useState<string | null>(null);
  // Inline Edit & Deactivate-with-Transfer state for Clinic Team Modal
  const [editingMemberId, setEditingMemberId] = useState<string | null>(null);
  const [editMemberName, setEditMemberName] = useState("");
  const [editMemberEmail, setEditMemberEmail] = useState("");
  const [editMemberSpec, setEditMemberSpec] = useState("");
  const [editMemberCrm, setEditMemberCrm] = useState("");
  const [savingMemberId, setSavingMemberId] = useState<string | null>(null);
  const [deactivatingMemberId, setDeactivatingMemberId] = useState<string | null>(null);
  const [transferToDoctorId, setTransferToDoctorId] = useState<string>("");

  // Per-Clinic Official WhatsApp Cloud API Modal state
  const [waModalClinic, setWaModalClinic] = useState<AdminClinicSummary | null>(null);
  const [waClinicDisplay, setWaClinicDisplay] = useState("");
  const [waClinicPhoneId, setWaClinicPhoneId] = useState("");
  const [waClinicToken, setWaClinicToken] = useState("");
  const [waClinicClearToken, setWaClinicClearToken] = useState(false);
  const [savingWaClinic, setSavingWaClinic] = useState(false);
  const [waModalError, setWaModalError] = useState<string | null>(null);

  // Copyable onboarding credentials card after creation (clinic or team member)
  const [createdCredentials, setCreatedCredentials] = useState<{
    title: string;
    clinicName: string;
    userName: string;
    userEmail: string;
    initialPassword: string;
    extraInfo: string;
  } | null>(null);
  const [copiedCreds, setCopiedCreds] = useState(false);

  // Platform Infrastructure (AI + Meta WhatsApp Cloud API) state
  const [infraSettings, setInfraSettings] = useState<IntegrationSettings | null>(null);
  const [aiProvider, setAiProvider] = useState("heuristic");
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [geminiKey, setGeminiKey] = useState("");
  const [waMode, setWaMode] = useState("simulator");
  const [metaPhoneId, setMetaPhoneId] = useState("");
  const [metaToken, setMetaToken] = useState("");
  const [metaSecret, setMetaSecret] = useState("");
  const [savingInfra, setSavingInfra] = useState(false);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4500);
  };

  const loadClinics = useCallback(async () => {
    setLoadingClinics(true);
    try {
      const list = await api.adminListClinics();
      setClinics(list);
    } catch (err) {
      const status = (err as Error & { status?: number })?.status;
      if (status === 401 || status === 403) {
        setStoredAdminToken(null);
        setAdminUser(null);
      } else {
        showToast(err instanceof Error ? err.message : "Erro ao carregar clínicas.");
      }
    } finally {
      setLoadingClinics(false);
    }
  }, []);

  const loadInfra = useCallback(async () => {
    try {
      const ints = await api.adminGetIntegrationSettings();
      setInfraSettings(ints);
      setAiProvider(ints.ai_provider);
      setGeminiModel(ints.gemini_model);
      setWaMode(ints.whatsapp_mode);
      setMetaPhoneId(ints.meta_phone_number_id);
    } catch {
      // ignore if unauthenticated
    }
  }, []);

  const loadAuditLogs = useCallback(async (clinicFilter?: string) => {
    setLoadingAudit(true);
    try {
      const logs = await api.adminListAuditLogs(clinicFilter || undefined, 60);
      setAuditLogs(logs);
    } catch {
      // ignore
    } finally {
      setLoadingAudit(false);
    }
  }, []);

  useEffect(() => {
    const token = getStoredAdminToken();
    if (!token) {
      setAuthReady(true);
      return;
    }
    api
      .adminGetMe()
      .then((me) => {
        if (me.is_super_admin) {
          setAdminUser(me);
        } else {
          setStoredAdminToken(null);
        }
      })
      .catch(() => setStoredAdminToken(null))
      .finally(() => setAuthReady(true));
  }, []);

  useEffect(() => {
    if (adminUser) {
      loadClinics();
      loadInfra();
      loadAuditLogs(auditClinicFilter);
    }
  }, [adminUser, loadClinics, loadInfra, loadAuditLogs, auditClinicFilter]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthLoading(true);
    try {
      const chal = await api.login(email, password);
      if (chal.role !== "super_admin") {
        setAuthError("Esta conta pertence a uma clínica, não ao Super Admin. Acesse o Portal das Clínicas em /.");
        return;
      }
      setChallenge(chal);
      setTotpCode("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Credenciais inválidas.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleVerifyMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!challenge) return;
    setAuthError(null);
    setAuthLoading(true);
    try {
      const res = await api.verifyMfa(challenge.mfa_challenge_token, totpCode);
      if (!res.user.is_super_admin) {
        setAuthError("Acesso restrito ao perfil Super Admin da plataforma Network Machine.");
        return;
      }
      setStoredAdminToken(res.access_token);
      setAdminUser(res.user);
      setChallenge(null);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Código MFA inválido.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = () => {
    setStoredAdminToken(null);
    setAdminUser(null);
    setClinics([]);
    setCreatedCredentials(null);
    setChallenge(null);
  };

  const handleCreateClinic = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setCreating(true);
    try {
      const created = await api.adminCreateClinic({
        clinic_name: clinicName,
        specialty_focus: specialtyFocus,
        plan_tier: planTier,
        whatsapp_phone_display: whatsappDisplay,
        owner_full_name: ownerName,
        owner_email: ownerEmail,
        owner_password: ownerPassword,
        owner_specialty: specialtyFocus,
        owner_crm: ownerCrm,
      });
      setCreatedCredentials({
        title: `Nova Clínica Pronta para Entrega: ${created.name}`,
        clinicName: created.name,
        userName: ownerName.trim(),
        userEmail: ownerEmail.trim().toLowerCase(),
        initialPassword: ownerPassword,
        extraInfo: `WhatsApp ID: ${created.whatsapp_phone_number_id || "—"} • Plano: ${created.plan_label}`,
      });
      setClinicName("");
      setOwnerName("");
      setOwnerCrm("");
      setOwnerEmail("");
      setOwnerPassword("");
      setShowCreateForm(false);
      await loadClinics();
      showToast(`Clínica "${created.name}" criada com painel 100% isolado!`);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Erro ao criar nova clínica cliente.");
    } finally {
      setCreating(false);
    }
  };

  const openTeamModal = async (clinic: AdminClinicSummary) => {
    setTeamModalClinic(clinic);
    setTeamError(null);
    setMemberRole("doctor");
    setMemberName("");
    setMemberCrm("");
    setMemberSpecialty(clinic.specialty_focus || "Clínica Médica");
    setMemberEmail("");
    setMemberPassword("");
    setMemberPhoneId("");
    setLoadingTeam(true);
    try {
      const list = await api.adminListClinicTeam(clinic.id);
      setTeamMembers(list);
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Erro ao carregar equipe da clínica.");
    } finally {
      setLoadingTeam(false);
    }
  };

  const handleAddTeamMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!teamModalClinic) return;
    setTeamError(null);
    setAddingMember(true);
    try {
      const res = await api.adminAddClinicTeamMember(teamModalClinic.id, {
        role: memberRole,
        full_name: memberName,
        email: memberEmail,
        password: memberPassword,
        specialty: memberRole === "doctor" ? memberSpecialty : "Recepção",
        crm: memberRole === "doctor" ? memberCrm : undefined,
        dedicated_whatsapp_phone_number_id: memberRole === "doctor" && memberPhoneId ? memberPhoneId : undefined,
      });
      if (res.clinic_summary) {
        setClinics((prev) => prev.map((c) => (c.id === res.clinic_summary!.id ? res.clinic_summary! : c)));
        setTeamModalClinic(res.clinic_summary);
      }
      setTeamMembers((prev) => [...prev, res]);
      setCreatedCredentials({
        title: `Novo Acesso Criado em ${teamModalClinic.name}`,
        clinicName: teamModalClinic.name,
        userName: res.full_name,
        userEmail: res.email,
        initialPassword: memberPassword,
        extraInfo:
          memberRole === "doctor"
            ? `Perfil: Médico (${res.crm || ""}) • Nova mensalidade: ${formatBrl(
                res.clinic_summary?.monthly_total_brl || teamModalClinic.monthly_total_brl
              )}/mês`
            : "Perfil: Secretária / Recepção (inclusa sem custo extra)",
      });
      setMemberName("");
      setMemberCrm("");
      setMemberEmail("");
      setMemberPassword("");
      setMemberPhoneId("");
      showToast(
        memberRole === "doctor"
          ? `Novo médico adicionado em "${teamModalClinic.name}"! Mensalidade atualizada para ${formatBrl(
              res.clinic_summary?.monthly_total_brl || 0
            )}/mês.`
          : `Secretária adicionada em "${teamModalClinic.name}" (sem custo extra).`
      );
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Erro ao cadastrar profissional.");
    } finally {
      setAddingMember(false);
    }
  };

  const handleAdminResetUser = async (member: AdminTeamMember, resetMfaOnly = false) => {
    if (!teamModalClinic) return;
    const msg = resetMfaOnly
      ? `Redefinir o MFA (autenticador) de ${member.full_name}?`
      : `Gerar uma nova senha temporária para ${member.full_name} (${member.email})?`;
    if (!confirm(msg)) return;
    setResettingUserId(member.id);
    setTeamError(null);
    try {
      const res = await api.adminResetTeamPassword(teamModalClinic.id, member.id, {
        reset_mfa: resetMfaOnly,
      });
      if (res.temporary_password) {
        setCreatedCredentials({
          title: `Nova Senha Temporária — ${teamModalClinic.name}`,
          clinicName: teamModalClinic.name,
          userName: res.full_name,
          userEmail: res.email,
          initialPassword: res.temporary_password,
          extraInfo: `Perfil: ${res.role === "owner" ? "Diretor" : res.role === "doctor" ? "Médico" : "Secretária"} • Senha redefinida pelo Super Admin`,
        });
        setTeamModalClinic(null);
      }
      showToast(res.message);
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Erro ao redefinir acesso.");
    } finally {
      setResettingUserId(null);
    }
  };

  const startEditTeamMember = (member: AdminTeamMember) => {
    setEditingMemberId(member.id);
    setDeactivatingMemberId(null);
    setEditMemberName(member.full_name);
    setEditMemberEmail(member.email);
    setEditMemberSpec(member.specialty || "");
    setEditMemberCrm(member.crm || "");
    setTeamError(null);
  };

  const handleSaveEditTeamMember = async (member: AdminTeamMember) => {
    if (!teamModalClinic) return;
    setSavingMemberId(member.id);
    setTeamError(null);
    try {
      const updated = await api.adminUpdateClinicTeamMember(teamModalClinic.id, member.id, {
        full_name: editMemberName.trim(),
        email: editMemberEmail.trim().toLowerCase(),
        specialty: editMemberSpec.trim(),
        crm: member.role === "secretary" ? undefined : editMemberCrm.trim(),
      });
      setTeamMembers((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
      if (updated.clinic_summary) {
        setClinics((prev) => prev.map((c) => (c.id === updated.clinic_summary!.id ? updated.clinic_summary! : c)));
        setTeamModalClinic(updated.clinic_summary);
      }
      setEditingMemberId(null);
      showToast(`Dados de ${updated.full_name} atualizados com sucesso.`);
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Erro ao atualizar dados do profissional.");
    } finally {
      setSavingMemberId(null);
    }
  };

  const startDeactivateTeamMember = (member: AdminTeamMember) => {
    if (!teamModalClinic) return;
    setEditingMemberId(null);
    setTeamError(null);
    if (member.role === "secretary") {
      if (!confirm(`Desativar a secretária ${member.full_name} (${member.email})? Ela perderá o acesso imediatamente.`)) {
        return;
      }
      handleConfirmToggleMemberActive(member, false, null);
      return;
    }
    const otherActiveDocs = teamMembers.filter(
      (m) => m.id !== member.id && m.active && (m.role === "owner" || m.role === "doctor")
    );
    setDeactivatingMemberId(member.id);
    setTransferToDoctorId(otherActiveDocs[0]?.id || "");
  };

  const handleConfirmToggleMemberActive = async (
    member: AdminTeamMember,
    nextActive: boolean,
    transferDoctorId?: string | null
  ) => {
    if (!teamModalClinic) return;
    setSavingMemberId(member.id);
    setTeamError(null);
    try {
      const updated = await api.adminUpdateClinicTeamMember(teamModalClinic.id, member.id, {
        active: nextActive,
        transfer_patients_to_doctor_id: nextActive ? undefined : transferDoctorId || undefined,
      });
      setTeamMembers((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
      if (updated.clinic_summary) {
        setClinics((prev) => prev.map((c) => (c.id === updated.clinic_summary!.id ? updated.clinic_summary! : c)));
        setTeamModalClinic(updated.clinic_summary);
      }
      setDeactivatingMemberId(null);
      showToast(
        nextActive
          ? `${updated.full_name} reativado(a) com sucesso! Mensalidade: ${formatBrl(
              updated.clinic_summary?.monthly_total_brl || 0
            )}/mês.`
          : `${updated.full_name} desativado(a)! Acesso revogado e mensalidade recalculada para ${formatBrl(
              updated.clinic_summary?.monthly_total_brl || 0
            )}/mês.`
      );
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Erro ao alterar status do profissional.");
    } finally {
      setSavingMemberId(null);
    }
  };

  const handleToggleActive = async (clinic: AdminClinicSummary) => {
    setUpdatingClinicId(clinic.id);
    try {
      const updated = await api.adminUpdateClinic(clinic.id, { active: !clinic.active });
      setClinics((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      showToast(
        updated.active
          ? `Clínica "${updated.name}" reativada com sucesso.`
          : `Acesso da clínica "${updated.name}" suspenso (login e API bloqueados).`
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erro ao alterar status da clínica.");
    } finally {
      setUpdatingClinicId(null);
    }
  };

  const handleChangePlan = async (clinic: AdminClinicSummary, newPlan: string) => {
    setUpdatingClinicId(clinic.id);
    try {
      const updated = await api.adminUpdateClinic(clinic.id, { plan_tier: newPlan });
      setClinics((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      showToast(
        `Plano de "${updated.name}" atualizado para ${PLAN_LABELS[newPlan]?.label || newPlan} (${formatBrl(
          updated.monthly_total_brl
        )}/mês).`
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erro ao alterar plano.");
    } finally {
      setUpdatingClinicId(null);
    }
  };

  const openWaModal = (clinic: AdminClinicSummary) => {
    setWaModalClinic(clinic);
    setWaClinicDisplay(clinic.whatsapp_phone_display || "");
    const rawId = clinic.whatsapp_phone_number_id || "";
    setWaClinicPhoneId(rawId.startsWith("waba-") || rawId.startsWith("demo-") ? "" : rawId);
    setWaClinicToken("");
    setWaClinicClearToken(false);
    setWaModalError(null);
  };

  const handleSaveClinicWhatsApp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!waModalClinic) return;
    setSavingWaClinic(true);
    setWaModalError(null);
    try {
      const updated = await api.adminUpdateClinic(waModalClinic.id, {
        whatsapp_phone_display: waClinicDisplay.trim() || undefined,
        whatsapp_phone_number_id: waClinicPhoneId.trim() || undefined,
        whatsapp_access_token: waClinicToken.trim() || undefined,
        clear_whatsapp_access_token: waClinicClearToken,
      });
      setClinics((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setWaModalClinic(null);
      showToast(`Canal WhatsApp oficial de "${updated.name}" salvo com sucesso!`);
    } catch (err) {
      setWaModalError(err instanceof Error ? err.message : "Erro ao salvar canal WhatsApp da clínica.");
    } finally {
      setSavingWaClinic(false);
    }
  };

  const handleSaveInfra = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingInfra(true);
    try {
      const updated = await api.adminUpdateIntegrationSettings({
        ai_provider: aiProvider,
        gemini_model: geminiModel,
        gemini_api_key: geminiKey || undefined,
        whatsapp_mode: waMode,
        meta_phone_number_id: metaPhoneId || undefined,
        meta_access_token: metaToken || undefined,
        meta_app_secret: metaSecret || undefined,
      });
      setInfraSettings(updated);
      setGeminiKey("");
      setMetaToken("");
      setMetaSecret("");
      showToast("Configurações globais de IA e Meta Cloud API salvas com sucesso (chaves mantidas em sigilo).");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erro ao salvar infraestrutura.");
    } finally {
      setSavingInfra(false);
    }
  };

  const copyOnboardingText = async () => {
    if (!createdCredentials) return;
    const portalUrl = typeof window !== "undefined" ? `${window.location.origin}/` : "http://localhost:3000/";
    const text = [
      `${createdCredentials.title}`,
      `Portal das Clínicas: ${portalUrl}`,
      `Profissional: ${createdCredentials.userName}`,
      `E-mail de Login: ${createdCredentials.userEmail}`,
      `Senha Inicial: ${createdCredentials.initialPassword}`,
      `${createdCredentials.extraInfo}`,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopiedCreds(true);
      setTimeout(() => setCopiedCreds(false), 2500);
    } catch {
      showToast("Não foi possível copiar automaticamente.");
    }
  };

  if (!authReady) {
    return (
      <div className="min-h-screen bg-slate-950 flex items-center justify-center text-slate-300 text-sm">
        Validando sessão Super Admin...
      </div>
    );
  }

  // LOGIN SCREEN FOR SUPER ADMIN
  if (!adminUser) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-brand-950 flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl overflow-hidden border border-slate-800/30">
          <div className="bg-[#0B415D] text-white px-6 py-5 border-b border-amber-400/40">
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/brand/logo-full.png" alt="NM Health AI" className="h-8 w-auto object-contain" />
                <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-amber-400/20 text-amber-200 border border-amber-300/40">
                  Super Admin
                </span>
              </div>
              <p className="text-[11px] text-cyan-100/90">
                Network Machine • Gestão Comercial & Infraestrutura SaaS (Zero Dados Clínicos)
              </p>
            </div>
          </div>

          <div className="p-6 space-y-5">
            {!challenge ? (
              <>
                <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs text-amber-950">
                  <strong>Área Restrita do Fornecedor (SaaS):</strong> cadastre clínicas clientes, adicione médicos,
                  gerencie planos e configure chaves globais de IA/WhatsApp. Prontuários de pacientes são bloqueados
                  neste perfil (LGPD).
                </div>

                {authError && (
                  <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                    {authError}
                  </div>
                )}

                <form onSubmit={handleLogin} className="space-y-3.5">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">E-mail Super Admin</label>
                    <input
                      type="email"
                      autoComplete="email"
                      placeholder="admin@networkmachine.example"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-slate-900"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Senha</label>
                    <input
                      type="password"
                      autoComplete="current-password"
                      placeholder="Digite sua senha"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-slate-900"
                      required
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={authLoading}
                    className="w-full bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold py-2.5 rounded-xl shadow-sm transition flex items-center justify-center gap-2 disabled:opacity-50"
                  >
                    <Lock className="w-4 h-4 text-amber-300" />
                    {authLoading ? "Verificando..." : "Continuar para MFA"}
                  </button>
                </form>

                <div className="pt-2 border-t border-slate-100 text-center">
                  <Link
                    href="/"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-brand-700 hover:text-brand-900"
                  >
                    <ArrowLeft className="w-3.5 h-3.5" />
                    Voltar para o Portal das Clínicas (/)
                  </Link>
                </div>
              </>
            ) : (
              <>
                <div className="flex items-start gap-3 bg-amber-50 border border-amber-200 rounded-xl p-3.5">
                  <KeyRound className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
                  <div className="text-xs text-amber-950 w-full">
                    <div className="font-bold">MFA Obrigatório — Super Admin</div>
                    <p className="mt-0.5">
                      Operador: <strong>{challenge.user_name}</strong>
                    </p>
                    <MfaSetupBox challenge={challenge} variant="admin" onFillDevCode={(code) => setTotpCode(code)} />
                  </div>
                </div>

                {authError && (
                  <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                    {authError}
                  </div>
                )}

                <form onSubmit={handleVerifyMfa} className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Código do autenticador (6 dígitos)
                    </label>
                    <input
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      maxLength={6}
                      placeholder="000000"
                      value={totpCode}
                      onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ""))}
                      className="w-full text-center tracking-[0.4em] font-mono text-lg border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-slate-900"
                      required
                    />
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setChallenge(null)}
                      className="px-4 py-2.5 text-xs font-medium text-slate-600 bg-slate-100 hover:bg-slate-200 rounded-xl"
                    >
                      Voltar
                    </button>
                    <button
                      type="submit"
                      disabled={authLoading || totpCode.length < 6}
                      className="flex-1 bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold py-2.5 rounded-xl shadow-sm transition flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <ShieldCheck className="w-4 h-4 text-emerald-400" />
                      {authLoading ? "Validando..." : "Acessar Painel Gestor"}
                    </button>
                  </div>
                </form>
              </>
            )}
          </div>
        </div>
      </div>
    );
  }

  // AUTHENTICATED SUPER ADMIN DASHBOARD
  const totalClinics = clinics.length;
  const activeClinics = clinics.filter((c) => c.active).length;
  const totalDoctors = clinics.reduce((sum, c) => sum + c.doctors_count, 0);
  const totalPatients = clinics.reduce((sum, c) => sum + c.patients_count, 0);
  const totalAppointments = clinics.reduce((sum, c) => sum + c.appointments_count, 0);
  const activeMrrBrl = clinics
    .filter((c) => c.active)
    .reduce((sum, c) => sum + (c.monthly_total_brl || 0), 0);

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      {/* Top Bar */}
      <header className="bg-[#0B415D] text-white border-b border-amber-400/30 sticky top-0 z-20 shadow">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/logo-full.png" alt="NM Health AI" className="h-8 w-auto object-contain" />
            <div className="border-l border-cyan-300/25 pl-3">
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-amber-400/20 text-amber-200 border border-amber-300/40">
                  Painel Gestor • Super Admin MFA
                </span>
              </div>
              <p className="text-[11px] text-cyan-100/90 mt-0.5">
                {adminUser.full_name} ({adminUser.email})
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("clinics")}
              className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-2 rounded-lg transition ${
                activeTab === "clinics" ? "bg-white text-slate-900" : "bg-slate-800 text-slate-200 hover:bg-slate-700"
              }`}
            >
              <Building2 className="w-3.5 h-3.5" />
              Clínicas & Faturamento
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("infra")}
              className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-2 rounded-lg transition ${
                activeTab === "infra" ? "bg-white text-slate-900" : "bg-slate-800 text-slate-200 hover:bg-slate-700"
              }`}
            >
              <Cpu className="w-3.5 h-3.5" />
              Infraestrutura (IA & Meta)
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab("audit");
                loadAuditLogs(auditClinicFilter);
              }}
              className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-2 rounded-lg transition ${
                activeTab === "audit" ? "bg-white text-slate-900" : "bg-slate-800 text-slate-200 hover:bg-slate-700"
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              Auditoria LGPD
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("admins")}
              className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-2 rounded-lg transition ${
                activeTab === "admins" ? "bg-white text-slate-900" : "bg-slate-800 text-slate-200 hover:bg-slate-700"
              }`}
            >
              <Users className="w-3.5 h-3.5" />
              Administradores
            </button>
            <PwaInstallButton variant="header" />
            <a
              href="/manuais/Manual_Painel_Admin_NM_Health_AI.pdf"
              download="Manual_Painel_Admin_NM_Health_AI.pdf"
              title="Baixar Manual Ilustrado do Painel Super Admin (PDF)"
              className="inline-flex items-center gap-1.5 text-xs font-medium bg-amber-400/20 hover:bg-amber-400/30 text-amber-100 border border-amber-300/40 px-3 py-2 rounded-lg transition"
            >
              <BookOpen className="w-3.5 h-3.5" />
              Manual Admin (PDF)
            </a>
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 px-3 py-2 rounded-lg transition"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Portal das Clínicas
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 text-xs font-semibold bg-rose-600/90 hover:bg-rose-600 text-white px-3 py-2 rounded-lg transition"
            >
              <LogOut className="w-3.5 h-3.5" />
              Sair
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
        {toast && (
          <div className="bg-emerald-900 text-white text-xs font-medium px-4 py-3 rounded-xl shadow-lg flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-300 shrink-0" />
            <span>{toast}</span>
          </div>
        )}

        {/* TAB 1: CLINICS & BILLING */}
        {activeTab === "clinics" && (
          <>
            {/* LGPD Firewall Banner */}
            <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 flex items-start gap-3 text-xs text-amber-950">
              <ShieldAlert className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
              <div>
                <strong>Isolamento Comercial & LGPD Ativo:</strong> este painel gerencia vendas, onboarding de clínicas,
                inclusão de médicos/equipes, planos e bloqueio/reativação de assinaturas. Por conformidade LGPD e sigilo
                médico (CFM), o perfil Super Admin visualiza apenas contagens agregadas — prontuários e exames são
                bloqueados pelo servidor (HTTP 403).
              </div>
            </div>

            {/* KPI Cards */}
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
              <div className="bg-gradient-to-br from-emerald-900 to-brand-900 text-white border border-emerald-700/40 rounded-2xl p-4 shadow-sm col-span-2 lg:col-span-1">
                <div className="flex items-center justify-between text-xs text-emerald-200">
                  <span>MRR Ativo</span>
                  <DollarSign className="w-4 h-4 text-amber-300" />
                </div>
                <div className="mt-2 text-2xl font-bold">{formatBrl(activeMrrBrl)}</div>
                <div className="text-[11px] text-emerald-200/90 mt-0.5">Receita mensal recorrente</div>
              </div>

              <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>Clínicas Clientes</span>
                  <Building2 className="w-4 h-4 text-brand-700" />
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">{totalClinics}</div>
                <div className="text-[11px] text-emerald-700 font-medium mt-0.5">{activeClinics} ativa(s)</div>
              </div>

              <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>Médicos na Rede</span>
                  <Stethoscope className="w-4 h-4 text-sky-700" />
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">{totalDoctors}</div>
                <div className="text-[11px] text-slate-500 mt-0.5">Assentos ativos faturáveis</div>
              </div>

              <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>Pacientes na Rede</span>
                  <Users className="w-4 h-4 text-violet-700" />
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">{totalPatients}</div>
                <div className="text-[11px] text-slate-500 mt-0.5">Contagem agregada (sem PII)</div>
              </div>

              <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>Consultas Ativas</span>
                  <CalendarCheck className="w-4 h-4 text-emerald-700" />
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">{totalAppointments}</div>
                <div className="text-[11px] text-slate-500 mt-0.5">Total nas clínicas SaaS</div>
              </div>
            </div>

            {/* Copyable Onboarding Credentials Card */}
            {createdCredentials && (
              <div className="bg-emerald-50 border border-emerald-300 rounded-2xl p-5 shadow-sm space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="w-5 h-5 text-emerald-700" />
                    <div>
                      <h2 className="text-sm font-bold text-emerald-950">{createdCredentials.title}</h2>
                      <p className="text-xs text-emerald-800">
                        Envie os dados abaixo para o cliente acessar pelo Portal das Clínicas (/).
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={copyOnboardingText}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold bg-emerald-700 hover:bg-emerald-800 text-white px-3 py-2 rounded-lg transition"
                    >
                      {copiedCreds ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedCreds ? "Copiado!" : "Copiar Dados de Acesso"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setCreatedCredentials(null)}
                      className="text-xs text-emerald-900 hover:underline px-2 py-1"
                    >
                      Fechar
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs bg-white border border-emerald-200 rounded-xl p-3.5">
                  <div>
                    <span className="text-slate-500 block">Profissional</span>
                    <strong className="text-slate-900">{createdCredentials.userName}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500 block">E-mail de Login (/)</span>
                    <strong className="font-mono text-slate-900">{createdCredentials.userEmail}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Senha Inicial</span>
                    <strong className="font-mono text-slate-900">{createdCredentials.initialPassword}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Detalhes</span>
                    <strong className="text-slate-900">{createdCredentials.extraInfo}</strong>
                  </div>
                </div>
              </div>
            )}

            {/* Action Header + Onboarding Form + Table */}
            <div className="bg-white border border-slate-200 rounded-2xl shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold text-slate-900">Clínicas Clientes Cadastradas</h2>
                  <p className="text-xs text-slate-500">
                    Cada clínica possui tenant isolado (RLS), agenda própria, equipe e canal WhatsApp dedicado.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <a
                    href="/manuais/Manual_Portal_Clinica_NM_Health_AI.pdf"
                    download="Manual_Portal_Clinica_NM_Health_AI.pdf"
                    title="Baixar o Manual do Portal das Clínicas em PDF para enviar ao cliente"
                    className="inline-flex items-center gap-1.5 text-xs font-semibold bg-cyan-50 hover:bg-cyan-100 text-brand-800 border border-cyan-200 px-3 py-2 rounded-xl transition"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    Manual da Clínica (PDF)
                  </a>
                  <button
                    type="button"
                    onClick={loadClinics}
                    disabled={loadingClinics}
                    className="inline-flex items-center gap-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-2 rounded-xl transition"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${loadingClinics ? "animate-spin" : ""}`} />
                    Atualizar
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setShowCreateForm((v) => !v);
                      setFormError(null);
                    }}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold bg-brand-700 hover:bg-brand-800 text-white px-4 py-2 rounded-xl shadow-sm transition"
                  >
                    <Plus className="w-4 h-4" />
                    {showCreateForm ? "Fechar Cadastro" : "Cadastrar Nova Clínica Cliente"}
                  </button>
                </div>
              </div>

              {showCreateForm && (
                <div className="p-5 bg-slate-50 border-b border-slate-200">
                  <form onSubmit={handleCreateClinic} className="space-y-4 max-w-4xl">
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <Building2 className="w-4 h-4 text-brand-700" />
                      Onboarding Comercial — Provisionar Nova Clínica Isolada
                    </h3>

                    {formError && (
                      <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                        {formError}
                      </div>
                    )}

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Nome da Nova Clínica</label>
                        <input
                          value={clinicName}
                          onChange={(e) => setClinicName(e.target.value)}
                          placeholder="Ex: Instituto Cardio Vida"
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                          required
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Especialidade Principal</label>
                        <input
                          value={specialtyFocus}
                          onChange={(e) => setSpecialtyFocus(e.target.value)}
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                          required
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Plano Contratado</label>
                        <select
                          value={planTier}
                          onChange={(e) => setPlanTier(e.target.value)}
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                        >
                          <option value="essential">Essential — R$ 99/mês por médico</option>
                          <option value="professional">Professional — R$ 199/mês por médico</option>
                          <option value="premium">Premium — R$ 399/mês por médico</option>
                          <option value="clinica">Clínica — R$ 699/mês (até 4 méd.) + R$ 149/extra</option>
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Médico Diretor Responsável</label>
                        <input
                          value={ownerName}
                          onChange={(e) => setOwnerName(e.target.value)}
                          placeholder="Ex: Dr. Marcos Almeida"
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                          required
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">CRM / UF</label>
                        <input
                          value={ownerCrm}
                          onChange={(e) => setOwnerCrm(e.target.value)}
                          placeholder="Ex: CRM-SP 998877"
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                          required
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">WhatsApp Comercial da Clínica</label>
                        <input
                          value={whatsappDisplay}
                          onChange={(e) => setWhatsappDisplay(e.target.value)}
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 font-mono"
                          required
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">E-mail de Acesso do Diretor</label>
                        <input
                          type="email"
                          value={ownerEmail}
                          onChange={(e) => setOwnerEmail(e.target.value)}
                          placeholder="dr.marcos@cardiovida.example"
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                          required
                        />
                      </div>
                      <div>
                        <label className="block font-semibold text-slate-700 mb-1">Senha Inicial (mín. 6 caracteres)</label>
                        <input
                          type="password"
                          minLength={6}
                          value={ownerPassword}
                          onChange={(e) => setOwnerPassword(e.target.value)}
                          placeholder="Defina a senha inicial para entrega"
                          className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2"
                          required
                        />
                      </div>
                    </div>

                    <div className="flex items-center gap-2 pt-1">
                      <button
                        type="submit"
                        disabled={creating}
                        className="inline-flex items-center gap-2 bg-brand-700 hover:bg-brand-800 text-white text-xs font-semibold px-5 py-2.5 rounded-xl shadow-sm transition disabled:opacity-50"
                      >
                        <Building2 className="w-4 h-4" />
                        {creating ? "Provisionando ambiente..." : "Criar Clínica Cliente"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowCreateForm(false)}
                        className="text-xs font-medium text-slate-600 hover:text-slate-900 px-3 py-2"
                      >
                        Cancelar
                      </button>
                    </div>
                  </form>
                </div>
              )}

              {/* Clinics Table */}
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase text-[11px]">
                      <th className="py-3 px-3.5 font-semibold">Clínica & Diretor</th>
                      <th className="py-3 px-3 font-semibold">Canal WhatsApp</th>
                      <th className="py-3 px-3 font-semibold">Uso</th>
                      <th className="py-3 px-3 font-semibold">Plano & Mensalidade</th>
                      <th className="py-3 px-3 font-semibold">Status</th>
                      <th className="py-3 px-3.5 font-semibold text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {clinics.map((c) => {
                      const busy = updatingClinicId === c.id;
                      return (
                        <tr key={c.id} className="hover:bg-slate-50/70 transition align-top">
                          <td className="py-3.5 px-3.5 max-w-[260px]">
                            <div className="font-bold text-slate-900 leading-snug">{c.name}</div>
                            <div className="text-[11px] text-slate-500">{c.specialty_focus}</div>
                            <div className="mt-1.5 pt-1 border-t border-slate-100">
                              <div className="font-medium text-slate-800 text-[11px]">{c.owner_name || "—"}</div>
                              <div className="text-[10px] text-slate-500 font-mono truncate" title={c.owner_email || ""}>
                                {c.owner_email || "—"}
                              </div>
                            </div>
                          </td>
                          <td className="py-3.5 px-3 whitespace-nowrap">
                            <div className="font-mono text-slate-800">{c.whatsapp_phone_display}</div>
                            <div
                              className="text-[10px] text-slate-500 font-mono max-w-[140px] truncate"
                              title={c.whatsapp_phone_number_id || ""}
                            >
                              ID: {c.whatsapp_phone_number_id || "—"}
                            </div>
                          </td>
                          <td className="py-3.5 px-3">
                            <div className="flex flex-col gap-1 text-[11px] items-start">
                              <span className="bg-slate-100 text-slate-700 px-2 py-0.5 rounded-full whitespace-nowrap">
                                {c.doctors_count} méd.
                              </span>
                              <span className="bg-slate-100 text-slate-700 px-2 py-0.5 rounded-full whitespace-nowrap">
                                {c.patients_count} pac. • {c.appointments_count} cons.
                              </span>
                            </div>
                          </td>
                          <td className="py-3.5 px-3 whitespace-nowrap">
                            <select
                              aria-label={`Plano de ${c.name}`}
                              value={c.plan_tier}
                              disabled={busy}
                              onChange={(e) => handleChangePlan(c, e.target.value)}
                              className={`text-[11px] font-semibold border rounded-lg px-2 py-1 ${
                                PLAN_LABELS[c.plan_tier]?.badge || "bg-slate-100 text-slate-700 border-slate-200"
                              }`}
                            >
                              <option value="essential">Essential (R$ 99/méd)</option>
                              <option value="professional">Professional (R$ 199/méd)</option>
                              <option value="premium">Premium (R$ 399/méd)</option>
                              <option value="clinica">Clínica (R$ 699 até 4)</option>
                            </select>
                            <div className="mt-1.5 font-bold text-slate-900">
                              {formatBrl(c.monthly_total_brl || 0)}/mês
                            </div>
                            <div className="text-[10px] text-slate-500">
                              {c.extra_doctors_count > 0
                                ? `${c.included_doctors} base + ${c.extra_doctors_count} extra(s) × ${formatBrl(
                                    c.unit_extra_doctor_brl
                                  )}`
                                : `${c.doctors_count}/${c.included_doctors} médico(s) incluso(s)`}
                            </div>
                          </td>
                          <td className="py-3.5 px-3 whitespace-nowrap">
                            {c.active ? (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                                Ativa
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-rose-50 text-rose-700 border border-rose-200">
                                <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                                Suspensa
                              </span>
                            )}
                          </td>
                          <td className="py-3.5 px-3.5 text-right whitespace-nowrap">
                            <div className="inline-flex flex-wrap justify-end items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => openWaModal(c)}
                                title="Vincular número oficial e Meta Phone Number ID desta clínica"
                                className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg border border-emerald-200 text-emerald-800 bg-emerald-50 hover:bg-emerald-100 transition whitespace-nowrap"
                              >
                                <MessageSquare className="w-3.5 h-3.5" />
                                WhatsApp
                              </button>
                              <button
                                type="button"
                                onClick={() => openTeamModal(c)}
                                className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg border border-brand-200 text-brand-800 bg-brand-50 hover:bg-brand-100 transition whitespace-nowrap"
                              >
                                <UserPlus className="w-3.5 h-3.5" />
                                + Equipe
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleToggleActive(c)}
                                className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg border transition whitespace-nowrap disabled:opacity-50 ${
                                  c.active
                                    ? "border-rose-200 text-rose-700 bg-rose-50 hover:bg-rose-100"
                                    : "border-emerald-200 text-emerald-700 bg-emerald-50 hover:bg-emerald-100"
                                }`}
                              >
                                {c.active ? (
                                  <>
                                    <PauseCircle className="w-3.5 h-3.5" />
                                    Suspender
                                  </>
                                ) : (
                                  <>
                                    <PlayCircle className="w-3.5 h-3.5" />
                                    Reativar
                                  </>
                                )}
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {clinics.length === 0 && !loadingClinics && (
                      <tr>
                        <td colSpan={6} className="py-8 text-center text-slate-500">
                          Nenhuma clínica cadastrada ainda.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        {/* TAB 2: INFRASTRUCTURE (AI + META WHATSAPP CLOUD API — SUPER ADMIN ONLY) */}
        {activeTab === "infra" && infraSettings && (
          <form onSubmit={handleSaveInfra} className="space-y-5">
            <div className="bg-slate-900 text-white rounded-2xl p-4 text-xs flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-start gap-3">
                <Shield className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />
                <div>
                  <div className="font-bold">Infraestrutura Global Network Machine (Oculta das Clínicas)</div>
                  <p className="text-slate-300 mt-0.5">
                    Chaves de IA (Gemini), credenciais da API Oficial Meta WhatsApp, Webhook e Templates Utilitários são
                    gerenciados exclusivamente aqui no Painel Gestor — salvos criptografados no banco.
                  </p>
                </div>
              </div>
              <a
                href="/manuais/Manual_Configurar_WhatsApp_Clinica_NM_Health_AI.pdf"
                download="Manual_Configurar_WhatsApp_Clinica_NM_Health_AI.pdf"
                className="inline-flex items-center gap-1.5 text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-2 rounded-xl transition shrink-0"
              >
                <BookOpen className="w-3.5 h-3.5" />
                Passo a Passo WhatsApp (PDF)
              </a>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Cpu className="w-5 h-5 text-brand-700" />
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">Motor de Extração de Exames (IA Multimodal)</h3>
                    <p className="text-xs text-slate-500">
                      Ative Gemini / Vertex AI para extrair exames de fotos de celular e PDFs escaneados de qualquer
                      laboratório.
                    </p>
                  </div>
                </div>
                <span
                  className={`text-[11px] font-semibold px-2.5 py-1 rounded-full ${
                    infraSettings.gemini_api_key_configured
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {infraSettings.gemini_api_key_configured ? "Chave Gemini configurada" : "Modo Local (sem chave)"}
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Provedor ativo</label>
                  <select
                    value={aiProvider}
                    onChange={(e) => setAiProvider(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2 bg-white"
                  >
                    <option value="heuristic">Parser Local (PDFs digitais)</option>
                    <option value="gemini">Gemini Multimodal (PDFs + Fotos)</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Modelo Gemini</label>
                  <input
                    value={geminiModel}
                    onChange={(e) => setGeminiModel(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2 font-mono"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">GEMINI_API_KEY (runtime)</label>
                  <input
                    type="password"
                    value={geminiKey}
                    onChange={(e) => setGeminiKey(e.target.value)}
                    placeholder={
                      infraSettings.gemini_api_key_configured ? "•••••••• (já salva)" : "Cole a chave para testar"
                    }
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
                  />
                </div>
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <MessageSquare className="w-5 h-5 text-emerald-700" />
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">WhatsApp Business Cloud API (Meta Oficial)</h3>
                    <p className="text-xs text-slate-500">
                      Webhook pronto em{" "}
                      <code className="bg-slate-100 px-1.5 py-0.5 rounded">{infraSettings.webhook_url_hint}</code> •
                      Verify Token:{" "}
                      <code className="bg-slate-100 px-1.5 py-0.5 rounded">{infraSettings.meta_verify_token}</code>
                    </p>
                  </div>
                </div>
                <span
                  className={`text-[11px] font-semibold px-2.5 py-1 rounded-full ${
                    infraSettings.whatsapp_mode === "meta"
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-cyan-100 text-cyan-800"
                  }`}
                >
                  Modo: {infraSettings.whatsapp_mode}
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Modo do WhatsApp</label>
                  <select
                    value={waMode}
                    onChange={(e) => setWaMode(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2 bg-white"
                  >
                    <option value="simulator">Simulador Local (ambiente de testes)</option>
                    <option value="meta">Meta WhatsApp Cloud API (Produção)</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Phone Number ID padrão (Meta)</label>
                  <input
                    value={metaPhoneId}
                    onChange={(e) => setMetaPhoneId(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2 font-mono"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Meta Access Token (Bearer)</label>
                  <input
                    type="password"
                    value={metaToken}
                    onChange={(e) => setMetaToken(e.target.value)}
                    placeholder={infraSettings.meta_access_token_configured ? "•••••••• (configurado)" : "EAA..."}
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Meta App Secret (HMAC SHA-256)</label>
                  <input
                    type="password"
                    value={metaSecret}
                    onChange={(e) => setMetaSecret(e.target.value)}
                    placeholder={
                      infraSettings.meta_app_secret_configured ? "•••••••• (configurado)" : "Segredo do App Meta"
                    }
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
                  />
                </div>
              </div>

              {/* Meta Utility Templates */}
              <div className="pt-2 space-y-2">
                <div className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4 text-brand-700" />
                  Templates Utilitários Meta prontos para aprovação (Categoria UTILITY • pt_BR)
                </div>
                <div className="space-y-2">
                  {infraSettings.suggested_templates.map((tpl) => (
                    <div
                      key={tpl.name}
                      className="p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between">
                        <code className="font-bold text-brand-900">{tpl.name}</code>
                        <span className="text-[10px] font-semibold bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded">
                          {tpl.category} • {tpl.language}
                        </span>
                      </div>
                      <p className="text-slate-600">{tpl.body}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={savingInfra}
                  className="inline-flex items-center gap-1.5 bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold px-4 py-2.5 rounded-xl shadow-sm transition disabled:opacity-50"
                >
                  <Save className="w-4 h-4 text-amber-300" />
                  {savingInfra ? "Salvando..." : "Salvar Configurações de Infraestrutura"}
                </button>
              </div>
            </div>
          </form>
        )}

        {/* TAB 3: LGPD AUDIT TRAIL (SUPER ADMIN ONLY, ZERO CLINICAL TEXT / ZERO PII) */}
        {activeTab === "audit" && (
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-brand-700" />
                <div>
                  <h2 className="text-base font-bold text-slate-900">Trilha de Auditoria LGPD (Append-Only)</h2>
                  <p className="text-xs text-slate-500">
                    Registro imutável de acessos, logins MFA, emissões e ações administrativas — sem expor dados
                    clínicos ou PII.
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={auditClinicFilter}
                  onChange={(e) => setAuditClinicFilter(e.target.value)}
                  className="text-xs border border-slate-300 rounded-xl px-3 py-2 bg-white font-medium"
                >
                  <option value="">Todas as clínicas</option>
                  {clinics.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => loadAuditLogs(auditClinicFilter)}
                  disabled={loadingAudit}
                  className="inline-flex items-center gap-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 text-slate-700 px-3 py-2 rounded-xl"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loadingAudit ? "animate-spin" : ""}`} />
                  Atualizar
                </button>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase text-[11px]">
                    <th className="py-2.5 px-4 font-semibold">Data / Hora</th>
                    <th className="py-2.5 px-4 font-semibold">Clínica</th>
                    <th className="py-2.5 px-4 font-semibold">Ator</th>
                    <th className="py-2.5 px-4 font-semibold">Ação</th>
                    <th className="py-2.5 px-4 font-semibold">Recurso</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono text-[11px]">
                  {auditLogs.map((l) => (
                    <tr key={l.id} className="hover:bg-slate-50">
                      <td className="py-2 px-4 text-slate-500 whitespace-nowrap">
                        {new Date(l.created_at).toLocaleString("pt-BR")}
                      </td>
                      <td className="py-2 px-4 font-sans font-medium text-slate-800">{l.clinic_name}</td>
                      <td className="py-2 px-4 text-slate-700">{l.actor_type}</td>
                      <td className="py-2 px-4 text-brand-700 font-semibold">{l.action}</td>
                      <td className="py-2 px-4 text-slate-600">
                        {l.resource_type}:{l.resource_id.slice(0, 8)}
                      </td>
                    </tr>
                  ))}
                  {auditLogs.length === 0 && !loadingAudit && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center font-sans text-slate-500">
                        Nenhum evento de auditoria encontrado.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 4: PLATFORM SUPER ADMINS */}
        {activeTab === "admins" && <SuperAdminsPanel onToast={showToast} />}
      </main>

      {/* MODAL: + EQUIPE / CONSULTÓRIO NA CLÍNICA SELECIONADA */}
      {teamModalClinic && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <div className="w-full max-w-2xl bg-white rounded-2xl shadow-2xl overflow-hidden max-h-[90vh] flex flex-col">
            <div className="bg-slate-900 text-white px-5 py-4 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold flex items-center gap-2">
                  <UserPlus className="w-4 h-4 text-amber-300" />
                  Equipe & Consultórios — {teamModalClinic.name}
                </h3>
                <p className="text-[11px] text-slate-300 mt-0.5">
                  Plano {teamModalClinic.plan_label} • {teamModalClinic.doctors_count} médico(s) ativo(s) • Mensalidade
                  atual: <strong>{formatBrl(teamModalClinic.monthly_total_brl)}/mês</strong>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setTeamModalClinic(null)}
                className="text-slate-300 hover:text-white p-1"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-5 text-xs">
              {/* Current team list */}
              <div className="space-y-2">
                <div className="font-bold text-slate-700 uppercase text-[11px]">Profissionais já cadastrados</div>
                {loadingTeam ? (
                  <p className="text-slate-500">Carregando equipe...</p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {teamMembers.map((m) => {
                      const isEditing = editingMemberId === m.id;
                      const isDeactivating = deactivatingMemberId === m.id;
                      const otherActiveDocs = teamMembers.filter(
                        (d) => d.id !== m.id && d.active && (d.role === "owner" || d.role === "doctor")
                      );
                      return (
                        <div
                          key={m.id}
                          className={`p-3 rounded-xl border ${
                            m.active ? "border-slate-200 bg-slate-50" : "border-rose-200 bg-rose-50/40 opacity-85"
                          }`}
                        >
                          {isEditing ? (
                            <div className="space-y-2">
                              <div className="font-bold text-slate-800 text-[11px] flex items-center justify-between">
                                <span>Editar profissional</span>
                                <button
                                  type="button"
                                  onClick={() => setEditingMemberId(null)}
                                  className="text-slate-500 hover:text-slate-800"
                                >
                                  Cancelar
                                </button>
                              </div>
                              <input
                                value={editMemberName}
                                onChange={(e) => setEditMemberName(e.target.value)}
                                placeholder="Nome completo"
                                className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                              />
                              <input
                                type="email"
                                value={editMemberEmail}
                                onChange={(e) => setEditMemberEmail(e.target.value)}
                                placeholder="E-mail de login"
                                className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white font-mono text-[11px]"
                              />
                              <div className="grid grid-cols-2 gap-1.5">
                                <input
                                  value={editMemberSpec}
                                  onChange={(e) => setEditMemberSpec(e.target.value)}
                                  placeholder="Especialidade / Função"
                                  className="w-full border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
                                />
                                {m.role !== "secretary" && (
                                  <input
                                    value={editMemberCrm}
                                    onChange={(e) => setEditMemberCrm(e.target.value)}
                                    placeholder="CRM / UF"
                                    className="w-full border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
                                  />
                                )}
                              </div>
                              <div className="flex justify-end gap-1.5 pt-1">
                                <button
                                  type="button"
                                  onClick={() => setEditingMemberId(null)}
                                  className="px-2.5 py-1 rounded-md text-slate-600 hover:bg-slate-200 text-[11px]"
                                >
                                  Cancelar
                                </button>
                                <button
                                  type="button"
                                  disabled={savingMemberId === m.id}
                                  onClick={() => handleSaveEditTeamMember(m)}
                                  className="inline-flex items-center gap-1 bg-brand-700 hover:bg-brand-800 text-white font-semibold px-2.5 py-1 rounded-md text-[11px] disabled:opacity-50"
                                >
                                  <Save className="w-3 h-3" />
                                  {savingMemberId === m.id ? "Salvando..." : "Salvar"}
                                </button>
                              </div>
                            </div>
                          ) : (
                            <>
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-bold text-slate-900 truncate">{m.full_name}</span>
                                <div className="flex items-center gap-1 shrink-0">
                                  <span
                                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                                      m.role === "secretary"
                                        ? "bg-amber-100 text-amber-900"
                                        : "bg-cyan-100 text-brand-900"
                                    }`}
                                  >
                                    {m.role === "owner" ? "Diretor" : m.role === "doctor" ? "Médico" : "Secretária"}
                                  </span>
                                  {!m.active && (
                                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-rose-100 text-rose-800">
                                      Desativado
                                    </span>
                                  )}
                                </div>
                              </div>
                              <div className="text-slate-600 mt-0.5">
                                {m.specialty || "—"} {m.crm ? `• ${m.crm}` : ""}
                              </div>
                              <div className="font-mono text-[11px] text-slate-500 truncate">{m.email}</div>

                              {isDeactivating && (
                                <div className="mt-2.5 p-2.5 rounded-lg bg-rose-50 border border-rose-200 space-y-2">
                                  <div className="text-[11px] font-bold text-rose-900">
                                    Desativar {m.full_name} e recalcular MRR
                                  </div>
                                  {otherActiveDocs.length > 0 ? (
                                    <>
                                      <label className="block text-[10px] text-rose-900 font-semibold">
                                        Transferir pacientes deste médico para:
                                      </label>
                                      <select
                                        value={transferToDoctorId}
                                        onChange={(e) => setTransferToDoctorId(e.target.value)}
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
                                          onClick={() => setDeactivatingMemberId(null)}
                                          className="px-2 py-1 rounded text-[10px] text-slate-600 hover:bg-slate-200"
                                        >
                                          Cancelar
                                        </button>
                                        <button
                                          type="button"
                                          disabled={savingMemberId === m.id}
                                          onClick={() => handleConfirmToggleMemberActive(m, false, transferToDoctorId)}
                                          className="px-2.5 py-1 rounded text-[10px] font-semibold bg-rose-700 hover:bg-rose-800 text-white disabled:opacity-50"
                                        >
                                          {savingMemberId === m.id ? "Desativando..." : "Confirmar desativação"}
                                        </button>
                                      </div>
                                    </>
                                  ) : (
                                    <div className="text-[10px] text-rose-800">
                                      Cadastre o novo médico abaixo antes de desativar o único médico ativo da clínica.
                                      <button
                                        type="button"
                                        onClick={() => setDeactivatingMemberId(null)}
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
                                  onClick={() => startEditTeamMember(m)}
                                  className="inline-flex items-center gap-1 text-[10px] font-semibold bg-white hover:bg-cyan-50 text-brand-800 border border-cyan-200 px-2 py-1 rounded-md transition"
                                >
                                  <Pencil className="w-3 h-3" />
                                  Editar
                                </button>
                                <button
                                  type="button"
                                  disabled={resettingUserId === m.id}
                                  onClick={() => handleAdminResetUser(m, false)}
                                  className="inline-flex items-center gap-1 text-[10px] font-semibold bg-white hover:bg-amber-50 text-amber-900 border border-amber-300 px-2 py-1 rounded-md transition disabled:opacity-50"
                                >
                                  <KeyRound className="w-3 h-3" />
                                  Resetar senha
                                </button>
                                <button
                                  type="button"
                                  disabled={resettingUserId === m.id}
                                  onClick={() => handleAdminResetUser(m, true)}
                                  className="inline-flex items-center gap-1 text-[10px] font-semibold bg-white hover:bg-slate-100 text-slate-700 border border-slate-300 px-2 py-1 rounded-md transition disabled:opacity-50"
                                >
                                  <ShieldCheck className="w-3 h-3" />
                                  Resetar MFA
                                </button>
                                {m.active ? (
                                  <button
                                    type="button"
                                    disabled={savingMemberId === m.id}
                                    onClick={() => startDeactivateTeamMember(m)}
                                    className="inline-flex items-center gap-1 text-[10px] font-semibold bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200 px-2 py-1 rounded-md transition disabled:opacity-50"
                                  >
                                    <PauseCircle className="w-3 h-3" />
                                    Desativar
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    disabled={savingMemberId === m.id}
                                    onClick={() => handleConfirmToggleMemberActive(m, true, null)}
                                    className="inline-flex items-center gap-1 text-[10px] font-semibold bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200 px-2 py-1 rounded-md transition disabled:opacity-50"
                                  >
                                    <PlayCircle className="w-3 h-3" />
                                    Reativar
                                  </button>
                                )}
                              </div>
                            </>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Add new doctor or secretary form */}
              <form onSubmit={handleAddTeamMember} className="pt-4 border-t border-slate-200 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-900">Adicionar Novo Profissional / Consultório</span>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => setMemberRole("doctor")}
                      className={`px-3 py-1 rounded-lg font-semibold border transition ${
                        memberRole === "doctor"
                          ? "bg-brand-700 text-white border-brand-700"
                          : "bg-white text-slate-700 border-slate-300"
                      }`}
                    >
                      Médico / Consultório
                    </button>
                    <button
                      type="button"
                      onClick={() => setMemberRole("secretary")}
                      className={`px-3 py-1 rounded-lg font-semibold border transition ${
                        memberRole === "secretary"
                          ? "bg-brand-700 text-white border-brand-700"
                          : "bg-white text-slate-700 border-slate-300"
                      }`}
                    >
                      Secretária (Grátis)
                    </button>
                  </div>
                </div>

                {memberRole === "doctor" ? (
                  <div className="bg-amber-50 border border-amber-200 rounded-xl px-3 py-2 text-[11px] text-amber-950">
                    {teamModalClinic.doctors_count >= teamModalClinic.included_doctors ? (
                      <>
                        <strong>Recálculo automático de MRR:</strong> adicionar este médico acrescentará{" "}
                        <strong>+{formatBrl(teamModalClinic.unit_extra_doctor_brl)}/mês</strong> na mensalidade de{" "}
                        <strong>{teamModalClinic.name}</strong> (nova mensalidade:{" "}
                        <strong>
                          {formatBrl(teamModalClinic.monthly_total_brl + teamModalClinic.unit_extra_doctor_brl)}/mês
                        </strong>
                        ).
                      </>
                    ) : (
                      <>
                        <strong>Incluso no pacote:</strong> este médico ainda entra nos{" "}
                        {teamModalClinic.included_doctors} assentos inclusos do plano {teamModalClinic.plan_label} (sem
                        alterar a mensalidade de {formatBrl(teamModalClinic.monthly_total_brl)}/mês).
                      </>
                    )}
                  </div>
                ) : (
                  <div className="bg-emerald-50 border border-emerald-200 rounded-xl px-3 py-2 text-[11px] text-emerald-900">
                    <strong>Sem custo adicional:</strong> perfis de secretária/recepção são inclusos no plano sem
                    alterar a mensalidade.
                  </div>
                )}

                {teamError && (
                  <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl px-3 py-2">{teamError}</div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Nome Completo</label>
                    <input
                      value={memberName}
                      onChange={(e) => setMemberName(e.target.value)}
                      placeholder={memberRole === "doctor" ? "Ex: Dra. Carla Ribeiro" : "Ex: Juliana Recepção"}
                      className="w-full border border-slate-300 rounded-lg px-3 py-2"
                      required
                    />
                  </div>
                  {memberRole === "doctor" ? (
                    <div>
                      <label className="block font-semibold text-slate-700 mb-1">CRM / UF</label>
                      <input
                        value={memberCrm}
                        onChange={(e) => setMemberCrm(e.target.value)}
                        placeholder="Ex: CRM-SP 445566"
                        className="w-full border border-slate-300 rounded-lg px-3 py-2"
                        required
                      />
                    </div>
                  ) : (
                    <div>
                      <label className="block font-semibold text-slate-700 mb-1">Função</label>
                      <input
                        value="Recepção / Atendimento"
                        disabled
                        className="w-full border border-slate-200 bg-slate-100 rounded-lg px-3 py-2 text-slate-500"
                      />
                    </div>
                  )}
                </div>

                {memberRole === "doctor" && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    <div>
                      <label className="block font-semibold text-slate-700 mb-1">Especialidade</label>
                      <input
                        value={memberSpecialty}
                        onChange={(e) => setMemberSpecialty(e.target.value)}
                        className="w-full border border-slate-300 rounded-lg px-3 py-2"
                        required
                      />
                    </div>
                    <div>
                      <label className="block font-semibold text-slate-700 mb-1">
                        WhatsApp Phone ID dedicado (opcional)
                      </label>
                      <input
                        name="new_member_wa_phone_id"
                        autoComplete="off"
                        value={memberPhoneId}
                        onChange={(e) => setMemberPhoneId(e.target.value)}
                        placeholder="Deixe vazio para usar o número da clínica"
                        className="w-full border border-slate-300 rounded-lg px-3 py-2 font-mono"
                      />
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">E-mail de Login</label>
                    <input
                      type="email"
                      name="new_member_email"
                      autoComplete="off"
                      value={memberEmail}
                      onChange={(e) => setMemberEmail(e.target.value)}
                      placeholder="profissional@clinica.example"
                      className="w-full border border-slate-300 rounded-lg px-3 py-2"
                      required
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Senha Inicial (mín. 6 caracteres)</label>
                    <input
                      type="password"
                      name="new_member_password"
                      autoComplete="new-password"
                      minLength={6}
                      value={memberPassword}
                      onChange={(e) => setMemberPassword(e.target.value)}
                      placeholder="Defina a senha inicial"
                      className="w-full border border-slate-300 rounded-lg px-3 py-2"
                      required
                    />
                  </div>
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setTeamModalClinic(null)}
                    className="px-4 py-2 rounded-xl text-slate-600 hover:bg-slate-100 font-medium"
                  >
                    Fechar
                  </button>
                  <button
                    type="submit"
                    disabled={addingMember}
                    className="inline-flex items-center gap-1.5 bg-brand-700 hover:bg-brand-800 text-white font-semibold px-4 py-2 rounded-xl shadow-sm transition disabled:opacity-50"
                  >
                    <UserPlus className="w-4 h-4" />
                    {addingMember
                      ? "Cadastrando..."
                      : memberRole === "doctor"
                      ? "Adicionar Médico e Atualizar MRR"
                      : "Adicionar Secretária"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}

      {/* MODAL: CONFIGURAR WHATSAPP OFICIAL (META CLOUD API) POR CLÍNICA */}
      {waModalClinic && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-white rounded-2xl shadow-2xl overflow-hidden">
            <div className="bg-[#0B415D] text-white px-5 py-4 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold flex items-center gap-2">
                  <MessageSquare className="w-4 h-4 text-emerald-300" />
                  WhatsApp Oficial — {waModalClinic.name}
                </h3>
                <p className="text-[11px] text-cyan-100/90 mt-0.5">
                  Vincule o Meta Phone Number ID exclusivo desta clínica para envio e recebimento isolado.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setWaModalClinic(null)}
                className="text-cyan-100 hover:text-white p-1"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveClinicWhatsApp} autoComplete="off" className="p-5 space-y-4 text-xs">
              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-1">
                <div className="font-semibold text-slate-700">Webhook URL para cadastrar na Meta Developers:</div>
                <code className="block font-mono text-[11px] text-brand-800 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 select-all break-all">
                  {infraSettings?.webhook_url_hint || "https://health.networkmachine.com.br/api/webhooks/whatsapp"}
                </code>
                <div className="text-[11px] text-slate-500">
                  ID atual no banco:{" "}
                  <strong className="font-mono text-slate-700">
                    {waModalClinic.whatsapp_phone_number_id || "Não definido"}
                  </strong>{" "}
                  • Token:{" "}
                  <strong>
                    {waModalClinic.whatsapp_has_custom_token
                      ? "Exclusivo desta clínica (criptografado)"
                      : "Token Global da aba Infraestrutura"}
                  </strong>
                </div>
              </div>

              {waModalError && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl px-3 py-2">
                  {waModalError}
                </div>
              )}

              <div>
                <label className="block font-semibold text-slate-700 mb-1">
                  Número de WhatsApp exibido no portal (ex.: fixo ou celular)
                </label>
                <input
                  name="clinic_wa_display"
                  autoComplete="off"
                  value={waClinicDisplay}
                  onChange={(e) => setWaClinicDisplay(e.target.value)}
                  placeholder="+55 11 3333-4444"
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 font-mono"
                  required
                />
              </div>

              <div>
                <label className="block font-semibold text-slate-700 mb-1">
                  Meta Phone Number ID (número longo gerado no painel da Meta)
                </label>
                <input
                  name="clinic_wa_phone_id"
                  autoComplete="off"
                  value={waClinicPhoneId}
                  onChange={(e) => setWaClinicPhoneId(e.target.value)}
                  placeholder="Ex.: 482910472910384"
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 font-mono"
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Toda mensagem recebida e enviada usando este ID fica 100% isolada nesta clínica.
                </p>
              </div>

              <div className="pt-2 border-t border-slate-100 space-y-2">
                <label className="block font-semibold text-slate-700">
                  Token Permanente exclusivo desta clínica{" "}
                  <span className="font-normal text-slate-500">(opcional — só se usar WABA própria)</span>
                </label>
                <input
                  type="password"
                  name="clinic_wa_custom_token"
                  autoComplete="new-password"
                  value={waClinicToken}
                  onChange={(e) => setWaClinicToken(e.target.value)}
                  placeholder={
                    waModalClinic.whatsapp_has_custom_token
                      ? "•••••••• (deixe vazio para manter o token exclusivo salvo)"
                      : "Deixe vazio para usar o Token Global da aba Infraestrutura"
                  }
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 font-mono"
                />
                {waModalClinic.whatsapp_has_custom_token && (
                  <label className="inline-flex items-center gap-2 text-[11px] text-rose-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={waClinicClearToken}
                      onChange={(e) => setWaClinicClearToken(e.target.checked)}
                    />
                    Remover token exclusivo e voltar a usar o Token Global da plataforma
                  </label>
                )}
              </div>

              <div className="flex items-center justify-between gap-2 pt-2">
                <a
                  href="/manuais/Manual_Configurar_WhatsApp_Clinica_NM_Health_AI.pdf"
                  download="Manual_Configurar_WhatsApp_Clinica_NM_Health_AI.pdf"
                  className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-brand-700 hover:underline"
                >
                  <BookOpen className="w-3.5 h-3.5" />
                  Baixar Passo a Passo (PDF)
                </a>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setWaModalClinic(null)}
                    className="px-4 py-2 rounded-xl text-slate-600 hover:bg-slate-100 font-medium"
                  >
                    Cancelar
                  </button>
                  <button
                    type="submit"
                    disabled={savingWaClinic}
                    className="inline-flex items-center gap-1.5 bg-emerald-700 hover:bg-emerald-800 text-white font-semibold px-4 py-2 rounded-xl shadow-sm transition disabled:opacity-50"
                  >
                    <Save className="w-4 h-4" />
                    {savingWaClinic ? "Salvando..." : "Salvar Canal WhatsApp"}
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

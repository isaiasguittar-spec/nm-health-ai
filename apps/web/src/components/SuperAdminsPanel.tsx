"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  Copy,
  KeyRound,
  Lock,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { api, SuperAdminItem } from "@/lib/api";

interface Props {
  onToast: (msg: string) => void;
}

export default function SuperAdminsPanel({ onToast }: Props) {
  const [admins, setAdmins] = useState<SuperAdminItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Create new Super Admin form
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // Change own password form
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [changingPwd, setChangingPwd] = useState(false);
  const [pwdError, setPwdError] = useState<string | null>(null);

  // Copyable credentials card
  const [issuedCreds, setIssuedCreds] = useState<{
    title: string;
    fullName: string;
    email: string;
    password: string;
    note: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);

  const loadAdmins = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.adminListSuperAdmins();
      setAdmins(list);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erro ao carregar administradores.");
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadAdmins();
  }, [loadAdmins]);

  const handleCreateAdmin = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    setCreating(true);
    try {
      const created = await api.adminCreateSuperAdmin({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        password,
      });
      setAdmins((prev) => [...prev, created]);
      setIssuedCreds({
        title: "Novo Super Admin criado com sucesso",
        fullName: created.full_name,
        email: created.email,
        password,
        note: "No primeiro login em /admin, o QR Code do Google Authenticator aparecerá automaticamente e sumirá após a primeira confirmação.",
      });
      setFullName("");
      setEmail("");
      setPassword("");
      onToast(`Administrador ${created.full_name} cadastrado!`);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Erro ao criar administrador.");
    } finally {
      setCreating(false);
    }
  };

  const handleChangeOwnPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwdError(null);
    if (newPassword !== confirmPassword) {
      setPwdError("A confirmação da nova senha não confere.");
      return;
    }
    setChangingPwd(true);
    try {
      const res = await api.adminChangeOwnPassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      onToast(res.message);
    } catch (err) {
      setPwdError(err instanceof Error ? err.message : "Erro ao alterar senha.");
    } finally {
      setChangingPwd(false);
    }
  };

  const handleToggleActive = async (target: SuperAdminItem) => {
    if (target.active) {
      const ok = window.confirm(
        `Desativar o acesso do administrador "${target.full_name}" (${target.email})? Ele perderá o acesso imediatamente.`
      );
      if (!ok) return;
    }
    setBusyId(target.id);
    try {
      const updated = await api.adminUpdateSuperAdminStatus(target.id, !target.active);
      setAdmins((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      onToast(
        updated.active
          ? `Administrador ${updated.full_name} reativado.`
          : `Administrador ${updated.full_name} desativado com sucesso.`
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Não foi possível alterar o status.");
    } finally {
      setBusyId(null);
    }
  };

  const handleResetCredentials = async (target: SuperAdminItem, resetMfa: boolean) => {
    setBusyId(target.id);
    try {
      const res = await api.adminResetSuperAdminCredentials(target.id, { reset_mfa: resetMfa });
      if (res.temporary_password) {
        setIssuedCreds({
          title: "Nova senha temporária — Super Admin",
          fullName: res.full_name,
          email: res.email,
          password: res.temporary_password,
          note: "Envie esta senha ao administrador e oriente que altere após o acesso.",
        });
      }
      if (resetMfa) {
        setAdmins((prev) => prev.map((a) => (a.id === target.id ? { ...a, mfa_enrolled: false } : a)));
      }
      onToast(res.message);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erro ao redefinir credenciais.");
    } finally {
      setBusyId(null);
    }
  };

  const handleCopyCreds = async () => {
    if (!issuedCreds) return;
    const origin = typeof window !== "undefined" ? window.location.origin : "https://health.networkmachine.com.br";
    const text = [
      `Acesso Painel Gestor NM Health AI (Super Admin)`,
      `Link: ${origin}/admin`,
      `Nome: ${issuedCreds.fullName}`,
      `E-mail: ${issuedCreds.email}`,
      `Senha: ${issuedCreds.password}`,
      issuedCreds.note,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      onToast("Não foi possível copiar automaticamente.");
    }
  };

  const activeCount = admins.filter((a) => a.active).length;

  return (
    <div className="space-y-6">
      {/* Security Recommendation Banner */}
      <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 flex items-start gap-3 text-xs text-amber-950">
        <ShieldAlert className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
        <div>
          <strong>Boas práticas de segurança:</strong> cadastre seu usuário pessoal com seu e-mail real (e, se quiser,
          uma conta reserva para recuperação de MFA). Depois de entrar com seu novo usuário em <code>/admin</code>, você
          pode <strong>desativar a conta inicial padrão</strong> (<code>admin@networkmachine.example</code>) com 1
          clique. O sistema sempre protege contra auto-bloqueio (exige pelo menos 1 Super Admin ativo).
        </div>
      </div>

      {/* Copyable Credentials Box */}
      {issuedCreds && (
        <div className="bg-emerald-50 border-2 border-emerald-300 rounded-2xl p-4 space-y-2.5 text-xs">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="font-bold text-emerald-950 text-sm">{issuedCreds.title}</div>
              <p className="text-emerald-800 mt-0.5">{issuedCreds.note}</p>
            </div>
            <button
              type="button"
              onClick={() => setIssuedCreds(null)}
              className="text-emerald-700 hover:text-emerald-950 p-1"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="bg-white border border-emerald-200 rounded-xl p-3 font-mono text-xs text-slate-800 space-y-1">
            <div>
              <strong>Nome:</strong> {issuedCreds.fullName}
            </div>
            <div>
              <strong>E-mail:</strong> {issuedCreds.email}
            </div>
            <div>
              <strong>Senha:</strong> {issuedCreds.password}
            </div>
          </div>
          <button
            type="button"
            onClick={handleCopyCreds}
            className="inline-flex items-center gap-1.5 bg-emerald-700 hover:bg-emerald-800 text-white font-semibold px-3.5 py-2 rounded-lg transition"
          >
            {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
            {copied ? "Credenciais copiadas!" : "Copiar credenciais"}
          </button>
        </div>
      )}

      {/* Top Grid: Create New Super Admin + Change Own Password */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Card 1: Create new Super Admin */}
        <form
          onSubmit={handleCreateAdmin}
          className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3.5 text-xs"
        >
          <div className="flex items-center gap-2">
            <UserPlus className="w-4 h-4 text-[#0B415D]" />
            <h2 className="text-sm font-bold text-slate-900">Cadastrar Novo Super Admin</h2>
          </div>
          <p className="text-slate-600">
            Cria um novo administrador com acesso completo ao Painel Gestor (<code>/admin</code>) e MFA obrigatório via
            QR Code no primeiro acesso.
          </p>

          {createError && (
            <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl px-3 py-2">{createError}</div>
          )}

          <div>
            <label className="block font-semibold text-slate-700 mb-1">Nome completo</label>
            <input
              type="text"
              required
              minLength={3}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Ex.: Seu Nome Completo"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
            />
          </div>
          <div>
            <label className="block font-semibold text-slate-700 mb-1">E-mail do administrador</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="voce@networkmachine.com.br"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
            />
          </div>
          <div>
            <label className="block font-semibold text-slate-700 mb-1">Senha forte (mínimo 8 caracteres)</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Crie uma senha forte"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
            />
          </div>
          <button
            type="submit"
            disabled={creating}
            className="w-full inline-flex items-center justify-center gap-2 bg-[#0B415D] hover:bg-[#083248] text-white font-semibold py-2.5 rounded-xl transition disabled:opacity-50"
          >
            <UserPlus className="w-4 h-4" />
            {creating ? "Criando administrador..." : "Criar Super Admin"}
          </button>
        </form>

        {/* Card 2: Change Own Password */}
        <form
          onSubmit={handleChangeOwnPassword}
          className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3.5 text-xs"
        >
          <div className="flex items-center gap-2">
            <Lock className="w-4 h-4 text-[#0B415D]" />
            <h2 className="text-sm font-bold text-slate-900">Alterar Minha Senha Atual</h2>
          </div>
          <p className="text-slate-600">
            Atualize a senha da conta em que você está conectado agora sem afetar seu Google Authenticator.
          </p>

          {pwdError && (
            <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl px-3 py-2">{pwdError}</div>
          )}

          <div>
            <label className="block font-semibold text-slate-700 mb-1">Senha atual</label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Digite sua senha atual"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Nova senha (mín. 8)</label>
              <input
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Nova senha forte"
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Confirmar nova senha</label>
              <input
                type="password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Repita a nova senha"
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={changingPwd}
            className="w-full inline-flex items-center justify-center gap-2 bg-slate-900 hover:bg-slate-800 text-white font-semibold py-2.5 rounded-xl transition disabled:opacity-50"
          >
            <KeyRound className="w-4 h-4 text-amber-300" />
            {changingPwd ? "Atualizando senha..." : "Salvar Nova Senha"}
          </button>
        </form>
      </div>

      {/* Card 3: List of all Super Admins */}
      <div className="bg-white border border-slate-200 rounded-2xl shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Users className="w-4 h-4 text-[#0B415D]" />
              Administradores da Plataforma ({activeCount} ativo{activeCount === 1 ? "" : "s"} / {admins.length} total)
            </h2>
            <p className="text-[11px] text-slate-500 mt-0.5">
              Gerencie quem pode acessar o painel Super Admin, redefina MFA em caso de troca de celular ou desative
              contas antigas.
            </p>
          </div>
          <button
            type="button"
            onClick={loadAdmins}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 bg-slate-100 hover:bg-slate-200 px-3 py-1.5 rounded-lg"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Atualizar
          </button>
        </div>

        <div className="divide-y divide-slate-100">
          {admins.map((a) => (
            <div
              key={a.id}
              className="px-5 py-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs"
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-slate-900 text-sm">{a.full_name}</span>
                  {a.is_current_user && (
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-cyan-100 text-[#0B415D]">
                      Você (sessão atual)
                    </span>
                  )}
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                      a.active ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"
                    }`}
                  >
                    {a.active ? "Ativo" : "Desativado"}
                  </span>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                      a.mfa_enrolled ? "bg-slate-100 text-slate-700" : "bg-amber-100 text-amber-900"
                    }`}
                  >
                    {a.mfa_enrolled ? "MFA configurado" : "Aguardando 1º acesso (QR Code)"}
                  </span>
                </div>
                <div className="font-mono text-slate-600">{a.email}</div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {!a.is_current_user ? (
                  <>
                    <button
                      type="button"
                      disabled={busyId === a.id}
                      onClick={() => handleResetCredentials(a, false)}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold bg-white hover:bg-amber-50 text-amber-900 border border-amber-300 px-2.5 py-1.5 rounded-lg transition disabled:opacity-50"
                    >
                      <KeyRound className="w-3.5 h-3.5" />
                      Resetar senha
                    </button>
                    <button
                      type="button"
                      disabled={busyId === a.id}
                      onClick={() => handleResetCredentials(a, true)}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold bg-white hover:bg-slate-100 text-slate-700 border border-slate-300 px-2.5 py-1.5 rounded-lg transition disabled:opacity-50"
                    >
                      <ShieldCheck className="w-3.5 h-3.5" />
                      Resetar MFA
                    </button>
                    <button
                      type="button"
                      disabled={busyId === a.id}
                      onClick={() => handleToggleActive(a)}
                      className={`inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg transition disabled:opacity-50 ${
                        a.active
                          ? "bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200"
                          : "bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200"
                      }`}
                    >
                      {a.active ? <PauseCircle className="w-3.5 h-3.5" /> : <PlayCircle className="w-3.5 h-3.5" />}
                      {a.active ? "Desativar" : "Reativar"}
                    </button>
                  </>
                ) : (
                  <span className="text-[11px] text-slate-400 italic">
                    Conta ativa atual (protegida contra auto-desativação)
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

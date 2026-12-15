"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ExternalLink, KeyRound, Lock, Mail, Shield, ShieldCheck } from "lucide-react";
import { api, AuthUser, LoginChallenge, setStoredAdminToken, setStoredToken } from "@/lib/api";
import MfaSetupBox from "@/components/MfaSetupBox";
import PwaInstallButton from "@/components/PwaInstallButton";

interface Props {
  onAuthenticated: (user: AuthUser) => void;
}

export default function LoginScreen({ onAuthenticated }: Props) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  // Forgot password view state
  const [forgotMode, setForgotMode] = useState(false);
  const [forgotEmail, setForgotEmail] = useState("");
  const [forgotResult, setForgotResult] = useState<{ message: string; dev_reset_url?: string | null } | null>(null);

  const [challenge, setChallenge] = useState<LoginChallenge | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const chal = await api.login(email, password);
      setChallenge(chal);
      setTotpCode("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao autenticar");
    } finally {
      setLoading(false);
    }
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setForgotResult(null);
    setLoading(true);
    try {
      const res = await api.forgotPassword(forgotEmail);
      setForgotResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao solicitar redefinição");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!challenge) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.verifyMfa(challenge.mfa_challenge_token, totpCode);
      if (res.user.is_super_admin) {
        setStoredAdminToken(res.access_token);
        router.push("/admin");
        return;
      }
      setStoredToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Código MFA inválido");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-[#072B3E] via-[#0B415D] to-slate-900 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-2xl overflow-hidden">
        <div className="bg-[#0B415D] text-white px-6 py-6">
          <div className="flex flex-col items-start gap-2.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/logo-full.png" alt="NM Health AI" className="h-10 w-auto object-contain" />
            <p className="text-xs text-cyan-100/90">Portal das Clínicas • Acesso Seguro</p>
          </div>
        </div>

        <div className="p-6 space-y-5">
          {!challenge && !forgotMode && (
            <>
              {error && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                  {error}
                </div>
              )}

              <form onSubmit={handleLogin} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">E-mail corporativo</label>
                  <input
                    type="email"
                    autoComplete="email"
                    placeholder="seu.nome@clinica.com.br"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
                    required
                  />
                </div>
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-semibold text-slate-700">Senha</label>
                    <button
                      type="button"
                      onClick={() => {
                        setForgotMode(true);
                        setForgotEmail(email);
                        setForgotResult(null);
                        setError(null);
                      }}
                      className="text-[11px] font-semibold text-[#0B415D] hover:underline"
                    >
                      Esqueci minha senha
                    </button>
                  </div>
                  <input
                    type="password"
                    autoComplete="current-password"
                    placeholder="Digite sua senha"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
                    required
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading}
                  className="w-full bg-[#0B415D] hover:bg-[#083248] text-white text-sm font-semibold py-2.5 rounded-xl shadow-sm transition flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  <Lock className="w-4 h-4" />
                  {loading ? "Validando credenciais..." : "Entrar na Clínica"}
                </button>
              </form>

              <div className="pt-3 border-t border-slate-100 flex flex-col gap-2 text-center">
                <PwaInstallButton variant="login" />
                <p className="text-[11px] text-slate-500">
                  Acesso exclusivo para clínicas contratantes. Deseja contratar o NM Health AI para sua clínica? Fale com
                  o time comercial Network Machine.
                </p>
                <Link
                  href="/admin"
                  className="inline-flex items-center justify-center gap-1.5 text-[11px] font-medium text-slate-500 hover:text-[#0B415D] transition"
                >
                  <Shield className="w-3 h-3" />
                  Gestor Network Machine (Painel Super Admin)
                </Link>
              </div>
            </>
          )}

          {!challenge && forgotMode && (
            <>
              <div className="space-y-1">
                <h2 className="text-base font-bold text-slate-900">Recuperar acesso</h2>
                <p className="text-xs text-slate-600">
                  Informe o seu e-mail corporativo cadastrado. Geraremos um link seguro de uso único válido por 30
                  minutos para você criar uma nova senha.
                </p>
              </div>

              {error && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                  {error}
                </div>
              )}

              {forgotResult ? (
                <div className="space-y-3">
                  <div className="bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs rounded-xl p-3.5 space-y-2">
                    <p className="font-semibold">{forgotResult.message}</p>
                    {forgotResult.dev_reset_url && (
                      <div className="pt-2 border-t border-emerald-200 space-y-2">
                        <p className="text-[11px] text-emerald-800">
                          Ambiente local (dev): clique abaixo para abrir o link seguro agora:
                        </p>
                        <a
                          href={forgotResult.dev_reset_url}
                          className="inline-flex items-center gap-1.5 bg-[#0B415D] hover:bg-[#083248] text-white text-xs font-semibold px-3 py-2 rounded-lg"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          Abrir página de redefinição
                        </a>
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setForgotMode(false);
                      setForgotResult(null);
                    }}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0B415D] hover:underline"
                  >
                    <ArrowLeft className="w-3.5 h-3.5" />
                    Voltar para o login
                  </button>
                </div>
              ) : (
                <form onSubmit={handleForgotSubmit} className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">E-mail corporativo</label>
                    <input
                      type="email"
                      placeholder="seu.nome@clinica.com.br"
                      value={forgotEmail}
                      onChange={(e) => setForgotEmail(e.target.value)}
                      className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
                      required
                    />
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setForgotMode(false);
                        setError(null);
                      }}
                      className="px-4 py-2.5 text-xs font-medium text-slate-600 bg-slate-100 hover:bg-slate-200 rounded-xl"
                    >
                      Voltar
                    </button>
                    <button
                      type="submit"
                      disabled={loading}
                      className="flex-1 bg-[#0B415D] hover:bg-[#083248] text-white text-sm font-semibold py-2.5 rounded-xl shadow-sm transition flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <Mail className="w-4 h-4" />
                      {loading ? "Gerando link..." : "Enviar link de redefinição"}
                    </button>
                  </div>
                </form>
              )}
            </>
          )}

          {challenge && (
            <>
              <div className="flex items-start gap-3 bg-cyan-50 border border-cyan-200 rounded-xl p-3.5">
                <KeyRound className="w-5 h-5 text-brand-700 shrink-0 mt-0.5" />
                <div className="text-xs text-cyan-950 w-full">
                  <div className="font-bold">Verificação em 2 Etapas (MFA)</div>
                  <p className="mt-0.5">
                    Usuário: <strong>{challenge.user_name}</strong>
                  </p>
                  <MfaSetupBox challenge={challenge} variant="clinic" onFillDevCode={(code) => setTotpCode(code)} />
                </div>
              </div>

              {error && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                  {error}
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
                    className="w-full text-center tracking-[0.4em] font-mono text-lg border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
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
                    disabled={loading || totpCode.length < 6}
                    className="flex-1 bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-semibold py-2.5 rounded-xl shadow-sm transition flex items-center justify-center gap-2 disabled:opacity-50"
                  >
                    <ShieldCheck className="w-4 h-4" />
                    {loading ? "Confirmando MFA..." : "Entrar no Portal"}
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

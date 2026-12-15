"use client";

import React, { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, KeyRound, Lock } from "lucide-react";
import { api } from "@/lib/api";

function ResetPasswordForm() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!token) {
      setError("Token de redefinição ausente. Solicite um novo link na tela de login.");
      return;
    }
    if (newPassword.length < 6) {
      setError("A nova senha deve ter pelo menos 6 caracteres.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("As senhas não conferem.");
      return;
    }
    setLoading(true);
    try {
      const res = await api.resetPassword(token, newPassword);
      setSuccessMsg(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao redefinir senha.");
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
            <p className="text-xs text-cyan-100/90">Redefinição Segura de Senha (Uso Único • 30 min)</p>
          </div>
        </div>

        <div className="p-6 space-y-5">
          {successMsg ? (
            <div className="space-y-4 text-center">
              <div className="w-12 h-12 rounded-full bg-emerald-100 text-emerald-700 flex items-center justify-center mx-auto">
                <CheckCircle2 className="w-6 h-6" />
              </div>
              <div className="space-y-1">
                <h2 className="text-base font-bold text-slate-900">Senha atualizada!</h2>
                <p className="text-xs text-slate-600">{successMsg}</p>
              </div>
              <Link
                href="/"
                className="w-full inline-flex items-center justify-center gap-2 bg-[#0B415D] hover:bg-[#083248] text-white text-sm font-semibold py-2.5 rounded-xl transition"
              >
                <Lock className="w-4 h-4" />
                Ir para o Login
              </Link>
            </div>
          ) : (
            <>
              <div className="flex items-start gap-3 bg-cyan-50 border border-cyan-200 rounded-xl p-3.5 text-xs text-cyan-950">
                <KeyRound className="w-5 h-5 text-[#0B415D] shrink-0 mt-0.5" />
                <div>
                  <div className="font-bold">Crie sua nova senha de acesso</div>
                  <p className="mt-0.5">
                    Após salvar, este link é invalidado automaticamente para sua segurança.
                  </p>
                </div>
              </div>

              {error && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl px-3.5 py-2.5">
                  {error}
                </div>
              )}

              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Nova senha (mín. 6 caracteres)
                  </label>
                  <input
                    type="password"
                    minLength={6}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Digite sua nova senha"
                    className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Confirmar nova senha</label>
                  <input
                    type="password"
                    minLength={6}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Repita a nova senha"
                    className="w-full text-sm border border-slate-300 rounded-xl px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-[#0B415D]"
                    required
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading}
                  className="w-full bg-[#0B415D] hover:bg-[#083248] text-white text-sm font-semibold py-2.5 rounded-xl shadow-sm transition flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  <KeyRound className="w-4 h-4" />
                  {loading ? "Salvando..." : "Salvar Nova Senha"}
                </button>
              </form>

              <div className="text-center pt-1">
                <Link
                  href="/"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-[#0B415D]"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  Voltar para o Login
                </Link>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#0B415D] flex items-center justify-center text-white text-sm">
          Carregando...
        </div>
      }
    >
      <ResetPasswordForm />
    </Suspense>
  );
}

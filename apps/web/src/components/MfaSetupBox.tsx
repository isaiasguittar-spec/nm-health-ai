"use client";

import React, { useEffect, useMemo, useState } from "react";
import QRCode from "qrcode";
import { Check, Copy, QrCode, Smartphone } from "lucide-react";
import { LoginChallenge } from "@/lib/api";

interface Props {
  challenge: LoginChallenge;
  variant?: "clinic" | "admin";
  onFillDevCode: (code: string) => void;
}

export default function MfaSetupBox({ challenge, variant = "clinic", onFillDevCode }: Props) {
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const manualSecret = useMemo(() => {
    if (!challenge.otpauth_uri) return "";
    try {
      return new URL(challenge.otpauth_uri).searchParams.get("secret") || "";
    } catch {
      return "";
    }
  }, [challenge.otpauth_uri]);

  useEffect(() => {
    let active = true;
    if (!challenge.otpauth_uri) {
      setQrDataUrl(null);
      return;
    }
    QRCode.toDataURL(challenge.otpauth_uri, {
      width: 176,
      margin: 1,
      errorCorrectionLevel: "M",
      color: {
        dark: "#0B415D",
        light: "#FFFFFF",
      },
    })
      .then((url) => {
        if (active) setQrDataUrl(url);
      })
      .catch(() => {
        if (active) setQrDataUrl(null);
      });
    return () => {
      active = false;
    };
  }, [challenge.otpauth_uri]);

  const handleCopyKey = async () => {
    if (!manualSecret) return;
    try {
      await navigator.clipboard.writeText(manualSecret);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard fallback ignored; user can still select-all on the code box
    }
  };

  const borderTone = variant === "admin" ? "border-amber-200" : "border-cyan-200";
  const accentText = variant === "admin" ? "text-amber-900" : "text-[#0B415D]";
  const fillBtn = variant === "admin" ? "bg-slate-900 text-white" : "bg-[#0B415D] text-white";

  if (challenge.dev_totp_hint) {
    return (
      <div className={`mt-2 flex items-center justify-between gap-2 bg-white border ${borderTone} rounded-lg px-2.5 py-1.5`}>
        <span>
          Código TOTP (dev):{" "}
          <strong className="font-mono text-slate-900 text-sm">{challenge.dev_totp_hint}</strong>
        </span>
        <button
          type="button"
          onClick={() => onFillDevCode(challenge.dev_totp_hint || "")}
          className={`text-[11px] font-semibold ${fillBtn} px-2 py-0.5 rounded`}
        >
          Preencher
        </button>
      </div>
    );
  }

  // First access (or after MFA reset): show local QR Code + Copy manual key
  if (challenge.otpauth_uri && !challenge.mfa_enrolled) {
    return (
      <div className={`mt-2.5 bg-white border ${borderTone} rounded-xl p-3 space-y-2.5`}>
        <div className={`flex items-center gap-1.5 font-semibold text-xs ${accentText}`}>
          <QrCode className="w-3.5 h-3.5 shrink-0" />
          <span>Primeiro acesso: escaneie no Google Authenticator / Authy</span>
        </div>

        {qrDataUrl && (
          <div className="flex flex-col items-center gap-1.5 py-1">
            <div className="p-2 bg-white border border-slate-200 rounded-xl shadow-sm">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={qrDataUrl} alt="QR Code MFA" className="w-40 h-40 block" />
            </div>
            <p className="text-[11px] text-slate-500 text-center">
              Abra o app autenticador no celular, toque em <strong>+</strong> → <strong>Ler código QR</strong>.
            </p>
          </div>
        )}

        {manualSecret && (
          <div className="space-y-1">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Ou insira a chave manualmente (TOTP baseado no tempo)
            </div>
            <div className="flex items-center gap-1.5">
              <code className="flex-1 font-mono text-[11px] bg-slate-100 px-2 py-1.5 rounded-lg select-all text-slate-900 break-all">
                {manualSecret}
              </code>
              <button
                type="button"
                onClick={handleCopyKey}
                className="shrink-0 inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg bg-[#0B415D] hover:bg-[#083248] text-white transition"
              >
                {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? "Copiada" : "Copiar"}
              </button>
            </div>
          </div>
        )}

        <p className="text-[10px] text-slate-500 leading-relaxed border-t border-slate-100 pt-2">
          Por segurança, este QR Code e a chave desaparecerão automaticamente após você concluir este primeiro acesso.
        </p>
      </div>
    );
  }

  // Already enrolled: never expose the secret again
  return (
    <div className={`mt-2 flex items-start gap-2 bg-white border ${borderTone} rounded-lg px-2.5 py-2 text-[11px] text-slate-600`}>
      <Smartphone className="w-3.5 h-3.5 text-slate-500 shrink-0 mt-0.5" />
      <span>
        Abra o <strong>Google Authenticator</strong> (ou Authy) no seu celular e digite o código de 6 dígitos.{" "}
        {variant === "clinic" && (
          <span className="text-slate-500">Trocou de celular? Peça o reset de MFA ao diretor da clínica.</span>
        )}
      </span>
    </div>
  );
}

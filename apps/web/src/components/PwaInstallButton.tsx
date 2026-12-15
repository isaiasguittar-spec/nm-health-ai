"use client";

import React, { useEffect, useState } from "react";
import { Download, Share, Smartphone, X } from "lucide-react";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
}

interface Props {
  variant?: "header" | "login";
}

export default function PwaInstallButton({ variant = "header" }: Props) {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [isInstalled, setIsInstalled] = useState(false);
  const [isIos, setIsIos] = useState(false);
  const [showIosModal, setShowIosModal] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;

    // Register LGPD-safe Service Worker once
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    const standalone =
      window.matchMedia("(display-mode: standalone)").matches ||
      (window.navigator as Navigator & { standalone?: boolean }).standalone === true;
    if (standalone) {
      setIsInstalled(true);
      return;
    }

    const ua = window.navigator.userAgent || "";
    const iosDevice = /iPhone|iPad|iPod/i.test(ua) && !(window as unknown as { MSStream?: unknown }).MSStream;
    setIsIos(iosDevice);

    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setDeferredPrompt(e as BeforeInstallPromptEvent);
    };
    const onAppInstalled = () => {
      setIsInstalled(true);
      setDeferredPrompt(null);
    };

    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("appinstalled", onAppInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("appinstalled", onAppInstalled);
    };
  }, []);

  if (isInstalled) return null;
  if (!deferredPrompt && !isIos) return null;

  const handleClick = async () => {
    if (deferredPrompt) {
      await deferredPrompt.prompt();
      const choice = await deferredPrompt.userChoice;
      if (choice.outcome === "accepted") {
        setIsInstalled(true);
      }
      setDeferredPrompt(null);
      return;
    }
    if (isIos) {
      setShowIosModal(true);
    }
  };

  return (
    <>
      {variant === "login" ? (
        <button
          type="button"
          onClick={handleClick}
          className="inline-flex items-center justify-center gap-1.5 text-xs font-semibold text-[#0B415D] bg-cyan-50 hover:bg-cyan-100 border border-cyan-200 px-3.5 py-2 rounded-xl transition w-full"
        >
          <Smartphone className="w-3.5 h-3.5" />
          Instalar App NM Health AI (PC ou Celular)
        </button>
      ) : (
        <button
          type="button"
          onClick={handleClick}
          title="Instalar o NM Health AI como aplicativo no computador ou celular"
          className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg bg-teal-500/20 hover:bg-teal-500/30 text-teal-100 border border-teal-300/40 transition whitespace-nowrap"
        >
          <Download className="w-3.5 h-3.5" />
          Instalar App
        </button>
      )}

      {showIosModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white text-slate-900 rounded-2xl shadow-2xl overflow-hidden">
            <div className="bg-[#0B415D] text-white px-5 py-4 flex items-center justify-between">
              <div className="flex items-center gap-2 font-bold text-sm">
                <Smartphone className="w-4 h-4 text-teal-300" />
                Instalar no iPhone / iPad
              </div>
              <button
                type="button"
                onClick={() => setShowIosModal(false)}
                className="text-cyan-100 hover:text-white p-1"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 space-y-3 text-xs text-slate-700 leading-relaxed">
              <p>Para abrir o <strong>NM Health AI</strong> em tela cheia como aplicativo no seu iPhone ou iPad:</p>
              <ol className="list-decimal pl-5 space-y-2">
                <li>
                  Toque no botão <strong>Compartilhar</strong>{" "}
                  <Share className="inline w-3.5 h-3.5 text-[#0B415D] -mt-0.5" /> na barra inferior do Safari.
                </li>
                <li>
                  Role as opções e toque em <strong>&ldquo;Adicionar à Tela de Início&rdquo;</strong>.
                </li>
                <li>
                  Confirme tocando em <strong>Adicionar</strong> no canto superior direito.
                </li>
              </ol>
              <button
                type="button"
                onClick={() => setShowIosModal(false)}
                className="w-full mt-2 bg-[#0B415D] hover:bg-[#083248] text-white font-semibold py-2 rounded-xl"
              >
                Entendi
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCheck,
  FileUp,
  HeartPulse,
  MessageCircle,
  Mic,
  Paperclip,
  Send,
  Sparkles,
  Square,
  UserPlus,
} from "lucide-react";
import { api, SimulatorPhoneGroup, WhatsAppMessageItem } from "@/lib/api";

interface Props {
  onDataChanged: () => void;
  refreshTick: number;
}

function renderMessageWithLinks(text: string) {
  const urlRegex = /(https?:\/\/[^\s]+)/g;
  const parts = text.split(urlRegex);
  return parts.map((part, i) => {
    if (part.match(urlRegex)) {
      return (
        <a
          key={i}
          href={part}
          target="_blank"
          rel="noopener noreferrer"
          className="underline font-semibold text-teal-800 hover:text-teal-950 break-all"
        >
          {part}
        </a>
      );
    }
    return <span key={i}>{part}</span>;
  });
}

export default function WhatsAppSimulator({ onDataChanged, refreshTick }: Props) {
  const [phones, setPhones] = useState<SimulatorPhoneGroup[]>([]);
  const [customPhones, setCustomPhones] = useState<SimulatorPhoneGroup[]>([]);
  const [selectedPhone, setSelectedPhone] = useState<string>("");
  const [messages, setMessages] = useState<WhatsAppMessageItem[]>([]);
  const [sessionState, setSessionState] = useState<{ state: string; handoff_reason?: string | null }>({
    state: "idle",
  });
  const [inputText, setInputText] = useState("");
  const [sending, setSending] = useState(false);
  const [recording, setRecording] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api.getWhatsAppPhones().then((data) => {
      setPhones(data);
      // Remove from customPhones any number that just finished self-registration and now exists in DB
      setCustomPhones((prev) => prev.filter((cp) => !data.some((d) => d.phone_e164 === cp.phone_e164)));
      if (data.length > 0 && !selectedPhone) {
        setSelectedPhone(data[0].phone_e164);
      }
    });
  }, [selectedPhone, refreshTick]);

  const allPhoneGroups = [...phones, ...customPhones];

  const handleSimulateNewNumber = () => {
    const suffix = String(Math.floor(1000 + Math.random() * 8999));
    const freshPhone = `+551197777${suffix}`;
    const entry: SimulatorPhoneGroup = {
      phone_e164: freshPhone,
      patients: [],
    };
    setCustomPhones((prev) => [...prev, entry]);
    setSelectedPhone(freshPhone);
  };

  const loadConversation = async (phone: string) => {
    if (!phone) return;
    const [msgs, sess] = await Promise.all([
      api.getWhatsAppMessages(phone),
      api.getWhatsAppSession(phone),
    ]);
    setMessages(msgs);
    setSessionState(sess);
  };

  useEffect(() => {
    if (selectedPhone) {
      loadConversation(selectedPhone);
    }
  }, [selectedPhone, refreshTick]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleSendText = async (overrideText?: string) => {
    const body = (overrideText ?? inputText).trim();
    if (!body || !selectedPhone || sending) return;
    setSending(true);
    try {
      await api.sendWhatsAppText(selectedPhone, body);
      if (!overrideText) setInputText("");
      await loadConversation(selectedPhone);
      onDataChanged();
    } finally {
      setSending(false);
    }
  };

  const handleSendSyntheticExam = async (scenario: string) => {
    if (!selectedPhone || sending) return;
    setSending(true);
    try {
      await api.sendSyntheticExam(selectedPhone, scenario);
      await loadConversation(selectedPhone);
      onDataChanged();
    } finally {
      setSending(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    if (files.length === 0 || !selectedPhone) return;
    setSending(true);
    try {
      for (const file of files) {
        await api.uploadWhatsAppFile(selectedPhone, file);
      }
      await loadConversation(selectedPhone);
      onDataChanged();
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao enviar arquivo");
    } finally {
      setSending(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleSendAudioPreset = async (transcript: string) => {
    if (!selectedPhone || sending) return;
    setSending(true);
    try {
      await api.sendWhatsAppAudioPreset(selectedPhone, transcript);
      await loadConversation(selectedPhone);
      onDataChanged();
    } finally {
      setSending(false);
    }
  };

  const handleToggleMic = async () => {
    if (!selectedPhone) return;
    if (recording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setRecording(false);
      return;
    }
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      alert("Microfone indisponível neste navegador. Use o botão 'Áudio: Agendar' para simular voz.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      audioChunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(audioChunksRef.current, { type: "audio/webm" });
        setSending(true);
        try {
          await api.uploadWhatsAppAudio(selectedPhone, blob, "gravacao_paciente.webm");
          await loadConversation(selectedPhone);
          onDataChanged();
        } finally {
          setSending(false);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch {
      alert("Permissão de microfone negada. Use o botão 'Áudio: Agendar' para simular uma mensagem de voz.");
    }
  };

  const activeGroup = allPhoneGroups.find((p) => p.phone_e164 === selectedPhone);

  return (
    <div className="flex flex-col h-full bg-white border-l border-slate-200">
      {/* Header */}
      <div className="bg-[#075E54] text-white px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <MessageCircle className="w-5 h-5 text-emerald-200" />
            <div>
              <h2 className="text-sm font-semibold leading-tight">Simulador WhatsApp Paciente</h2>
              <p className="text-[11px] text-emerald-100">Contrato Meta Cloud API • Tempo real</p>
            </div>
          </div>
          <span
            className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
              sessionState.state === "human_handoff"
                ? "bg-amber-400 text-slate-900"
                : "bg-emerald-700 text-emerald-50"
            }`}
          >
            {sessionState.state}
          </span>
        </div>

        {/* Phone selector + New Unknown Number button */}
        <div className="mt-2.5 flex items-center gap-1.5">
          <select
            value={selectedPhone}
            onChange={(e) => setSelectedPhone(e.target.value)}
            className="flex-1 min-w-0 text-xs bg-[#0b4f47] text-white border border-emerald-600/60 rounded-lg px-2.5 py-1.5 focus:outline-none"
          >
            {allPhoneGroups.map((g) => (
              <option key={g.phone_e164} value={g.phone_e164}>
                {g.phone_e164} —{" "}
                {g.patients.length > 0
                  ? g.patients.map((p) => p.full_name).join(" & ")
                  : "Novo contato (sem cadastro)"}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleSimulateNewNumber}
            title="Simular paciente novo sem cadastro"
            className="inline-flex items-center gap-1 text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1.5 rounded-lg shrink-0 transition"
          >
            <UserPlus className="w-3.5 h-3.5" />
            Novo nº
          </button>
        </div>
        {activeGroup && activeGroup.patients.length > 1 && (
          <p className="text-[10px] text-emerald-100 mt-1">
            Telefone familiar compartilhado ({activeGroup.patients.length} pacientes vinculados)
          </p>
        )}
        {activeGroup && activeGroup.patients.length === 0 && (
          <p className="text-[10px] text-amber-200 mt-1">
            Número sem cadastro — envie &quot;Oi&quot; para testar o auto-cadastro guiado (LGPD)!
          </p>
        )}
      </div>

      {/* Handoff alert */}
      {sessionState.state === "human_handoff" && (
        <div className="bg-amber-50 border-b border-amber-200 px-3 py-2 flex items-start gap-2 text-xs text-amber-900">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
          <div>
            <span className="font-semibold">Transferido para humano:</span>{" "}
            {sessionState.handoff_reason || "Guardrail de segurança ativado."}
          </div>
        </div>
      )}

      {/* Quick Demo Action Strip */}
      <div className="bg-slate-50 border-b border-slate-200 px-3 py-2 flex flex-wrap gap-1.5">
        <button
          onClick={() => handleSendSyntheticExam("endocrino_recente")}
          disabled={sending}
          className="inline-flex items-center gap-1 text-[11px] font-medium bg-brand-700 hover:bg-brand-800 text-white px-2.5 py-1 rounded-md transition disabled:opacity-50"
        >
          <Sparkles className="w-3.5 h-3.5" />
          Enviar PDF Exame Sintético
        </button>
        <button
          onClick={() => fileInputRef.current?.click()}
          disabled={sending}
          className="inline-flex items-center gap-1 text-[11px] font-medium bg-white hover:bg-slate-100 text-slate-700 border border-slate-300 px-2.5 py-1 rounded-md transition disabled:opacity-50"
        >
          <FileUp className="w-3.5 h-3.5" />
          Subir PDF/Foto
        </button>
        <button
          onClick={() => handleSendText("pressão 13 por 8 manhã")}
          disabled={sending}
          className="inline-flex items-center gap-1 text-[11px] font-medium bg-cyan-50 hover:bg-cyan-100 text-cyan-800 border border-cyan-200 px-2 py-1 rounded-md transition disabled:opacity-50"
        >
          <HeartPulse className="w-3.5 h-3.5" />
          PA 13x8
        </button>
        <button
          onClick={() => handleSendAudioPreset("oi, queria agendar consulta")}
          disabled={sending}
          className="inline-flex items-center gap-1 text-[11px] font-medium bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 px-2 py-1 rounded-md transition disabled:opacity-50"
        >
          <Mic className="w-3.5 h-3.5" />
          Áudio: Agendar
        </button>
        <button
          onClick={() => handleSendText("Trocar médico")}
          disabled={sending}
          className="inline-flex items-center gap-1 text-[11px] font-medium bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-200 px-2 py-1 rounded-md transition disabled:opacity-50"
        >
          Trocar médico
        </button>
        <button
          onClick={() => handleSendText("Estou com dor no peito forte")}
          disabled={sending}
          className="inline-flex items-center gap-1 text-[11px] font-medium bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 px-2 py-1 rounded-md transition disabled:opacity-50"
        >
          Testar Guardrail
        </button>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept="application/pdf,.pdf,image/*"
          onChange={handleFileUpload}
          className="hidden"
        />
      </div>

      {/* Chat Messages */}
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2.5 bg-[#ECE5DD]">
        {messages.map((m) => {
          const isPatient = m.direction === "inbound";
          return (
            <div key={m.id} className={`flex flex-col ${isPatient ? "items-end" : "items-start"}`}>
              <div
                className={`max-w-[88%] rounded-xl px-3 py-2 text-xs shadow-sm whitespace-pre-wrap leading-relaxed ${
                  isPatient
                    ? "bg-[#DCF8C6] text-slate-900 rounded-tr-none"
                    : "bg-white text-slate-800 rounded-tl-none"
                }`}
              >
                {renderMessageWithLinks(m.body_text)}
                <div className="flex items-center justify-end gap-1 mt-1 text-[10px] text-slate-500">
                  <span>
                    {new Date(m.created_at).toLocaleTimeString("pt-BR", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                  {!isPatient && <CheckCheck className="w-3 h-3 text-sky-500" />}
                </div>
              </div>

              {!isPatient && m.quick_replies && m.quick_replies.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-1.5 max-w-[92%]">
                  {m.quick_replies.map((qr, idx) => (
                    <button
                      key={`${m.id}-qr-${idx}`}
                      onClick={() => {
                        if (qr.toLowerCase().includes("enviar exame")) {
                          fileInputRef.current?.click();
                        } else {
                          handleSendText(qr);
                        }
                      }}
                      disabled={sending}
                      className="text-[11px] font-medium bg-white hover:bg-emerald-50 text-[#075E54] border border-emerald-300 px-2.5 py-1 rounded-full shadow-sm transition"
                    >
                      {qr}
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSendText();
        }}
        className="p-2.5 bg-slate-100 border-t border-slate-200 flex items-center gap-2"
      >
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          title="Anexar exame PDF ou foto"
          className="p-2 text-slate-500 hover:text-slate-700 hover:bg-slate-200 rounded-full transition"
        >
          <Paperclip className="w-4 h-4" />
        </button>
        <input
          type="text"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          placeholder="Digite como paciente (ex: Agendar consulta)..."
          className="flex-1 text-xs bg-white border border-slate-300 rounded-full px-3.5 py-2 focus:outline-none focus:ring-2 focus:ring-brand-600"
        />
        <button
          type="button"
          onClick={handleToggleMic}
          title={recording ? "Parar e enviar áudio" : "Gravar áudio real pelo microfone"}
          className={`p-2 rounded-full transition ${
            recording
              ? "bg-rose-600 text-white animate-pulse"
              : "text-slate-500 hover:text-slate-700 hover:bg-slate-200"
          }`}
        >
          {recording ? <Square className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
        </button>
        <button
          type="submit"
          disabled={sending || !inputText.trim()}
          className="p-2 bg-[#075E54] hover:bg-[#054c44] text-white rounded-full transition disabled:opacity-40"
        >
          <Send className="w-4 h-4" />
        </button>
      </form>
    </div>
  );
}

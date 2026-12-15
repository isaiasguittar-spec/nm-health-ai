"use client";

import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Bot, CheckCircle2, Headphones, Mic, Send, UserCheck } from "lucide-react";
import { api, AuthUser, InboxConversationItem, WhatsAppMessageItem } from "@/lib/api";

interface Props {
  user: AuthUser;
  conversations: InboxConversationItem[];
  refreshTick: number;
  onRefresh: () => void;
}

const QUICK_STAFF_REPLIES = [
  "Olá! Aqui é da recepção da clínica. Como posso ajudar você hoje?",
  "Recebemos sua mensagem e já encaminhei para o médico avaliar. Retorno em breve!",
  "Perfeito! Qualquer outra dúvida, estou à disposição por aqui.",
];

export default function HumanInboxPanel({ user, conversations, refreshTick, onRefresh }: Props) {
  const [selectedPhone, setSelectedPhone] = useState<string>(conversations[0]?.phone_e164 || "");
  const [messages, setMessages] = useState<WhatsAppMessageItem[]>([]);
  const [replyText, setReplyText] = useState("");
  const [sending, setSending] = useState(false);
  const [resolving, setResolving] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (conversations.length > 0 && !conversations.some((c) => c.phone_e164 === selectedPhone)) {
      setSelectedPhone(conversations[0].phone_e164);
    }
  }, [conversations, selectedPhone]);

  useEffect(() => {
    if (!selectedPhone) return;
    api.getWhatsAppMessages(selectedPhone).then(setMessages);
  }, [selectedPhone, refreshTick]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const activeConv = conversations.find((c) => c.phone_e164 === selectedPhone);

  const handleSendReply = async (e?: React.FormEvent, overrideText?: string) => {
    if (e) e.preventDefault();
    const body = (overrideText ?? replyText).trim();
    if (!body || !selectedPhone || sending) return;
    setSending(true);
    try {
      await api.replyInboxConversation(selectedPhone, body);
      if (!overrideText) setReplyText("");
      const updated = await api.getWhatsAppMessages(selectedPhone);
      setMessages(updated);
      onRefresh();
    } finally {
      setSending(false);
    }
  };

  const handleResolve = async () => {
    if (!selectedPhone || resolving) return;
    setResolving(true);
    try {
      await api.resolveInboxHandoff(
        selectedPhone,
        "Atendimento humano encerrado! Nosso assistente automático voltou a ficar disponível 24h por aqui."
      );
      const updated = await api.getWhatsAppMessages(selectedPhone);
      setMessages(updated);
      onRefresh();
    } finally {
      setResolving(false);
    }
  };

  const pendingCount = conversations.filter((c) => c.needs_human).length;

  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden flex flex-col min-h-[620px]">
      {/* Header */}
      <div className="px-5 py-4 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-brand-700 text-white flex items-center justify-center">
            <Headphones className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-slate-900">Inbox de Atendimento Humano (WhatsApp da Clínica)</h2>
            <p className="text-xs text-slate-500">
              Respondendo como <strong>{user.full_name}</strong> • Todas as respostas são auditadas na LGPD
            </p>
          </div>
        </div>
        <span
          className={`text-xs font-bold px-3 py-1 rounded-full ${
            pendingCount > 0 ? "bg-amber-100 text-amber-900 border border-amber-300" : "bg-emerald-100 text-emerald-800"
          }`}
        >
          {pendingCount > 0 ? `${pendingCount} aguardando humano` : "Fila humana zerada"}
        </span>
      </div>

      {/* Body Split */}
      <div className="flex-1 grid grid-cols-1 md:grid-cols-12 min-h-[540px]">
        {/* Conversations List */}
        <div className="md:col-span-4 border-b md:border-b-0 md:border-r border-slate-200 overflow-y-auto divide-y divide-slate-100">
          {conversations.map((conv) => (
            <button
              key={conv.phone_e164}
              onClick={() => setSelectedPhone(conv.phone_e164)}
              className={`w-full text-left p-3.5 transition ${
                conv.phone_e164 === selectedPhone ? "bg-brand-50/70" : "hover:bg-slate-50"
              }`}
            >
              <div className="flex items-center justify-between gap-1.5">
                <span className="text-xs font-bold text-slate-900 truncate">
                  {conv.patient_names.join(" & ")}
                </span>
                {conv.needs_human ? (
                  <span className="inline-flex items-center gap-1 text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300 px-1.5 py-0.5 rounded-full shrink-0">
                    <AlertTriangle className="w-3 h-3" /> Humano
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[10px] font-medium bg-emerald-50 text-emerald-700 px-1.5 py-0.5 rounded-full shrink-0">
                    <Bot className="w-3 h-3" /> Bot
                  </span>
                )}
              </div>
              <div className="text-[11px] font-mono text-slate-500 mt-0.5">{conv.phone_e164}</div>
              {conv.handoff_reason && (
                <div className="text-[11px] font-medium text-amber-800 bg-amber-50 rounded px-2 py-1 mt-1.5">
                  Motivo: {conv.handoff_reason}
                </div>
              )}
              <p className="text-[11px] text-slate-600 truncate mt-1.5">{conv.last_message_text || "Sem mensagens"}</p>
            </button>
          ))}
        </div>

        {/* Active Conversation Thread */}
        <div className="md:col-span-8 flex flex-col">
          {activeConv ? (
            <>
              <div className="px-4 py-3 border-b border-slate-200 bg-white flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-bold text-slate-900">{activeConv.patient_names.join(" & ")}</div>
                  <div className="text-[11px] text-slate-500 font-mono">
                    {activeConv.phone_e164} • Estado: <strong>{activeConv.state}</strong>
                  </div>
                </div>

                {activeConv.needs_human ? (
                  <button
                    onClick={handleResolve}
                    disabled={resolving}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold bg-emerald-700 hover:bg-emerald-800 text-white px-3 py-1.5 rounded-lg transition disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {resolving ? "Devolvendo..." : "Devolver para Automação (Bot)"}
                  </button>
                ) : (
                  <span className="inline-flex items-center gap-1 text-xs text-emerald-700 bg-emerald-50 border border-emerald-200 px-2.5 py-1 rounded-lg">
                    <Bot className="w-3.5 h-3.5" />
                    Bot ativo (enviar resposta abaixo assume o atendimento)
                  </span>
                )}
              </div>

              <div className="flex-1 overflow-y-auto p-4 space-y-2.5 bg-slate-50 max-h-[380px]">
                {messages.map((m) => {
                  const isPatient = m.direction === "inbound";
                  return (
                    <div key={m.id} className={`flex flex-col ${isPatient ? "items-start" : "items-end"}`}>
                      <div
                        className={`max-w-[85%] rounded-xl px-3.5 py-2 text-xs shadow-sm whitespace-pre-wrap leading-relaxed ${
                          isPatient
                            ? "bg-white border border-slate-200 text-slate-900 rounded-tl-none"
                            : "bg-brand-700 text-white rounded-tr-none"
                        }`}
                      >
                        {m.message_type === "audio" && (
                          <div className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-brand-700 bg-brand-50 px-2 py-0.5 rounded mb-1">
                            <Mic className="w-3 h-3" /> Mensagem de Voz
                          </div>
                        )}
                        <div>{m.body_text}</div>
                        <div className={`text-[10px] mt-1 text-right ${isPatient ? "text-slate-400" : "text-cyan-100"}`}>
                          {new Date(m.created_at).toLocaleTimeString("pt-BR", {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </div>
                      </div>
                    </div>
                  );
                })}
                <div ref={bottomRef} />
              </div>

              {/* Staff Quick Replies */}
              <div className="px-3.5 py-2 bg-white border-t border-slate-200 flex flex-wrap gap-1.5">
                {QUICK_STAFF_REPLIES.map((qr, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => handleSendReply(undefined, qr)}
                    disabled={sending}
                    className="text-[11px] bg-slate-100 hover:bg-brand-50 hover:text-brand-800 text-slate-700 border border-slate-200 px-2.5 py-1 rounded-full transition"
                  >
                    {qr.slice(0, 46)}...
                  </button>
                ))}
              </div>

              {/* Staff Input */}
              <form
                onSubmit={handleSendReply}
                className="p-3 bg-white border-t border-slate-200 flex items-center gap-2"
              >
                <UserCheck className="w-4 h-4 text-brand-700 shrink-0" />
                <input
                  type="text"
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Responder diretamente ao WhatsApp do paciente..."
                  className="flex-1 text-xs border border-slate-300 rounded-xl px-3.5 py-2 focus:outline-none focus:ring-2 focus:ring-brand-600"
                />
                <button
                  type="submit"
                  disabled={sending || !replyText.trim()}
                  className="inline-flex items-center gap-1.5 bg-brand-700 hover:bg-brand-800 text-white text-xs font-semibold px-4 py-2 rounded-xl transition disabled:opacity-40"
                >
                  <Send className="w-3.5 h-3.5" />
                  Enviar
                </button>
              </form>
            </>
          ) : (
            <div className="p-10 text-center text-sm text-slate-500">Selecione uma conversa à esquerda.</div>
          )}
        </div>
      </div>
    </div>
  );
}

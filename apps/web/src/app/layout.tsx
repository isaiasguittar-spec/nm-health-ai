import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NM Health AI — Portal Médico & Continuidade WhatsApp",
  description:
    "Plataforma de produtividade médica integrada ao WhatsApp: agendamento automático, exames na ficha do paciente, prescrição detalhada e retorno programado.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body className="antialiased min-h-screen bg-slate-50 text-slate-900">{children}</body>
    </html>
  );
}

import type { Metadata, Viewport } from "next";
import "./globals.css";

export const viewport: Viewport = {
  themeColor: "#0B415D",
  width: "device-width",
  initialScale: 1,
};

export const metadata: Metadata = {
  title: "NM Health AI — Portal Médico & Continuidade WhatsApp",
  description:
    "Plataforma de produtividade médica integrada ao WhatsApp: agendamento automático, exames na ficha do paciente, prescrição detalhada e retorno programado.",
  manifest: "/manifest.webmanifest",
  applicationName: "NM Health AI",
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "NM Health AI",
  },
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/favicon-32x32.png", sizes: "32x32", type: "image/png" },
      { url: "/favicon-16x16.png", sizes: "16x16", type: "image/png" },
      { url: "/favicon.ico", sizes: "any" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body className="antialiased min-h-screen bg-slate-50 text-slate-900">{children}</body>
    </html>
  );
}

import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import Sidebar from "@/components/Sidebar";
import { DEMO } from "@/lib/demo";
import { THEME_SCRIPT } from "@/lib/theme";

const sans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const mono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "VeriAnvil", template: "%s · VeriAnvil" },
  description: "Test the tests. Trust the results. Independent quality assurance for AI benchmarks, datasets and verifiers.",
  applicationName: "VeriAnvil",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body className="flex min-h-screen flex-col md:flex-row">
        <a href="#main" className="skip-link rounded-md border border-line bg-panel px-3 py-2">Skip to content</a>
        <Sidebar />
        <main id="main" className="min-w-0 flex-1">
          {DEMO && <p role="note" className="border-b border-line bg-subtle px-4 py-2 text-xs text-muted md:px-8">Public demo: synthetic sample data, read-only, no backend. Model results are simulated by a mock provider. Real research results are on the Research page.</p>}
          {children}
        </main>
      </body>
    </html>
  );
}

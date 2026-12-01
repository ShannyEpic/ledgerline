import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";
import { Nav } from "@/components/nav";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Ledgerline",
  description: "Portfolio-company reports in, standardized, source-cited KPIs out.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full bg-canvas text-ink">
        <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col bg-sidebar px-3 py-5 md:flex">
          <Link href="/" className="mb-8 flex items-center gap-2 px-3">
            <span className="flex h-7 w-7 items-center justify-center rounded bg-brand text-sm font-bold text-white">
              L
            </span>
            <span className="text-base font-semibold text-white">Ledgerline</span>
          </Link>
          <Suspense>
            <Nav />
          </Suspense>
          <div className="mt-auto px-3 text-xs text-slate-400">
            Reports → standardized KPIs
          </div>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center gap-3 border-b border-line bg-surface px-4 py-3 md:hidden">
            <span className="font-semibold">Ledgerline</span>
            <Suspense>
              <MobileNav />
            </Suspense>
          </header>
          <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 md:px-8">{children}</main>
        </div>
      </body>
    </html>
  );
}

function MobileNav() {
  return (
    <nav className="flex gap-3 text-sm text-muted">
      <Link href="/">Dashboard</Link>
      <Link href="/companies">Companies</Link>
      <Link href="/documents">Docs</Link>
      <Link href="/review">Review</Link>
    </nav>
  );
}

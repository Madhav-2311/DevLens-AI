import Link from "next/link";

export function BrandMark() {
  return (
    <span className="inline-flex items-center gap-2.5">
      <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-teal-700 text-xs font-bold tracking-tight text-white shadow-xs">
        DL
      </span>
      <span className="text-lg font-semibold tracking-tight text-slate-900">
        DevLens<span className="text-teal-700">.ai</span>
      </span>
    </span>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-6 py-8 text-sm text-slate-500 sm:flex-row">
        <div className="flex items-center gap-3">
          <BrandMark />
          <span className="hidden text-slate-300 sm:inline">|</span>
          <span className="hidden text-xs text-slate-500 sm:inline">
            Codebase Intelligence &amp; Static Analysis
          </span>
        </div>

        <nav className="flex flex-wrap items-center gap-6 text-xs font-medium text-slate-600">
          <Link href="/" className="hover:text-teal-700 transition">
            Home
          </Link>
          <Link href="/dashboard" className="hover:text-teal-700 transition">
            Dashboard
          </Link>
          <Link href="/privacy" className="hover:text-teal-700 transition">
            Privacy Policy
          </Link>
          <Link href="/terms" className="hover:text-teal-700 transition">
            Terms &amp; Conditions
          </Link>
        </nav>
      </div>
      <div className="border-t border-slate-100 py-3 text-center text-[11px] text-slate-400">
        © 2026 DevLens AI. Built for analyzing public software repositories.
      </div>
    </footer>
  );
}

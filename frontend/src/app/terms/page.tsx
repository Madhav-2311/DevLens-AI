import type { Metadata } from "next";
import Link from "next/link";

import { BrandMark, SiteFooter } from "@/components/SiteFooter";

export const metadata: Metadata = {
  title: "Terms & Conditions — DevLens AI",
  description:
    "Terms and conditions governing the use of DevLens AI for public repository analysis, static scanning, and AI-assisted documentation.",
};

export default function TermsPage() {
  return (
    <div className="min-h-screen flex flex-col bg-[#f7f8fa] text-slate-900">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Link href="/" className="hover:opacity-90 transition">
            <BrandMark />
          </Link>
          <div className="flex items-center gap-5 text-sm font-medium text-slate-600">
            <Link href="/dashboard" className="hover:text-teal-700 transition">
              Dashboard
            </Link>
            <Link href="/privacy" className="hover:text-teal-700 transition">
              Privacy
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-3xl flex-1 px-6 py-14">
        <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-xs sm:p-10">
          <p className="text-xs font-semibold uppercase tracking-wider text-teal-700">
            Legal
          </p>
          <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-900">
            Terms &amp; Conditions
          </h1>
          <p className="mt-2 text-sm text-slate-500">
            Last updated: December 24, 2026
          </p>

          <div className="mt-8 space-y-7 text-sm leading-6 text-slate-700">
            <section>
              <h2 className="text-base font-semibold text-slate-900">
                1. Acceptance of Terms
              </h2>
              <p className="mt-2">
                By accessing or using DevLens AI, you agree to be bound by these
                Terms &amp; Conditions and our{" "}
                <Link
                  href="/privacy"
                  className="font-medium text-teal-700 underline hover:text-teal-800"
                >
                  Privacy Policy
                </Link>
                . If you do not agree, do not use the application.
              </p>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                2. Permitted Use &amp; Public Repositories Only
              </h2>
              <p className="mt-2">
                DevLens AI is designed to inspect, index, and analyze publicly
                accessible GitHub repositories. You agree that you will:
              </p>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li>
                  Only analyze repositories you own or have permission to review.
                </li>
                <li>
                  Not attempt to bypass authentication, access controls, rate
                  limits, or private-repository restrictions.
                </li>
                <li>
                  Not use DevLens AI to scrape GitHub aggressively, distribute
                  malware, or violate GitHub&apos;s Terms of Service.
                </li>
              </ul>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                3. AI-Generated Output Disclaimer
              </h2>
              <p className="mt-2">
                Responses from AI Chat, architecture summaries, and generated
                documentation are produced using Google Gemini grounded in
                retrieved code snippets. While DevLens AI cites exact file paths
                and line numbers, AI outputs may still contain inaccuracies or
                omissions. Always verify findings and code recommendations before
                applying them to production software.
              </p>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                4. Static Analysis Limitations
              </h2>
              <p className="mt-2">
                Automated security, duplication, and maintainability checks are
                provided as advisory engineering aids. A clean scan does not
                guarantee that a repository is free of vulnerabilities, bugs, or
                license compliance issues.
              </p>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                5. Intellectual Property
              </h2>
              <p className="mt-2">
                All analyzed repository source code remains the property of its
                respective authors and licensors. Using DevLens AI grants no
                ownership rights over third-party repositories.
              </p>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                6. Service Availability &amp; Liability
              </h2>
              <p className="mt-2">
                DevLens AI is provided on an &ldquo;as is&rdquo; and &ldquo;as
                available&rdquo; basis without warranties of any kind. We are not
                liable for API quota exhaustion, third-party outages (including
                GitHub or Google Gemini), data loss, or damages arising from
                reliance on generated analysis results.
              </p>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                7. Changes to These Terms
              </h2>
              <p className="mt-2">
                We may update these Terms &amp; Conditions as DevLens AI evolves.
                Continued use of the application after updates are posted
                constitutes acceptance of the revised terms.
              </p>
            </section>
          </div>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}

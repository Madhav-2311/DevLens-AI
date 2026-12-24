import type { Metadata } from "next";
import Link from "next/link";

import { BrandMark, SiteFooter } from "@/components/SiteFooter";

export const metadata: Metadata = {
  title: "Privacy Policy — DevLens AI",
  description:
    "Learn how DevLens AI handles GitHub OAuth sessions, cloned public repositories, embeddings, cookies, and AI requests.",
};

export default function PrivacyPage() {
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
            <Link href="/terms" className="hover:text-teal-700 transition">
              Terms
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
            Privacy Policy
          </h1>
          <p className="mt-2 text-sm text-slate-500">
            Last updated: December 24, 2026
          </p>

          <div className="mt-8 space-y-7 text-sm leading-6 text-slate-700">
            <section>
              <h2 className="text-base font-semibold text-slate-900">
                1. What DevLens AI Collects
              </h2>
              <p className="mt-2">
                When you use DevLens AI, we only process the information required
                to provide repository analysis features:
              </p>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li>
                  <strong>GitHub OAuth Account Details:</strong> If you choose to
                  connect GitHub, we request the{" "}
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
                    read:user public_repo
                  </code>{" "}
                  scope. We store your GitHub username and access token on the
                  backend linked to an opaque session identifier.
                </li>
                <li>
                  <strong>Public Repository Source Code:</strong> Only public
                  GitHub repositories may be cloned. Private repositories are
                  explicitly blocked by the current configuration.
                </li>
                <li>
                  <strong>Indexed Metadata &amp; Embeddings:</strong> Extracted
                  file paths, language counts, symbols, code chunks, and vector
                  embeddings are stored locally in SQLite and Chroma to power
                  search, static analysis, and AI chat.
                </li>
              </ul>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                2. Cookies &amp; Local Browser Storage
              </h2>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li>
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
                    devlens_session
                  </code>{" "}
                  (HTTP-only): Identifies your signed-in DevLens AI session.
                </li>
                <li>
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
                    oauth_state
                  </code>{" "}
                  (HTTP-only, short-lived): Protects the GitHub OAuth callback
                  against CSRF attacks.
                </li>
                <li>
                  <strong>Local Storage:</strong> Chat history is stored per
                  repository in your browser&apos;s{" "}
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
                    localStorage
                  </code>{" "}
                  so conversations stay separated between repositories. You can
                  clear it anytime using the <strong>Clear Chat</strong> button.
                </li>
              </ul>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                3. Third-Party Services
              </h2>
              <p className="mt-2">
                DevLens AI integrates with the following external services when
                you invoke related features:
              </p>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li>
                  <strong>GitHub API &amp; Git:</strong> Used to verify account
                  identity, list repositories you own, and shallow-clone public
                  repositories.
                </li>
                <li>
                  <strong>Google Gemini API:</strong> When you click{" "}
                  <strong>Build Embeddings</strong>, ask a question in{" "}
                  <strong>AI Chat</strong>, or run{" "}
                  <strong>Generate AI Summary / Generate Docs</strong>, relevant
                  code snippets or metadata are sent to Google Gemini for
                  embeddings and response generation.
                </li>
              </ul>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                4. Data Retention &amp; Deletion
              </h2>
              <p className="mt-2">
                You are in control of your local workspace data:
              </p>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li>
                  Clicking <strong>Sign out</strong> deletes your DevLens AI
                  session record and clears session cookies.
                </li>
                <li>
                  Clicking <strong>Delete</strong> on a cloned repository removes
                  the local Git checkout, its SQLite index records, and its
                  Chroma vector collection.
                </li>
              </ul>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                5. Security Practices
              </h2>
              <p className="mt-2">
                API keys and OAuth secrets remain strictly on the backend and are
                never exposed to the browser. Interactive API docs are disabled
                by default, and API responses enforce standard security headers
                such as <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">nosniff</code>{" "}
                and <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">no-store</code>.
                Do not upload or point DevLens AI at confidential credentials or
                private company source code unless deployed with dedicated
                enterprise controls.
              </p>
            </section>

            <section>
              <h2 className="text-base font-semibold text-slate-900">
                6. Contact
              </h2>
              <p className="mt-2">
                If you have questions about this Privacy Policy or how data is
                handled in your deployment of DevLens AI, contact the workspace
                administrator or repository maintainer.
              </p>
            </section>
          </div>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}

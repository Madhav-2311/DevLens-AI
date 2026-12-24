"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { BrandMark, SiteFooter } from "@/components/SiteFooter";
import { API_BASE_URL, readApiError } from "@/lib/api";

function parseGitHubRepo(raw: string): { owner: string; repo: string } | null {
  const cleaned = raw
    .trim()
    .replace(/^https?:\/\/(?:www\.)?github\.com\//i, "")
    .replace(/\.git$/i, "")
    .replace(/^\/+|\/+$/g, "");
  const parts = cleaned.split("/");
  if (parts.length < 2 || !parts[0] || !parts[1]) return null;
  return { owner: parts[0], repo: parts[1] };
}

function SignedOutBanner() {
  const params = useSearchParams();
  if (params.get("signed_out") !== "1") return null;

  return (
    <div className="mb-8 w-full max-w-2xl rounded-xl border border-amber-200 bg-amber-50 px-5 py-4 text-left text-xs text-amber-900 shadow-xs">
      <p className="font-semibold">You are signed out of DevLens AI.</p>
      <p className="mt-1 text-amber-800">
        GitHub keeps its own login cookie on{" "}
        <span className="font-mono">github.com</span>. To switch accounts and
        return directly to the DevLens AI cloning page:
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <a
          href="https://github.com/logout"
          target="_blank"
          rel="noreferrer"
          className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 font-medium text-amber-900 hover:bg-amber-100 transition"
        >
          1. Sign out of GitHub ↗
        </a>
        <a
          href={`${API_BASE_URL}/api/github/login`}
          className="rounded-lg bg-teal-700 px-3 py-1.5 font-semibold text-white hover:bg-teal-800 transition"
        >
          2. Connect GitHub →
        </a>
      </div>
      <p className="mt-2 text-[11px] text-amber-700">
        Close the GitHub tab after signing out — Step 2 signs you in and
        redirects straight back to DevLens AI.
      </p>
    </div>
  );
}

const FEATURES = [
  {
    title: "Repository Explorer & Symbols",
    body: "Browse directory trees, inspect line-numbered source files, and jump directly to classes, functions, methods, and imports.",
  },
  {
    title: "Security & Quality Scanning",
    body: "Detect hardcoded secrets, unsafe HTML or eval sinks, SQL formatting, wildcard CORS, large files, and duplicate code blocks.",
  },
  {
    title: "Dependency & Impact Analysis",
    body: "Inspect package manifests, module boundaries, and transitive reverse dependents before modifying core files.",
  },
  {
    title: "Grounded Semantic Search & Chat",
    body: "Ask questions in plain English backed by Chroma vector retrieval and exact file-and-line citations via Gemini.",
  },
];

const ROTATING_PHRASES = [
  "with clarity and precision.",
  "down to every symbol.",
  "before your next commit.",
  "without reading every file.",
];

const WORKFLOW = [
  { step: "01", label: "Connect or paste", detail: "Public GitHub URL or OAuth" },
  { step: "02", label: "Clone & index", detail: "Languages, AST symbols, chunks" },
  { step: "03", label: "Inspect & scan", detail: "Security, duplication, impact" },
  { step: "04", label: "Ask & document", detail: "Cited Q&A & README export" },
];

export default function Home() {
  const router = useRouter();
  const [repoInput, setRepoInput] = useState("");
  const [cloning, setCloning] = useState(false);
  const [cloneError, setCloneError] = useState("");
  const [githubLogin, setGithubLogin] = useState<string | null>(null);
  const [phraseIndex, setPhraseIndex] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setPhraseIndex((prev) => (prev + 1) % ROTATING_PHRASES.length);
    }, 3200);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function init() {
      try {
        const response = await fetch(`${API_BASE_URL}/api/github/session`, {
          credentials: "include",
        });
        if (!response.ok || cancelled) return;
        const data = await response.json();
        if (!cancelled) {
          setGithubLogin(data.authenticated ? data.github_login : null);
        }
      } catch {
        // Ignore when backend is offline.
      }
    }
    void init();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleQuickClone(event: FormEvent) {
    event.preventDefault();
    setCloneError("");
    const parsed = parseGitHubRepo(repoInput);
    if (!parsed) {
      setCloneError(
        "Enter a public GitHub repository URL or owner/repo (e.g., octocat/Hello-World)."
      );
      return;
    }

    setCloning(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/repositories/clone`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ owner: parsed.owner, repo: parsed.repo, reclone: false }),
      });

      if (response.status === 409) {
        router.push(
          `/explorer?owner=${encodeURIComponent(parsed.owner)}&repo=${encodeURIComponent(parsed.repo)}`
        );
        return;
      }

      if (!response.ok) {
        throw new Error(await readApiError(response));
      }

      const data = await response.json();
      router.push(
        `/explorer?owner=${encodeURIComponent(data.owner)}&repo=${encodeURIComponent(data.repo)}`
      );
    } catch (err) {
      setCloneError(err instanceof Error ? err.message : "Unable to clone repository.");
    } finally {
      setCloning(false);
    }
  }

  async function handleLogout() {
    await fetch(`${API_BASE_URL}/api/github/logout`, {
      method: "POST",
      credentials: "include",
    });
    setGithubLogin(null);
    router.push("/?signed_out=1");
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#f7f8fa] text-slate-900">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Link href="/" className="hover:opacity-90 transition">
            <BrandMark />
          </Link>

          <nav className="flex items-center gap-5 text-sm font-medium text-slate-600">
            <Link href="/dashboard" className="hover:text-teal-700 transition">
              Dashboard
            </Link>
            <Link href="/privacy" className="hidden sm:inline hover:text-teal-700 transition">
              Privacy
            </Link>
            <Link href="/terms" className="hidden sm:inline hover:text-teal-700 transition">
              Terms
            </Link>
            {githubLogin ? (
              <div className="flex items-center gap-2.5">
                <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-mono text-slate-700">
                  @{githubLogin}
                </span>
                <button
                  onClick={handleLogout}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 transition cursor-pointer"
                >
                  Sign out
                </button>
              </div>
            ) : (
              <a
                href={`${API_BASE_URL}/api/github/login`}
                className="rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 transition"
              >
                Connect GitHub
              </a>
            )}
          </nav>
        </div>
      </header>

      <main className="flex-1">
        <section className="bg-subtle-grid border-b border-slate-200">
          <div className="mx-auto flex max-w-5xl flex-col items-center px-6 py-20 text-center sm:py-24">
            <Suspense fallback={null}>
              <SignedOutBanner />
            </Suspense>

            <span className="dl-reveal inline-flex items-center gap-2 rounded-full border border-teal-200 bg-teal-50 px-3.5 py-1 text-xs font-semibold text-teal-800">
              <span className="h-1.5 w-1.5 rounded-full bg-teal-600" />
              Repository Intelligence Workbench
            </span>

            <h1 className="dl-reveal dl-delay-1 mt-6 max-w-3xl text-4xl font-bold tracking-tight text-slate-900 sm:text-6xl">
              Understand any codebase
              <span className="mt-1 block min-h-[1.2em] text-teal-700">
                <span key={phraseIndex} className="dl-phrase-swap">
                  {ROTATING_PHRASES[phraseIndex]}
                </span>
              </span>
            </h1>

            <p className="dl-reveal dl-delay-2 mt-6 max-w-2xl text-base leading-7 text-slate-600 sm:text-lg">
              Paste a public GitHub repository URL to inspect its structure,
              trace dependencies, catch security and maintainability issues, and
              generate grounded documentation with line-level citations.
            </p>

            <form
              onSubmit={handleQuickClone}
              className="dl-reveal dl-delay-3 mt-10 flex w-full max-w-2xl flex-col gap-2 rounded-xl border border-slate-200 bg-white p-2 shadow-sm sm:flex-row"
            >
              <input
                value={repoInput}
                onChange={(e) => setRepoInput(e.target.value)}
                placeholder="https://github.com/owner/repo or owner/repo"
                className="flex-1 rounded-lg border border-transparent bg-slate-50 px-4 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:bg-white focus:outline-none"
              />
              <button
                type="submit"
                disabled={cloning}
                className="rounded-lg bg-teal-700 px-6 py-2.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
              >
                {cloning ? "Cloning..." : "Analyze Repository"}
              </button>
            </form>
            {cloneError && (
              <p className="mt-3 text-xs font-medium text-red-600">{cloneError}</p>
            )}

            <div className="dl-reveal dl-delay-4 mt-6 flex flex-wrap items-center justify-center gap-3">
              <a
                href={`${API_BASE_URL}/api/github/login`}
                className="rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50 transition"
              >
                {githubLogin ? "Switch GitHub Account" : "Connect GitHub Account"}
              </a>
              <Link
                href="/dashboard"
                className="rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50 transition"
              >
                Open Repository Dashboard →
              </Link>
            </div>
            <p className="mt-4 text-xs text-slate-500">
              Supports public GitHub repositories only. Review our{" "}
              <Link href="/privacy" className="underline hover:text-teal-700">
                Privacy Policy
              </Link>{" "}
              and{" "}
              <Link href="/terms" className="underline hover:text-teal-700">
                Terms
              </Link>
              .
            </p>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 py-16">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW.map((item, idx) => (
              <div
                key={item.step}
                style={{ animationDelay: `${220 + idx * 80}ms` }}
                className="dl-reveal rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
              >
                <span className="font-mono text-xs font-semibold text-teal-700">
                  {item.step}
                </span>
                <p className="mt-2 text-sm font-semibold text-slate-900">
                  {item.label}
                </p>
                <p className="mt-1 text-xs text-slate-500">{item.detail}</p>
              </div>
            ))}
          </div>

          <div className="mt-14">
            <h2 className="text-2xl font-bold tracking-tight text-slate-900">
              Built for real engineering reviews
            </h2>
            <p className="mt-2 max-w-2xl text-sm text-slate-600">
              Everything you need to onboard to an unfamiliar repository or
              audit code quality before shipping.
            </p>

            <div className="mt-6 grid gap-5 md:grid-cols-2">
              {FEATURES.map((feat) => (
                <div
                  key={feat.title}
                  className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
                >
                  <h3 className="text-base font-semibold text-slate-900">
                    {feat.title}
                  </h3>
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    {feat.body}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}

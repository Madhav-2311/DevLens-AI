"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { BrandMark, SiteFooter } from "@/components/SiteFooter";
import {
  API_BASE_URL,
  ClonedRepository,
  GitHubRepository,
  formatBytes,
  readApiError,
} from "@/lib/api";

type FilterMode = "all" | "public" | "cloned";

export default function Dashboard() {
  const router = useRouter();
  const [githubLogin, setGithubLogin] = useState<string | null>(null);
  const [repositories, setRepositories] = useState<GitHubRepository[]>([]);
  const [clonedRepos, setClonedRepos] = useState<ClonedRepository[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [filterMode, setFilterMode] = useState<FilterMode>("all");
  const [customSlug, setCustomSlug] = useState("");
  const [confirmDeleteKey, setConfirmDeleteKey] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setError("");
    try {
      const [ghRes, clonedRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/github/repositories`, {
          credentials: "include",
        }),
        fetch(`${API_BASE_URL}/api/repositories`, {
          credentials: "include",
        }),
      ]);

      if (clonedRes.ok) {
        const clonedData = await clonedRes.json();
        setClonedRepos(clonedData.repositories || []);
      }

      if (!ghRes.ok) {
        setGithubLogin(null);
        setRepositories([]);
        setError(
          "GitHub account is not connected. You can still paste any public GitHub repo below or connect an account."
        );
        return;
      }

      const ghData = await ghRes.json();
      setGithubLogin(ghData.github_login || null);
      setRepositories(ghData.repositories || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function init() {
      try {
        const [ghRes, clonedRes] = await Promise.all([
          fetch(`${API_BASE_URL}/api/github/repositories`, {
            credentials: "include",
          }),
          fetch(`${API_BASE_URL}/api/repositories`, {
            credentials: "include",
          }),
        ]);

        const clonedData = clonedRes.ok ? await clonedRes.json() : null;
        if (cancelled) return;
        if (clonedData) {
          setClonedRepos(clonedData.repositories || []);
        }

        if (!ghRes.ok) {
          setGithubLogin(null);
          setRepositories([]);
          setError(
            "GitHub account is not connected. You can still paste any public GitHub repo below or connect an account."
          );
          return;
        }

        const ghData = await ghRes.json();
        if (cancelled) return;
        setGithubLogin(ghData.github_login || null);
        setRepositories(ghData.repositories || []);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Something went wrong.");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    void init();
    return () => {
      cancelled = true;
    };
  }, []);

  const clonedByKey = useMemo(() => {
    const map = new Map<string, ClonedRepository>();
    for (const item of clonedRepos) {
      map.set(item.full_name.toLowerCase(), item);
    }
    return map;
  }, [clonedRepos]);

  const filteredGithubRepos = useMemo(() => {
    const q = search.trim().toLowerCase();
    return repositories.filter((repo) => {
      if (filterMode === "public" && repo.private) return false;
      if (filterMode === "cloned" && !clonedByKey.has(repo.full_name.toLowerCase())) {
        return false;
      }
      if (!q) return true;
      return (
        repo.full_name.toLowerCase().includes(q) ||
        (repo.description || "").toLowerCase().includes(q) ||
        (repo.language || "").toLowerCase().includes(q)
      );
    });
  }, [repositories, clonedByKey, search, filterMode]);

  const externalClonedRepos = useMemo(() => {
    const ownedSet = new Set(repositories.map((r) => r.full_name.toLowerCase()));
    return clonedRepos.filter((c) => !ownedSet.has(c.full_name.toLowerCase()));
  }, [clonedRepos, repositories]);

  async function handleClone(owner: string, repo: string, reclone = false) {
    const key = `${owner}/${repo}`.toLowerCase();
    setBusyKey(`clone:${key}`);
    setNotice(null);
    try {
      const response = await fetch(`${API_BASE_URL}/api/repositories/clone`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ owner, repo, reclone }),
      });

      if (!response.ok) {
        throw new Error(await readApiError(response));
      }

      const data = await response.json();
      setNotice({
        kind: "ok",
        text: `${data.repository} ${reclone ? "re-cloned" : "cloned"} (${data.file_count} files, ${formatBytes(data.total_bytes)}).`,
      });
      await loadData();
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof Error ? err.message : "Clone failed.",
      });
    } finally {
      setBusyKey(null);
    }
  }

  async function handleIndex(owner: string, repo: string) {
    const key = `${owner}/${repo}`.toLowerCase();
    setBusyKey(`index:${key}`);
    setNotice(null);
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/index`,
        {
          method: "POST",
          credentials: "include",
        }
      );

      if (!response.ok) {
        throw new Error(await readApiError(response));
      }

      const data = await response.json();
      setNotice({
        kind: "ok",
        text: `Indexed ${data.repository}: ${data.file_count} files, ${data.symbol_count} symbols, ${data.chunk_count} chunks.`,
      });
      await loadData();
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof Error ? err.message : "Indexing failed.",
      });
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDelete(owner: string, repo: string) {
    const key = `${owner}/${repo}`.toLowerCase();
    setBusyKey(`delete:${key}`);
    setConfirmDeleteKey(null);
    setNotice(null);
    try {
      const response = await fetch(
        `${API_BASE_URL}/api/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`,
        {
          method: "DELETE",
          credentials: "include",
        }
      );

      if (!response.ok) {
        throw new Error(await readApiError(response));
      }

      setNotice({ kind: "ok", text: `Removed local clone of ${owner}/${repo}.` });
      await loadData();
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof Error ? err.message : "Delete failed.",
      });
    } finally {
      setBusyKey(null);
    }
  }

  async function handleCustomClone(event: FormEvent) {
    event.preventDefault();
    const trimmed = customSlug
      .trim()
      .replace(/^https?:\/\/(?:www\.)?github\.com\//i, "")
      .replace(/\.git$/i, "")
      .replace(/^\/+|\/+$/g, "");
    const parts = trimmed.split("/");
    if (parts.length < 2 || !parts[0] || !parts[1]) {
      setNotice({
        kind: "err",
        text: "Enter a public GitHub repository as owner/repo (e.g., octocat/Hello-World).",
      });
      return;
    }
    setCustomSlug("");
    await handleClone(parts[0], parts[1], false);
  }

  async function handleLogout() {
    await fetch(`${API_BASE_URL}/api/github/logout`, {
      method: "POST",
      credentials: "include",
    });
    setGithubLogin(null);
    setRepositories([]);
    router.push("/?signed_out=1");
  }

  function renderClonedActions(owner: string, repo: string, cloned: ClonedRepository) {
    const key = `${owner}/${repo}`.toLowerCase();
    const isCloning = busyKey === `clone:${key}`;
    const isIndexing = busyKey === `index:${key}`;
    const isDeleting = busyKey === `delete:${key}`;
    const anyBusy = isCloning || isIndexing || isDeleting;

    return (
      <div className="mt-4 flex flex-wrap gap-2">
        <Link
          href={`/explorer?owner=${encodeURIComponent(owner)}&repo=${encodeURIComponent(repo)}`}
          className="rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 transition"
        >
          Explore →
        </Link>
        <button
          disabled={anyBusy}
          onClick={() => handleIndex(owner, repo)}
          className="rounded-lg border border-teal-200 bg-teal-50 px-3 py-1.5 text-xs font-medium text-teal-800 hover:bg-teal-100 disabled:opacity-50 transition cursor-pointer"
        >
          {isIndexing
            ? "Indexing..."
            : cloned.indexed_at
              ? "Re-index"
              : "Index Code"}
        </button>
        <button
          disabled={anyBusy}
          onClick={() => handleClone(owner, repo, true)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 transition cursor-pointer"
        >
          {isCloning ? "Cloning..." : "Re-clone"}
        </button>
        {confirmDeleteKey === key ? (
          <div className="flex items-center gap-1.5">
            <button
              disabled={anyBusy}
              onClick={() => handleDelete(owner, repo)}
              className="rounded-lg bg-red-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-red-700 cursor-pointer"
            >
              Confirm
            </button>
            <button
              onClick={() => setConfirmDeleteKey(null)}
              className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-50 cursor-pointer"
            >
              Cancel
            </button>
          </div>
        ) : (
          <button
            disabled={anyBusy}
            onClick={() => setConfirmDeleteKey(key)}
            className="rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50 disabled:opacity-50 transition cursor-pointer"
          >
            {isDeleting ? "Removing..." : "Delete"}
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#f7f8fa] text-slate-900">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <Link href="/" className="hover:opacity-90 transition">
            <BrandMark />
          </Link>

          <div className="flex items-center gap-3 text-sm">
            <span className="hidden text-xs text-slate-500 sm:inline">
              {githubLogin ? `Connected as @${githubLogin}` : "Not connected"}
            </span>
            {githubLogin ? (
              <>
                <a
                  href={`${API_BASE_URL}/api/github/login`}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 transition"
                >
                  Switch Account
                </a>
                <button
                  onClick={handleLogout}
                  className="rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50 transition cursor-pointer"
                >
                  Sign out
                </button>
              </>
            ) : (
              <a
                href={`${API_BASE_URL}/api/github/login`}
                className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 transition"
              >
                Connect GitHub
              </a>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">
        <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-slate-900">
              Repository Dashboard
            </h1>
            <p className="mt-2 text-sm text-slate-600">
              Clone a public GitHub repository, index its source code, and
              explore architecture, security findings, and AI chat.
            </p>
          </div>
          {!loading && (
            <div className="flex items-center gap-3 text-xs font-medium text-slate-500">
              <span className="rounded-full border border-slate-200 bg-white px-3 py-1">
                {repositories.length} GitHub
              </span>
              <span className="rounded-full border border-teal-200 bg-teal-50 px-3 py-1 text-teal-800">
                {clonedRepos.length} cloned
              </span>
            </div>
          )}
        </div>

        {notice && (
          <div
            className={`mt-6 flex items-center justify-between rounded-lg border px-4 py-3 text-sm ${
              notice.kind === "ok"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-red-200 bg-red-50 text-red-700"
            }`}
          >
            <span>{notice.text}</span>
            <button
              onClick={() => setNotice(null)}
              className="ml-4 text-xs font-medium opacity-75 hover:opacity-100 cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {loading && (
          <p className="mt-10 text-sm font-medium text-teal-700">
            Loading repositories...
          </p>
        )}

        {error && (
          <div className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm">
            <div>
              <p className="font-medium text-amber-900">{error}</p>
              <p className="mt-1 text-xs text-amber-800">
                To switch accounts without ending up on github.com: click{" "}
                <strong>1. Sign out of GitHub</strong>, close that tab, then
                click <strong>2. Connect GitHub</strong> to return straight to
                this cloning page.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <a
                href="https://github.com/logout"
                target="_blank"
                rel="noreferrer"
                className="rounded-lg border border-amber-300 bg-white px-3 py-2 text-xs font-medium text-amber-900 hover:bg-amber-100 transition"
              >
                1. Sign out of GitHub ↗
              </a>
              <a
                href={`${API_BASE_URL}/api/github/login`}
                className="rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 transition"
              >
                2. Connect GitHub →
              </a>
            </div>
          </div>
        )}

        {!loading && (
          <>
            <div className="mt-8 grid gap-4 md:grid-cols-[1fr_auto]">
              <form
                onSubmit={handleCustomClone}
                className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-2.5 shadow-xs"
              >
                <input
                  value={customSlug}
                  onChange={(e) => setCustomSlug(e.target.value)}
                  placeholder="Paste any public GitHub URL or owner/repo (e.g., octocat/Hello-World)"
                  className="min-w-60 flex-1 rounded-lg border border-transparent bg-slate-50 px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:bg-white focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busyKey !== null}
                  className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
                >
                  Clone Repo
                </button>
              </form>

              <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-2.5 shadow-xs">
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter repositories..."
                  className="w-48 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:bg-white focus:outline-none"
                />
                <select
                  value={filterMode}
                  onChange={(e) => setFilterMode(e.target.value as FilterMode)}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-sm text-slate-700 focus:border-teal-600 focus:outline-none"
                >
                  <option value="all">All</option>
                  <option value="public">Public</option>
                  <option value="cloned">Cloned</option>
                </select>
              </div>
            </div>

            {externalClonedRepos.length > 0 && (
              <div className="mt-10">
                <h2 className="text-base font-semibold text-slate-900">
                  Cloned Public Repositories
                </h2>
                <div className="mt-4 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
                  {externalClonedRepos.map((cloned) => (
                    <div
                      key={cloned.full_name}
                      className="rounded-xl border border-teal-200 bg-white p-5 shadow-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="truncate text-base font-semibold text-slate-900">
                          {cloned.full_name}
                        </h3>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                            cloned.status === "indexed"
                              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                              : "bg-slate-100 text-slate-700 border border-slate-200"
                          }`}
                        >
                          {cloned.status}
                        </span>
                      </div>
                      <p className="mt-2.5 text-xs text-slate-500">
                        {cloned.file_count} files · {formatBytes(cloned.total_bytes)}
                        {cloned.commit_sha ? ` · ${cloned.commit_sha.slice(0, 7)}` : ""}
                      </p>
                      {cloned.indexed_at && (
                        <p className="mt-1 text-xs font-medium text-teal-700">
                          Indexed: {cloned.indexed_file_count} files ·{" "}
                          {cloned.indexed_symbol_count} symbols
                        </p>
                      )}
                      {renderClonedActions(cloned.owner, cloned.repo, cloned)}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="mt-10 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
              {filteredGithubRepos.map((repo) => {
                const cloned = clonedByKey.get(repo.full_name.toLowerCase());
                const key = repo.full_name.toLowerCase();
                const isCloning = busyKey === `clone:${key}`;

                return (
                  <div
                    key={repo.id}
                    className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition hover:border-teal-300"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="truncate text-base font-semibold text-slate-900">
                          {repo.name}
                        </h3>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {cloned && (
                            <span
                              className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                cloned.status === "indexed"
                                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                                  : cloned.status === "missing"
                                    ? "bg-red-50 text-red-700 border border-red-200"
                                    : "bg-slate-100 text-slate-700 border border-slate-200"
                              }`}
                            >
                              {cloned.status}
                            </span>
                          )}
                          <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-600">
                            {repo.private ? "Private" : "Public"}
                          </span>
                        </div>
                      </div>

                      <p className="mt-2.5 min-h-10 text-sm text-slate-600 line-clamp-2">
                        {repo.description || "No description available"}
                      </p>

                      <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
                        <span>{repo.language || "Unknown"}</span>
                        <span>
                          {repo.stars} ★ ·{" "}
                          {repo.size_kb >= 1024
                            ? `${(repo.size_kb / 1024).toFixed(1)} MB`
                            : `${repo.size_kb} KB`}
                        </span>
                      </div>

                      {cloned?.indexed_at && (
                        <p className="mt-2 text-xs font-medium text-teal-700">
                          Indexed: {cloned.indexed_file_count} files ·{" "}
                          {cloned.indexed_symbol_count} symbols
                        </p>
                      )}
                    </div>

                    <div className="mt-4 border-t border-slate-100 pt-3">
                      {cloned ? (
                        renderClonedActions(cloned.owner, cloned.repo, cloned)
                      ) : repo.private ? (
                        <p className="text-xs text-amber-700">
                          Private repositories are disabled in this build.
                        </p>
                      ) : (
                        <div className="flex items-center justify-between gap-2">
                          <button
                            disabled={busyKey !== null}
                            onClick={() => handleClone(repo.owner, repo.name, false)}
                            className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
                          >
                            {isCloning ? "Cloning..." : "Clone"}
                          </button>
                          <a
                            href={repo.url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs font-medium text-slate-500 hover:text-teal-700 transition"
                          >
                            GitHub ↗
                          </a>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>

            {!error && filteredGithubRepos.length === 0 && (
              <p className="mt-10 text-sm text-slate-500">
                No repositories match the current filter.
              </p>
            )}
          </>
        )}
      </main>

      <SiteFooter />
    </div>
  );
}

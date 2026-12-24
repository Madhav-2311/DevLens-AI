"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useCallback, useEffect, useState } from "react";

import { BrandMark, SiteFooter } from "@/components/SiteFooter";
import {
  API_BASE_URL,
  AnalysisAiSummary,
  ChangeImpact,
  ChatTurn,
  EmbeddingsStatus,
  FilePayload,
  GeneratedDocs,
  RepoAnalysis,
  RepoOverview,
  SearchChunk,
  SymbolEntry,
  TreeNode,
  formatBytes,
  readApiError,
} from "@/lib/api";

type Tab = "files" | "symbols" | "search" | "chat" | "analysis";

const LANG_COLORS = [
  "bg-teal-600",
  "bg-slate-700",
  "bg-emerald-600",
  "bg-sky-600",
  "bg-amber-500",
  "bg-cyan-600",
  "bg-orange-500",
  "bg-slate-500",
];

function TreeView({
  nodes,
  selectedPath,
  onSelectFile,
  depth = 0,
}: {
  nodes: TreeNode[];
  selectedPath: string | null;
  onSelectFile: (path: string) => void;
  depth?: number;
}) {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});

  return (
    <ul className="space-y-0.5 text-xs">
      {nodes.map((node) => {
        if (node.type === "dir") {
          const isCollapsed = !!collapsed[node.path];
          return (
            <li key={node.path}>
              <button
                onClick={() =>
                  setCollapsed((prev) => ({ ...prev, [node.path]: !prev[node.path] }))
                }
                style={{ paddingLeft: `${depth * 12 + 8}px` }}
                className="flex w-full items-center gap-1.5 rounded-md px-2 py-1 text-left text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                <span className="text-slate-400">{isCollapsed ? "▸" : "▾"}</span>
                <span className="truncate font-medium">{node.name}</span>
              </button>
              {!isCollapsed && node.children && (
                <TreeView
                  nodes={node.children}
                  selectedPath={selectedPath}
                  onSelectFile={onSelectFile}
                  depth={depth + 1}
                />
              )}
            </li>
          );
        }

        const active = selectedPath === node.path;
        return (
          <li key={node.path}>
            <button
              onClick={() => onSelectFile(node.path)}
              style={{ paddingLeft: `${depth * 12 + 20}px` }}
              className={`flex w-full items-center justify-between gap-2 rounded-md px-2 py-1 text-left transition cursor-pointer ${
                active
                  ? "bg-teal-50 text-teal-800 font-medium"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <span className="truncate">{node.name}</span>
              <span className="shrink-0 text-[10px] text-slate-400">
                {node.line_count ?? ""}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function chatStorageKey(owner: string, repo: string): string {
  return `devlens_chat:${owner.toLowerCase()}/${repo.toLowerCase()}`;
}

function loadSavedChat(owner: string, repo: string): ChatTurn[] {
  if (typeof window === "undefined" || !owner || !repo) return [];
  try {
    const raw = window.localStorage.getItem(chatStorageKey(owner, repo));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function ExplorerWorkspace({ owner, repo }: { owner: string; repo: string }) {
  const [overview, setOverview] = useState<RepoOverview | null>(null);
  const [tree, setTree] = useState<TreeNode[]>([]);
  const [fileData, setFileData] = useState<FilePayload | null>(null);
  const [highlightLine, setHighlightLine] = useState<number | null>(null);
  const [tab, setTab] = useState<Tab>("files");
  const [loading, setLoading] = useState(true);
  const [indexing, setIndexing] = useState(false);
  const [error, setError] = useState("");
  const [fileError, setFileError] = useState("");

  const [symbolQuery, setSymbolQuery] = useState("");
  const [symbolKind, setSymbolKind] = useState("");
  const [symbols, setSymbols] = useState<SymbolEntry[]>([]);

  const [codeQuery, setCodeQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"keyword" | "semantic">("semantic");
  const [searchResults, setSearchResults] = useState<SearchChunk[]>([]);
  const [searchedQuery, setSearchedQuery] = useState("");
  const [searchError, setSearchError] = useState("");

  const [embedStatus, setEmbedStatus] = useState<EmbeddingsStatus | null>(null);
  const [embeddingBusy, setEmbeddingBusy] = useState(false);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");
  const [chatHistory, setChatHistory] = useState<ChatTurn[]>(() =>
    loadSavedChat(owner, repo)
  );

  const [analysis, setAnalysis] = useState<RepoAnalysis | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState("");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [aiSummary, setAiSummary] = useState<AnalysisAiSummary | null>(null);
  const [aiSummaryBusy, setAiSummaryBusy] = useState(false);

  const [impactPath, setImpactPath] = useState("");
  const [impactData, setImpactData] = useState<ChangeImpact | null>(null);
  const [impactBusy, setImpactBusy] = useState(false);

  const [generatedDocs, setGeneratedDocs] = useState<GeneratedDocs | null>(null);
  const [docsBusy, setDocsBusy] = useState(false);
  const [docsCopied, setDocsCopied] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || !owner || !repo) return;
    try {
      const key = chatStorageKey(owner, repo);
      if (chatHistory.length === 0) {
        window.localStorage.removeItem(key);
      } else {
        window.localStorage.setItem(key, JSON.stringify(chatHistory.slice(-40)));
      }
    } catch {
      // Ignore storage quota errors.
    }
  }, [owner, repo, chatHistory]);

  const basePath = `${API_BASE_URL}/api/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`;

  const loadOverviewAndTree = useCallback(async () => {
    if (!owner || !repo) {
      setError("Missing repository owner or name in URL.");
      setLoading(false);
      return;
    }

    setError("");
    try {
      const [overviewRes, treeRes] = await Promise.all([
        fetch(`${basePath}/overview`, { credentials: "include" }),
        fetch(`${basePath}/tree`, { credentials: "include" }),
      ]);

      if (!overviewRes.ok) {
        throw new Error(await readApiError(overviewRes));
      }

      const ov: RepoOverview = await overviewRes.json();
      setOverview(ov);

      if (treeRes.ok) {
        const treeJson = await treeRes.json();
        setTree(treeJson.tree || []);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load repository.");
    } finally {
      setLoading(false);
    }
  }, [basePath, owner, repo]);

  useEffect(() => {
    let cancelled = false;
    async function init() {
      if (!owner || !repo) {
        if (!cancelled) {
          setError("Missing repository owner or name in URL.");
          setLoading(false);
        }
        return;
      }

      try {
        const [overviewRes, treeRes, embedRes] = await Promise.all([
          fetch(`${basePath}/overview`, { credentials: "include" }),
          fetch(`${basePath}/tree`, { credentials: "include" }),
          fetch(`${basePath}/embeddings/status`, { credentials: "include" }),
        ]);

        if (!overviewRes.ok) {
          throw new Error(await readApiError(overviewRes));
        }

        const ov: RepoOverview = await overviewRes.json();
        const treeJson = treeRes.ok ? await treeRes.json() : null;
        const embJson: EmbeddingsStatus | null = embedRes.ok
          ? await embedRes.json()
          : null;
        if (cancelled) return;
        setError("");
        setOverview(ov);
        if (treeJson) {
          setTree(treeJson.tree || []);
        }
        if (embJson) {
          setEmbedStatus(embJson);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load repository.");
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
  }, [basePath, owner, repo]);

  const openFile = useCallback(
    async (path: string, line?: number) => {
      setFileError("");
      setTab("files");
      setHighlightLine(line ?? null);
      try {
        const res = await fetch(`${basePath}/file?path=${encodeURIComponent(path)}`, {
          credentials: "include",
        });
        if (!res.ok) {
          throw new Error(await readApiError(res));
        }
        const payload: FilePayload = await res.json();
        setFileData(payload);
      } catch (err) {
        setFileError(err instanceof Error ? err.message : "Unable to load file.");
      }
    },
    [basePath]
  );

  async function handleIndex() {
    setIndexing(true);
    setError("");
    try {
      const res = await fetch(`${basePath}/index`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      await loadOverviewAndTree();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Indexing failed.");
    } finally {
      setIndexing(false);
    }
  }

  useEffect(() => {
    if (tab !== "symbols" || !overview?.indexed_at || !owner || !repo) return;
    let cancelled = false;
    async function run() {
      const params = new URLSearchParams();
      if (symbolQuery.trim()) params.set("q", symbolQuery.trim());
      if (symbolKind) params.set("kind", symbolKind);
      params.set("limit", "100");
      const res = await fetch(`${basePath}/symbols?${params.toString()}`, {
        credentials: "include",
      });
      if (res.ok && !cancelled) {
        const data = await res.json();
        setSymbols(data.symbols || []);
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [tab, overview?.indexed_at, basePath, owner, repo, symbolQuery, symbolKind]);

  async function handleBuildEmbeddings() {
    setEmbeddingBusy(true);
    setChatError("");
    setSearchError("");
    try {
      const res = await fetch(`${basePath}/embeddings`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      const statusRes = await fetch(`${basePath}/embeddings/status`, {
        credentials: "include",
      });
      if (statusRes.ok) {
        setEmbedStatus(await statusRes.json());
      }
    } catch (err) {
      setChatError(
        err instanceof Error ? err.message : "Failed to build embeddings."
      );
      const statusRes = await fetch(`${basePath}/embeddings/status`, {
        credentials: "include",
      });
      if (statusRes.ok) {
        setEmbedStatus(await statusRes.json());
      }
    } finally {
      setEmbeddingBusy(false);
    }
  }

  async function handleCodeSearch(event: FormEvent) {
    event.preventDefault();
    const q = codeQuery.trim();
    if (!q) return;
    setSearchError("");
    const endpoint =
      searchMode === "semantic"
        ? `${basePath}/semantic-search?q=${encodeURIComponent(q)}&top_k=12`
        : `${basePath}/search?q=${encodeURIComponent(q)}&limit=30`;
    const res = await fetch(endpoint, { credentials: "include" });
    if (!res.ok) {
      setSearchError(await readApiError(res));
      return;
    }
    const data = await res.json();
    setSearchResults(data.results || []);
    setSearchedQuery(q);
  }

  async function submitChatQuestion(rawQuestion: string) {
    const question = rawQuestion.trim();
    if (!question || chatBusy) return;
    setChatError("");
    setChatInput("");
    const userTurn: ChatTurn = { role: "user", content: question };
    const nextHistory = [...chatHistory, userTurn];
    setChatHistory(nextHistory);
    setChatBusy(true);
    try {
      const res = await fetch(`${basePath}/chat`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          top_k: 8,
          history: chatHistory.slice(-6).map((m) => ({
            role: m.role,
            content: m.content,
          })),
        }),
      });
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      const data = await res.json();
      setChatHistory((prev) => [
        ...prev,
        {
          role: "assistant",
          content: data.answer,
          model: data.model,
          sources: data.sources || [],
        },
      ]);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "AI chat failed.");
    } finally {
      setChatBusy(false);
    }
  }

  async function runAnalysis() {
    setAnalysisLoading(true);
    setAnalysisError("");
    try {
      const res = await fetch(`${basePath}/analysis`, { credentials: "include" });
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      setAnalysis(await res.json());
    } catch (err) {
      setAnalysisError(
        err instanceof Error ? err.message : "Failed to analyze repository."
      );
    } finally {
      setAnalysisLoading(false);
    }
  }

  async function handleGenerateAiSummary() {
    setAiSummaryBusy(true);
    setAnalysisError("");
    try {
      const res = await fetch(`${basePath}/analysis/ai-summary`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      setAiSummary(await res.json());
    } catch (err) {
      setAnalysisError(
        err instanceof Error ? err.message : "Failed to generate AI summary."
      );
    } finally {
      setAiSummaryBusy(false);
    }
  }

  async function handleImpactCheck(filePath: string) {
    setImpactPath(filePath);
    if (!filePath) {
      setImpactData(null);
      return;
    }
    setImpactBusy(true);
    setAnalysisError("");
    try {
      const res = await fetch(
        `${basePath}/analysis/impact?path=${encodeURIComponent(filePath)}`,
        { credentials: "include" }
      );
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      setImpactData(await res.json());
    } catch (err) {
      setAnalysisError(
        err instanceof Error ? err.message : "Failed to compute change impact."
      );
    } finally {
      setImpactBusy(false);
    }
  }

  async function handleGenerateDocs() {
    setDocsBusy(true);
    setDocsCopied(false);
    setAnalysisError("");
    try {
      const res = await fetch(`${basePath}/analysis/docs`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        throw new Error(await readApiError(res));
      }
      setGeneratedDocs(await res.json());
    } catch (err) {
      setAnalysisError(
        err instanceof Error ? err.message : "Failed to generate documentation."
      );
    } finally {
      setDocsBusy(false);
    }
  }

  async function handleCopyDocs() {
    if (!generatedDocs) return;
    await navigator.clipboard.writeText(generatedDocs.markdown);
    setDocsCopied(true);
    setTimeout(() => setDocsCopied(false), 2000);
  }

  function handleDownloadDocs() {
    if (!generatedDocs) return;
    const blob = new Blob([generatedDocs.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${repo}-DEVLENS_DOCS.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  useEffect(() => {
    if (tab !== "analysis" || !overview?.indexed_at || analysis) return;
    let cancelled = false;
    async function initAnalysis() {
      setAnalysisLoading(true);
      try {
        const res = await fetch(`${basePath}/analysis`, { credentials: "include" });
        if (!res.ok) {
          throw new Error(await readApiError(res));
        }
        const data: RepoAnalysis = await res.json();
        if (!cancelled) {
          setAnalysis(data);
        }
      } catch (err) {
        if (!cancelled) {
          setAnalysisError(
            err instanceof Error ? err.message : "Failed to load analysis."
          );
        }
      } finally {
        if (!cancelled) {
          setAnalysisLoading(false);
        }
      }
    }
    void initAnalysis();
    return () => {
      cancelled = true;
    };
  }, [tab, overview?.indexed_at, analysis, basePath]);

  const filteredFindings = (analysis?.findings || []).filter((f) =>
    severityFilter === "all" ? true : f.severity === severityFilter
  );

  const languageEntries = Object.entries(overview?.languages || {});

  return (
    <div className="min-h-screen bg-[#f7f8fa] text-slate-900 flex flex-col">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-6 py-3.5">
          <div className="flex items-center gap-3">
            <Link
              href="/dashboard"
              className="text-xs font-medium text-slate-600 hover:text-teal-700 transition"
            >
              ← Dashboard
            </Link>
            <span className="text-slate-300">|</span>
            <Link href="/" className="hover:opacity-90 transition">
              <BrandMark />
            </Link>
            {owner && repo && (
              <span className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700 font-mono">
                {owner}/{repo}
              </span>
            )}
          </div>

          <button
            disabled={indexing || !overview}
            onClick={handleIndex}
            className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
          >
            {indexing
              ? "Indexing..."
              : overview?.indexed_at
                ? "Re-index Repository"
                : "Index Repository"}
          </button>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-8">
        {loading && (
          <p className="text-sm font-medium text-teal-700">
            Loading repository overview...
          </p>
        )}

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {overview && (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-medium text-slate-500">Status</p>
                <p className="mt-1 text-lg font-semibold capitalize text-teal-700">
                  {overview.status}
                </p>
                <p className="mt-1 text-xs text-slate-500 font-mono">
                  {overview.default_branch || "HEAD"}
                  {overview.commit_sha ? ` · ${overview.commit_sha.slice(0, 7)}` : ""}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-medium text-slate-500">Indexed Files</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">
                  {overview.indexed_file_count}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  of {overview.total_repo_files} repo files
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-medium text-slate-500">Lines of Code</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">
                  {overview.indexed_total_lines.toLocaleString()}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  {formatBytes(overview.indexed_total_bytes)}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-medium text-slate-500">Symbols</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">
                  {overview.indexed_symbol_count}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  classes, functions, imports
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <p className="text-xs font-medium text-slate-500">RAG Chunks</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">
                  {overview.indexed_chunk_count}
                </p>
                <p className="mt-1 text-xs text-slate-500">ready for embeddings</p>
              </div>
            </div>

            {languageEntries.length > 0 && (
              <div className="mt-5 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                  {languageEntries.map(([lang, stats], i) => (
                    <div
                      key={lang}
                      title={`${lang}: ${stats.percent}%`}
                      style={{ width: `${Math.max(stats.percent, 0.5)}%` }}
                      className={LANG_COLORS[i % LANG_COLORS.length]}
                    />
                  ))}
                </div>
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-slate-700">
                  {languageEntries.slice(0, 10).map(([lang, stats], i) => (
                    <span key={lang} className="flex items-center gap-1.5">
                      <span
                        className={`inline-block h-2 w-2 rounded-full ${LANG_COLORS[i % LANG_COLORS.length]}`}
                      />
                      <span className="font-medium">{lang}</span>
                      <span className="text-slate-400">
                        {stats.percent}% ({stats.files})
                      </span>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {!overview.indexed_at ? (
              <div className="mt-8 rounded-xl border border-teal-200 bg-teal-50 p-6 text-center">
                <p className="text-sm text-slate-800">
                  This repository is cloned locally but hasn&apos;t been indexed yet.
                </p>
                <button
                  disabled={indexing}
                  onClick={handleIndex}
                  className="mt-4 rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-50 cursor-pointer"
                >
                  {indexing ? "Indexing..." : "Index Repository Now"}
                </button>
              </div>
            ) : (
              <>
                <div className="mt-6 flex flex-wrap gap-1 border-b border-slate-200">
                  {(["files", "symbols", "search", "chat", "analysis"] as Tab[]).map((item) => (
                    <button
                      key={item}
                      onClick={() => setTab(item)}
                      className={`px-4 py-2.5 text-sm font-medium capitalize border-b-2 transition cursor-pointer ${
                        tab === item
                          ? "border-teal-700 text-teal-800"
                          : "border-transparent text-slate-500 hover:text-slate-900"
                      }`}
                    >
                      {item === "search"
                        ? "Code Search"
                        : item === "chat"
                          ? "AI Chat"
                          : item}
                    </button>
                  ))}
                </div>

                {tab === "analysis" && (
                  <div className="mt-5 space-y-6">
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white shadow-xs px-4 py-3 text-xs">
                      <span className="text-slate-700">
                        Deterministic architecture, dependency, security &amp; code-quality scan
                        {analysis ? ` · ${analysis.summary.total_findings} findings` : ""}
                      </span>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          disabled={analysisLoading}
                          onClick={runAnalysis}
                          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-800 hover:bg-slate-100 disabled:opacity-50 transition cursor-pointer"
                        >
                          {analysisLoading ? "Scanning..." : "Re-run Scan"}
                        </button>
                        <button
                          disabled={docsBusy || analysisLoading}
                          onClick={handleGenerateDocs}
                          className="rounded-lg border border-emerald-200 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-500/20 disabled:opacity-50 transition cursor-pointer"
                        >
                          {docsBusy ? "Writing Docs..." : "Generate Docs"}
                        </button>
                        <button
                          disabled={aiSummaryBusy || analysisLoading}
                          onClick={handleGenerateAiSummary}
                          className="rounded-lg bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
                        >
                          {aiSummaryBusy ? "Generating..." : "Generate AI Summary"}
                        </button>
                      </div>
                    </div>

                    {analysisError && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
                        {analysisError}
                      </div>
                    )}

                    {analysisLoading && !analysis && (
                      <p className="text-sm text-teal-700">
                        Running static analysis &amp; dependency scan...
                      </p>
                    )}

                    {aiSummary && (
                      <div className="rounded-xl border border-teal-200 bg-white p-5">
                        <div className="mb-2 flex items-center justify-between text-xs text-slate-600">
                          <span className="font-semibold text-teal-700">
                            AI Architecture &amp; Security Review
                          </span>
                          <span>{aiSummary.model}</span>
                        </div>
                        <div className="whitespace-pre-wrap text-sm leading-6 text-slate-800">
                          {aiSummary.summary_markdown}
                        </div>
                      </div>
                    )}

                    {generatedDocs && (
                      <div className="rounded-xl border border-emerald-200 bg-white p-5">
                        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div>
                            <span className="font-semibold text-emerald-700">
                              Auto-Generated Documentation
                            </span>
                            <span className="ml-2 text-slate-500">
                              {generatedDocs.model}
                            </span>
                          </div>
                          <div className="flex items-center gap-2">
                            <button
                              onClick={handleCopyDocs}
                              className="rounded border border-slate-300 px-2.5 py-1 text-slate-800 hover:bg-slate-100 cursor-pointer"
                            >
                              {docsCopied ? "Copied!" : "Copy Markdown"}
                            </button>
                            <button
                              onClick={handleDownloadDocs}
                              className="rounded bg-emerald-600 px-2.5 py-1 font-medium text-white hover:bg-emerald-700 cursor-pointer"
                            >
                              Download .md
                            </button>
                          </div>
                        </div>
                        <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-5 text-slate-800">
                          {generatedDocs.markdown}
                        </pre>
                      </div>
                    )}

                    {analysis && (
                      <>
                        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                          <div className="rounded-xl border border-red-200 bg-red-500/10 p-4">
                            <p className="text-xs text-red-700">High</p>
                            <p className="mt-1 text-2xl font-bold text-red-800">
                              {analysis.summary.severity_counts.high ?? 0}
                            </p>
                          </div>
                          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                            <p className="text-xs text-amber-800">Medium</p>
                            <p className="mt-1 text-2xl font-bold text-amber-900">
                              {analysis.summary.severity_counts.medium ?? 0}
                            </p>
                          </div>
                          <div className="rounded-xl border border-teal-200 bg-teal-50 p-4">
                            <p className="text-xs text-teal-700">Low</p>
                            <p className="mt-1 text-2xl font-bold text-teal-900">
                              {analysis.summary.severity_counts.low ?? 0}
                            </p>
                          </div>
                          <div className="rounded-xl border border-slate-200 bg-white shadow-xs p-4">
                            <p className="text-xs text-slate-600">Dependencies</p>
                            <p className="mt-1 text-2xl font-bold">
                              {analysis.summary.dependency_count}
                            </p>
                          </div>
                          <div className="rounded-xl border border-slate-200 bg-white shadow-xs p-4">
                            <p className="text-xs text-slate-600">Entry Points</p>
                            <p className="mt-1 text-2xl font-bold">
                              {analysis.summary.entry_point_count}
                            </p>
                          </div>
                        </div>

                        <div className="grid gap-5 lg:grid-cols-2">
                          <div className="rounded-xl border border-slate-200 bg-white shadow-xs p-4">
                            <h3 className="text-sm font-semibold text-slate-900">
                              Modules &amp; Entry Points
                            </h3>
                            <div className="mt-3 flex flex-wrap gap-1.5">
                              {analysis.architecture.modules.map((mod) => (
                                <span
                                  key={mod.name}
                                  className="rounded bg-slate-100 px-2 py-1 text-xs text-slate-800 font-mono"
                                >
                                  {mod.name} ({mod.file_count})
                                </span>
                              ))}
                            </div>
                            {analysis.architecture.entry_points.length > 0 && (
                              <div className="mt-4">
                                <p className="text-[11px] text-slate-500 mb-1.5">
                                  Detected Entry Points
                                </p>
                                <div className="flex flex-wrap gap-1.5">
                                  {analysis.architecture.entry_points.map((ep) => (
                                    <button
                                      key={ep}
                                      onClick={() => openFile(ep)}
                                      className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-teal-700 hover:border-teal-600 cursor-pointer"
                                    >
                                      {ep}
                                    </button>
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>

                          <div className="rounded-xl border border-slate-200 bg-white shadow-xs p-4">
                            <h3 className="text-sm font-semibold text-slate-900">
                              Packages &amp; Top Imports
                            </h3>
                            {analysis.dependencies.length > 0 ? (
                              <div className="mt-3 max-h-40 overflow-y-auto space-y-1 text-xs">
                                {analysis.dependencies.slice(0, 30).map((dep, idx) => (
                                  <div
                                    key={`${dep.ecosystem}-${dep.name}-${dep.source}-${idx}`}
                                    className="flex items-center justify-between border-b border-slate-100 py-1 font-mono"
                                  >
                                    <span className="text-slate-800">{dep.name}</span>
                                    <span className="text-slate-500">
                                      {dep.ecosystem} · {dep.version}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            ) : (
                              <p className="mt-3 text-xs text-slate-500">
                                No package manifests (package.json, requirements.txt, pyproject.toml) found.
                              </p>
                            )}
                            {analysis.architecture.top_imports.length > 0 && (
                              <div className="mt-3 flex flex-wrap gap-1.5">
                                {analysis.architecture.top_imports.slice(0, 12).map((imp) => (
                                  <span
                                    key={imp.name}
                                    className="rounded bg-teal-50 px-2 py-0.5 text-[11px] text-teal-700 font-mono"
                                  >
                                    {imp.name} ({imp.count})
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="grid gap-5 lg:grid-cols-2">
                          <div className="rounded-xl border border-slate-200 bg-white shadow-xs p-4">
                            <h3 className="text-sm font-semibold text-slate-900">
                              Change Impact Analyzer
                            </h3>
                            <p className="mt-1 text-xs text-slate-500">
                              Select a file to inspect direct and transitive dependents that may be affected if you edit it.
                            </p>
                            <select
                              value={impactPath}
                              onChange={(e) => void handleImpactCheck(e.target.value)}
                              className="mt-3 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-teal-600 focus:outline-none"
                            >
                              <option value="">Select a file...</option>
                              {(analysis.architecture.all_files || []).map((f) => (
                                <option key={f} value={f}>
                                  {f}
                                </option>
                              ))}
                            </select>
                            {impactBusy && (
                              <p className="mt-3 text-xs text-teal-700">
                                Calculating dependency impact...
                              </p>
                            )}
                            {impactData && !impactBusy && (
                              <div className="mt-3 space-y-2 text-xs">
                                <div className="flex items-center gap-2">
                                  <span
                                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                                      impactData.risk_level === "high"
                                        ? "bg-red-50 text-red-700"
                                        : impactData.risk_level === "medium"
                                          ? "bg-amber-50 text-amber-800"
                                          : "bg-emerald-50 text-emerald-700"
                                    }`}
                                  >
                                    {impactData.risk_level} risk
                                  </span>
                                  <span className="text-slate-600">
                                    {impactData.total_impacted_files} impacted files
                                  </span>
                                </div>
                                {impactData.direct_dependents.length > 0 && (
                                  <div>
                                    <p className="text-[11px] text-slate-500">
                                      Directly imports this file:
                                    </p>
                                    <div className="mt-1 flex flex-wrap gap-1.5">
                                      {impactData.direct_dependents.map((p) => (
                                        <button
                                          key={p}
                                          onClick={() => openFile(p)}
                                          className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-teal-700 hover:border-teal-600 cursor-pointer"
                                        >
                                          {p}
                                        </button>
                                      ))}
                                    </div>
                                  </div>
                                )}
                                {impactData.direct_dependencies.length > 0 && (
                                  <div>
                                    <p className="text-[11px] text-slate-500">
                                      This file depends on:
                                    </p>
                                    <div className="mt-1 flex flex-wrap gap-1.5">
                                      {impactData.direct_dependencies.map((p) => (
                                        <button
                                          key={p}
                                          onClick={() => openFile(p)}
                                          className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[11px] text-slate-700 hover:border-teal-600 cursor-pointer"
                                        >
                                          {p}
                                        </button>
                                      ))}
                                    </div>
                                  </div>
                                )}
                                {impactData.direct_dependents.length === 0 &&
                                  impactData.transitive_dependents.length === 0 && (
                                    <p className="text-slate-500">
                                      No internal files import this file directly.
                                    </p>
                                  )}
                              </div>
                            )}
                          </div>

                          <div className="rounded-xl border border-slate-200 bg-white shadow-xs p-4">
                            <h3 className="text-sm font-semibold text-slate-900">
                              Code Duplication ({analysis.duplicates?.length ?? 0})
                            </h3>
                            <p className="mt-1 text-xs text-slate-500">
                              Repeated normalized blocks (≥ 6 non-blank lines) detected across source files.
                            </p>
                            {!analysis.duplicates || analysis.duplicates.length === 0 ? (
                              <p className="mt-4 text-xs text-emerald-700">
                                No significant duplicate code blocks detected.
                              </p>
                            ) : (
                              <div className="mt-3 max-h-56 space-y-2.5 overflow-y-auto">
                                {analysis.duplicates.map((dup, idx) => (
                                  <div
                                    key={idx}
                                    className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
                                  >
                                    <div className="flex flex-wrap gap-1.5">
                                      {dup.occurrences.map((occ, oIdx) => (
                                        <button
                                          key={oIdx}
                                          onClick={() => openFile(occ.rel_path, occ.line_start)}
                                          className="rounded bg-teal-50 px-1.5 py-0.5 font-mono text-[11px] text-teal-700 hover:bg-teal-100 cursor-pointer"
                                        >
                                          {occ.rel_path}:{occ.line_start}-{occ.line_end}
                                        </button>
                                      ))}
                                    </div>
                                    <pre className="mt-1.5 max-h-20 overflow-hidden font-mono text-[10px] text-slate-500">
                                      {dup.preview}
                                    </pre>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
                            <h3 className="text-sm font-semibold text-slate-900">
                              Security &amp; Quality Findings ({filteredFindings.length})
                            </h3>
                            <select
                              value={severityFilter}
                              onChange={(e) => setSeverityFilter(e.target.value)}
                              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-800 focus:border-teal-600 focus:outline-none"
                            >
                              <option value="all">All severities</option>
                              <option value="high">High</option>
                              <option value="medium">Medium</option>
                              <option value="low">Low</option>
                              <option value="info">Info</option>
                            </select>
                          </div>

                          <div className="divide-y divide-slate-100">
                            {filteredFindings.length === 0 ? (
                              <p className="p-6 text-sm text-slate-500">
                                No findings match the selected severity.
                              </p>
                            ) : (
                              filteredFindings.map((finding, idx) => (
                                <div
                                  key={`${finding.rule_id}-${finding.rel_path}-${finding.line}-${idx}`}
                                  className="p-4 text-xs"
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <div className="flex items-center gap-2">
                                      <span
                                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                                          finding.severity === "high"
                                            ? "bg-red-50 text-red-700"
                                            : finding.severity === "medium"
                                              ? "bg-amber-50 text-amber-800"
                                              : finding.severity === "low"
                                                ? "bg-teal-100 text-teal-700"
                                                : "bg-slate-200 text-slate-700"
                                        }`}
                                      >
                                        {finding.severity}
                                      </span>
                                      <span className="font-semibold text-slate-900">
                                        {finding.title}
                                      </span>
                                      <span className="text-slate-400 font-mono">
                                        {finding.rule_id}
                                      </span>
                                    </div>
                                    <button
                                      onClick={() => openFile(finding.rel_path, finding.line)}
                                      className="font-mono text-teal-700 hover:text-teal-900 cursor-pointer"
                                    >
                                      {finding.rel_path}:{finding.line}
                                    </button>
                                  </div>
                                  <p className="mt-1.5 font-mono text-[11px] text-slate-600 truncate">
                                    {finding.snippet}
                                  </p>
                                  <p className="mt-1 text-slate-500">
                                    Fix: {finding.recommendation}
                                  </p>
                                </div>
                              ))
                            )}
                          </div>
                        </div>
                      </>
                    )}
                  </div>
                )}

                {tab === "files" && (
                  <div className="mt-5 grid gap-5 lg:grid-cols-[290px_1fr]">
                    <aside className="max-h-[70vh] overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-xs p-2">
                      <TreeView
                        nodes={tree}
                        selectedPath={fileData?.path ?? null}
                        onSelectFile={(path) => openFile(path)}
                      />
                    </aside>

                    <div className="min-w-0 rounded-xl border border-slate-200 bg-white shadow-xs">
                      {fileError && (
                        <p className="p-4 text-sm text-red-600">{fileError}</p>
                      )}
                      {!fileData && !fileError && (
                        <div className="p-10 text-center text-sm text-slate-500">
                          Select a file from the tree to inspect its contents and symbols.
                        </div>
                      )}
                      {fileData && (
                        <>
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 text-xs">
                            <span className="font-mono text-slate-800">{fileData.path}</span>
                            <span className="text-slate-500">
                              {fileData.language} · {fileData.line_count} lines ·{" "}
                              {formatBytes(fileData.size_bytes)}
                            </span>
                          </div>

                          {fileData.symbols.length > 0 && (
                            <div className="flex flex-wrap gap-1.5 border-b border-slate-200 px-4 py-2">
                              {fileData.symbols.slice(0, 24).map((sym, idx) => (
                                <button
                                  key={`${sym.kind}-${sym.name}-${sym.line_start}-${idx}`}
                                  onClick={() => setHighlightLine(sym.line_start)}
                                  className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700 hover:bg-teal-100 hover:text-teal-900 cursor-pointer"
                                >
                                  <span className="text-slate-500">{sym.kind}</span>{" "}
                                  {sym.name} :{sym.line_start}
                                </button>
                              ))}
                            </div>
                          )}

                          <div className="max-h-[60vh] overflow-auto font-mono text-xs leading-5">
                            {fileData.content.split("\n").map((line, index) => {
                              const lineNo = index + 1;
                              const isHighlighted = highlightLine === lineNo;
                              return (
                                <div
                                  key={lineNo}
                                  className={`flex px-3 ${
                                    isHighlighted ? "bg-teal-100" : "hover:bg-slate-50"
                                  }`}
                                >
                                  <span className="w-10 shrink-0 select-none pr-3 text-right text-slate-400">
                                    {lineNo}
                                  </span>
                                  <pre className="whitespace-pre text-slate-800">{line || " "}</pre>
                                </div>
                              );
                            })}
                          </div>
                        </>
                      )}
                    </div>
                  </div>
                )}

                {tab === "symbols" && (
                  <div className="mt-5">
                    <div className="flex flex-wrap gap-2">
                      <input
                        value={symbolQuery}
                        onChange={(e) => setSymbolQuery(e.target.value)}
                        placeholder="Search classes, functions, methods, imports..."
                        className="min-w-64 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-teal-600 focus:outline-none"
                      />
                      <select
                        value={symbolKind}
                        onChange={(e) => setSymbolKind(e.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-teal-600 focus:outline-none"
                      >
                        <option value="">All kinds</option>
                        {Object.keys(overview.symbol_counts).map((k) => (
                          <option key={k} value={k}>
                            {k} ({overview.symbol_counts[k]})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="mt-4 divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-xs">
                      {symbols.length === 0 ? (
                        <p className="p-6 text-sm text-slate-500">No symbols found.</p>
                      ) : (
                        symbols.map((sym, idx) => (
                          <button
                            key={`${sym.rel_path}-${sym.name}-${sym.line_start}-${idx}`}
                            onClick={() =>
                              sym.rel_path && openFile(sym.rel_path, sym.line_start)
                            }
                            className="flex w-full items-center justify-between gap-4 px-4 py-3 text-left hover:bg-slate-100 transition cursor-pointer"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="rounded bg-teal-50 px-1.5 py-0.5 text-[10px] font-medium text-teal-700">
                                  {sym.kind}
                                </span>
                                <span className="font-mono text-sm font-medium text-slate-900 truncate">
                                  {sym.name}
                                </span>
                              </div>
                              {sym.signature && (
                                <p className="mt-1 truncate font-mono text-xs text-slate-500">
                                  {sym.signature}
                                </p>
                              )}
                            </div>
                            <span className="shrink-0 font-mono text-xs text-slate-500">
                              {sym.rel_path}:{sym.line_start}
                            </span>
                          </button>
                        ))
                      )}
                    </div>
                  </div>
                )}

                {tab === "search" && (
                  <div className="mt-5">
                    <form onSubmit={handleCodeSearch} className="flex flex-wrap gap-2">
                      <select
                        value={searchMode}
                        onChange={(e) =>
                          setSearchMode(e.target.value as "keyword" | "semantic")
                        }
                        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-teal-600 focus:outline-none"
                      >
                        <option value="semantic">Semantic (AI)</option>
                        <option value="keyword">Keyword</option>
                      </select>
                      <input
                        value={codeQuery}
                        onChange={(e) => setCodeQuery(e.target.value)}
                        placeholder={
                          searchMode === "semantic"
                            ? "Search by meaning (e.g., where tokens are signed or validated)..."
                            : "Keyword search across indexed code chunks..."
                        }
                        className="min-w-60 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-teal-600 focus:outline-none"
                      />
                      <button
                        type="submit"
                        className="rounded-lg bg-teal-700 px-5 py-2 text-sm font-semibold hover:bg-teal-800 transition cursor-pointer"
                      >
                        Search
                      </button>
                    </form>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                      <span>
                        {searchMode === "semantic"
                          ? embedStatus?.ready
                            ? `Chroma vector search ready (${embedStatus.embeddings_count} vectors · ${embedStatus.embeddings_model}).`
                            : "Embeddings not built yet — build embeddings to run semantic search."
                          : "Mode: exact keyword search over indexed chunks."}
                      </span>
                      {searchMode === "semantic" && !embedStatus?.ready && (
                        <button
                          disabled={embeddingBusy}
                          onClick={handleBuildEmbeddings}
                          className="rounded bg-teal-50 border border-teal-200 px-2.5 py-1 text-teal-700 hover:bg-teal-100 disabled:opacity-50 cursor-pointer"
                        >
                          {embeddingBusy ? "Embedding..." : "Build Embeddings"}
                        </button>
                      )}
                    </div>

                    {searchError && (
                      <p className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                        {searchError}
                      </p>
                    )}

                    <div className="mt-4 space-y-3">
                      {searchedQuery && searchResults.length === 0 && (
                        <p className="text-sm text-slate-500">
                          No chunks matched &quot;{searchedQuery}&quot;.
                        </p>
                      )}
                      {searchResults.map((chunk, idx) => (
                        <div
                          key={`${chunk.rel_path}-${chunk.line_start}-${idx}`}
                          className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs"
                        >
                          <button
                            onClick={() => openFile(chunk.rel_path, chunk.line_start)}
                            className="flex w-full items-center justify-between border-b border-slate-200 px-4 py-2 text-left text-xs hover:bg-slate-100 cursor-pointer"
                          >
                            <span className="font-mono text-teal-700">
                              {chunk.rel_path}:{chunk.line_start}-{chunk.line_end}
                            </span>
                            <span className="flex items-center gap-2 text-slate-500">
                              {typeof chunk.score === "number" && (
                                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-700">
                                  {(chunk.score * 100).toFixed(1)}% match
                                </span>
                              )}
                              <span>
                                {chunk.symbol_name
                                  ? `${chunk.symbol_kind}: ${chunk.symbol_name}`
                                  : chunk.language}
                              </span>
                            </span>
                          </button>
                          <pre className="max-h-60 overflow-auto p-3 font-mono text-xs text-slate-700">
                            {chunk.content}
                          </pre>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {tab === "chat" && (
                  <div className="mt-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white shadow-xs px-4 py-3 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-block h-2 w-2 rounded-full ${
                            embedStatus?.ready ? "bg-emerald-400" : "bg-amber-400"
                          }`}
                        />
                        {embedStatus?.ready ? (
                          <span className="text-slate-800">
                            Chroma ready: <strong>{embedStatus.embeddings_count}</strong>{" "}
                            vectors ({embedStatus.embeddings_model})
                          </span>
                        ) : embedStatus && embedStatus.embeddings_count > 0 ? (
                          <span className="text-amber-800">
                            Partial progress saved:{" "}
                            <strong>
                              {embedStatus.embeddings_count}/
                              {embedStatus.indexed_chunk_count}
                            </strong>{" "}
                            chunks embedded. Click Resume Embeddings to finish.
                          </span>
                        ) : (
                          <span className="text-slate-600">
                            Build Gemini embeddings into Chroma to enable grounded AI chat.
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        {chatHistory.length > 0 && (
                          <button
                            disabled={chatBusy}
                            onClick={() => setChatHistory([])}
                            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-700 hover:bg-slate-100 disabled:opacity-50 transition cursor-pointer"
                          >
                            Clear Chat
                          </button>
                        )}
                        <button
                          disabled={embeddingBusy}
                          onClick={handleBuildEmbeddings}
                          className="rounded-lg bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
                        >
                          {embeddingBusy
                            ? "Building Embeddings..."
                            : embedStatus?.ready
                              ? "Rebuild Embeddings"
                              : embedStatus && embedStatus.embeddings_count > 0
                                ? "Resume Embeddings"
                                : "Build Embeddings"}
                        </button>
                      </div>
                    </div>

                    {chatError && (
                      <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
                        {chatError}
                      </div>
                    )}

                    <div className="min-h-[340px] max-h-[58vh] space-y-4 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-4">
                      {chatHistory.length === 0 ? (
                        <div className="py-10 text-center">
                          <p className="text-sm text-slate-600">
                            Ask grounded questions about{" "}
                            <span className="font-mono text-slate-800">
                              {owner}/{repo}
                            </span>
                            . Answers cite exact files and line numbers.
                          </p>
                          <div className="mt-5 flex flex-wrap justify-center gap-2">
                            {[
                              "Summarize the architecture and main modules.",
                              "What are the primary classes and functions?",
                              "How does error handling or configuration work?",
                            ].map((prompt) => (
                              <button
                                key={prompt}
                                disabled={!embedStatus?.ready || chatBusy}
                                onClick={() => void submitChatQuestion(prompt)}
                                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-700 hover:border-teal-400 hover:text-slate-900 disabled:opacity-40 transition cursor-pointer"
                              >
                                {prompt}
                              </button>
                            ))}
                          </div>
                        </div>
                      ) : (
                        chatHistory.map((msg, idx) => (
                          <div
                            key={idx}
                            className={`rounded-xl p-4 text-sm ${
                              msg.role === "user"
                                ? "ml-auto max-w-2xl bg-teal-50 border border-teal-200 text-slate-900"
                                : "mr-auto max-w-3xl bg-white border border-slate-200 text-slate-800"
                            }`}
                          >
                            <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-600">
                              <span className="font-semibold uppercase tracking-wide">
                                {msg.role === "user" ? "You" : "DevLens AI"}
                              </span>
                              {msg.model && <span>{msg.model}</span>}
                            </div>
                            <div className="whitespace-pre-wrap leading-6">
                              {msg.content}
                            </div>
                            {msg.sources && msg.sources.length > 0 && (
                              <div className="mt-3 border-t border-slate-200 pt-2.5">
                                <p className="mb-1.5 text-[11px] text-slate-500">
                                  Retrieved Sources
                                </p>
                                <div className="flex flex-wrap gap-1.5">
                                  {msg.sources.map((src, sIdx) => (
                                    <button
                                      key={`${src.rel_path}-${src.line_start}-${sIdx}`}
                                      onClick={() =>
                                        openFile(src.rel_path, src.line_start)
                                      }
                                      className="rounded border border-slate-200 bg-white px-2 py-1 font-mono text-[11px] text-teal-700 hover:border-teal-600 transition cursor-pointer"
                                    >
                                      {src.rel_path}:{src.line_start}-{src.line_end}{" "}
                                      <span className="text-emerald-700">
                                        {(src.score * 100).toFixed(0)}%
                                      </span>
                                    </button>
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>
                        ))
                      )}
                      {chatBusy && (
                        <p className="text-xs text-teal-700">
                          Searching Chroma vectors &amp; generating grounded answer...
                        </p>
                      )}
                    </div>

                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        void submitChatQuestion(chatInput);
                      }}
                      className="flex gap-2"
                    >
                      <input
                        value={chatInput}
                        onChange={(e) => setChatInput(e.target.value)}
                        disabled={!embedStatus?.ready || chatBusy}
                        placeholder={
                          embedStatus?.ready
                            ? "Ask a question about this codebase..."
                            : "Build embeddings first to enable AI chat..."
                        }
                        className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 placeholder:text-slate-500 focus:border-teal-600 focus:outline-none disabled:opacity-50"
                      />
                      <button
                        type="submit"
                        disabled={!embedStatus?.ready || chatBusy || !chatInput.trim()}
                        className="rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-semibold hover:bg-teal-800 disabled:opacity-50 transition cursor-pointer"
                      >
                        Ask
                      </button>
                    </form>
                  </div>
                )}
              </>
            )}
          </>
        )}
      </main>
      <SiteFooter />
    </div>
  );
}

function ExplorerContent() {
  const searchParams = useSearchParams();
  const owner = searchParams.get("owner") || "";
  const repo = searchParams.get("repo") || "";
  const repoKey = `${owner.toLowerCase()}/${repo.toLowerCase()}`;

  return <ExplorerWorkspace key={repoKey} owner={owner} repo={repo} />;
}

export default function ExplorerPage() {
  return (
    <Suspense
      fallback={
        <main className="min-h-screen bg-[#f7f8fa] p-10 text-sm font-medium text-teal-700">
          Loading explorer...
        </main>
      }
    >
      <ExplorerContent />
    </Suspense>
  );
}

// Empty string keeps requests same-origin via Next.js /api/* rewrites
// so GitHub OAuth session cookies work as first-party cookies in all browsers.
export const API_BASE_URL = "";

export interface GitHubRepository {
  id: number;
  owner: string;
  name: string;
  full_name: string;
  description: string | null;
  language: string | null;
  stars: number;
  size_kb: number;
  default_branch: string | null;
  url: string;
  private: boolean;
}

export interface LanguageMetric {
  files: number;
  lines: number;
  bytes: number;
  percent: number;
}

export interface ClonedRepository {
  id: number;
  owner: string;
  repo: string;
  full_name: string;
  local_path: string;
  default_branch: string | null;
  commit_sha: string | null;
  repo_url: string | null;
  private: boolean;
  file_count: number;
  total_bytes: number;
  status: string;
  valid_worktree: boolean;
  cloned_at: string;
  indexed_at: string | null;
  indexed_file_count: number;
  indexed_symbol_count: number;
  indexed_chunk_count: number;
  languages: Record<string, LanguageMetric>;
  last_error: string | null;
}

export interface RepoOverview {
  repository: string;
  owner: string;
  repo: string;
  status: string;
  default_branch: string | null;
  commit_sha: string | null;
  repo_url: string | null;
  local_path: string;
  cloned_at: string;
  indexed_at: string | null;
  total_repo_files: number;
  total_repo_bytes: number;
  indexed_file_count: number;
  indexed_symbol_count: number;
  indexed_chunk_count: number;
  indexed_total_lines: number;
  indexed_total_bytes: number;
  languages: Record<string, LanguageMetric>;
  symbol_counts: Record<string, number>;
}

export interface TreeNode {
  name: string;
  path: string;
  type: "dir" | "file";
  language?: string;
  size_bytes?: number;
  line_count?: number;
  children?: TreeNode[];
}

export interface SymbolEntry {
  rel_path?: string;
  language?: string;
  kind: string;
  name: string;
  signature: string | null;
  line_start: number;
  line_end: number | null;
}

export interface FilePayload {
  repository: string;
  path: string;
  language: string;
  size_bytes: number;
  line_count: number;
  content: string;
  symbols: SymbolEntry[];
}

export interface SearchChunk {
  rel_path: string;
  language: string;
  symbol_name: string | null;
  symbol_kind: string | null;
  line_start: number;
  line_end: number;
  content: string;
  char_count: number;
  score?: number;
}

export interface EmbeddingsStatus {
  repository: string;
  ready: boolean;
  embeddings_indexed_at: string | null;
  embeddings_count: number;
  embeddings_model: string | null;
  indexed_chunk_count: number;
  vector_store: string;
}

export interface ChatSource {
  rel_path: string;
  language: string;
  symbol_name: string | null;
  symbol_kind: string | null;
  line_start: number;
  line_end: number;
  score: number;
  snippet: string;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  model?: string;
  sources?: ChatSource[];
}

export interface DependencyEntry {
  ecosystem: string;
  name: string;
  version: string;
  scope: string;
  source: string;
}

export interface AnalysisFinding {
  rule_id: string;
  severity: "high" | "medium" | "low" | "info";
  category: string;
  title: string;
  rel_path: string;
  line: number;
  snippet: string;
  recommendation: string;
}

export interface DuplicateBlock {
  lines: number;
  occurrence_count: number;
  preview: string;
  occurrences: { rel_path: string; line_start: number; line_end: number }[];
}

export interface ChangeImpact {
  repository: string;
  target_file: string;
  risk_level: "high" | "medium" | "low";
  direct_dependents: string[];
  transitive_dependents: { path: string; depth: number }[];
  direct_dependencies: string[];
  exported_symbols: { kind: string; name: string; line_start: number }[];
  total_impacted_files: number;
}

export interface GeneratedDocs {
  repository: string;
  model: string;
  markdown: string;
  generated_at: string;
}

export interface RepoAnalysis {
  repository: string;
  analyzed_at: string;
  summary: {
    total_files: number;
    total_symbols: number;
    dependency_count: number;
    entry_point_count: number;
    duplicate_count: number;
    total_findings: number;
    severity_counts: Record<string, number>;
  };
  architecture: {
    languages: Record<string, LanguageMetric>;
    modules: { name: string; file_count: number }[];
    entry_points: string[];
    largest_files: { rel_path: string; language: string; line_count: number }[];
    top_imports: { name: string; count: number }[];
    internal_edges: { from: string; to: string }[];
    all_files: string[];
  };
  dependencies: DependencyEntry[];
  duplicates: DuplicateBlock[];
  findings: AnalysisFinding[];
}

export interface AnalysisAiSummary {
  repository: string;
  model: string;
  summary_markdown: string;
  generated_at: string;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export async function readApiError(response: Response): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") return data.detail;
    if (typeof data?.detail?.message === "string") return data.detail.message;
  } catch {
    // Fallback to HTTP status message below.
  }
  return `Request failed (${response.status}).`;
}

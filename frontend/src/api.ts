import { accessToken } from "./supabase";

export interface TaskTest { args: unknown[]; expected: unknown; kind: "basic" | "edge" }
export interface Task {
  id: number; title: string; topic: string; description: string;
  function_name: string; starter_code: string; tests: TaskTest[]; max_score: number;
}
export interface Student { id: number; name: string; group_name: string }
export interface TestResult { args: unknown[]; expected: unknown; actual: unknown; passed: boolean; error: string | null; kind: string }
export interface Issue { severity: "error" | "warning" | "info"; line: number | null; message: string; tag: string; label?: string }
export interface Review {
  mode: "llm" | "heuristic" | "seed"; model?: string; score: number; correctness: number; quality: number;
  style: number; edge_cases: number; summary: string; issues: Issue[]; error_tags: string[]; fallback_reason?: string;
}
export interface SubmissionRow {
  id: number; task_id: number; task_title: string; topic: string; student_id: number; student_name: string;
  group_name: string; tests_passed: number; tests_total: number; created_at: string; mode: string; score: number;
  correctness: number; quality: number; style: number; edge_cases: number; summary: string; error_tags: string[];
}
export interface Health { status: string; llm: { available: boolean; provider: string | null; model: string | null; reason: string | null }; oulad_mode: "real" | "demo"; database: string; auth_enabled: boolean }
export interface OuladMeta {
  mode: "real" | "demo"; data_dir: string; required_files: string[]; vle_available: boolean;
  modules: string[]; presentations: string[]; module_presentations: { code_module: string; code_presentation: string }[];
  final_results: string[]; counts: { students: number; assessments: number; student_assessments: number };
}
export interface Mapping { format: "long" | "wide"; student_col: string; assessment_col: string | null; score_col: string | null; score_cols: string[]; scale_max?: number }
export interface UploadPreview {
  filename: string; columns: string[]; rows: string[][]; total_rows: number; mapping: Mapping;
  errors: string[]; warnings: string[]; stats: { records: number; students: number; assessments: number };
}
export interface Dataset { id: number; name: string; format: string; created_at: string; records: number; students: number; assessments: number; meta: { filename: string; warnings: string[] } }

export type Level = "high" | "medium" | "low";
export interface StudentStat {
  key: string; name: string; mean: number; count: number; level: Level; trend: number; first: number; last: number;
  delta: number; min: number; scores: Record<string, number>; meta: { final_result?: string; clicks?: number | null; group?: string };
}
export interface AssessmentStat { key: string; name: string; order: number; count: number; mean: number; median: number; pass_rate: number; levels: Record<Level, number> }
export interface Analytics {
  empty: boolean; thresholds: { pass: number; high: number }; source_description?: string;
  summary: { students: number; assessments: number; records: number; mean: number; median: number; std: number; student_mean: number; pass_rate: number; improving: number; declining: number };
  levels: Record<Level, number>; assessments: AssessmentStat[]; histogram: { bin: string; from: number; count: number }[];
  students: StudentStat[]; students_truncated: boolean;
  at_risk: { key: string; name: string; mean: number; trend: number; reasons: string[] }[]; at_risk_total: number;
  segments: { final_result: string; students: number; mean: number; clicks: number | null }[] | null;
  clicks_correlation: number | null;
  error_tags: { tag: string; label: string; count: number; topics: string[] }[] | null;
}
export interface Insights {
  mode: "llm" | "rules"; model?: string; fallback_reason?: string; conclusion: string;
  recommendations: { priority: "high" | "medium" | "low"; title: string; details: string }[];
  focus_topics: string[]; students_to_help: { name: string; reason: string; action: string }[];
}

export type SourceKind = "platform" | "oulad" | "upload";
export interface AnalysisQuery {
  source: SourceKind;
  dataset_id?: number | null;
  oulad?: { code_module?: string | null; code_presentation?: string | null; final_result?: string[] | null; assessment_types?: string[] | null };
  platform?: { group_name?: string | null };
  thresholds?: { pass: number; high: number };
  use_llm?: boolean;
}

export interface Me { id: string; email: string; name: string; role: "teacher" | "student"; student_id: number | null; auth_enabled: boolean }

/** Backend origin: empty = same origin (local single-server mode), else e.g. https://codeassess-api.onrender.com */
const API_BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = await accessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let res: Response;
  try {
    res = await fetch(API_BASE + url, { ...init, headers });
  } catch {
    throw new Error("Сервер недоступен. Если бэкенд на бесплатном Render, он просыпается до минуты — повторите попытку.");
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return res.json();
}
const post = <T,>(url: string, body: unknown) =>
  request<T>(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => request<Health>("/api/health"),
  me: () => request<Me>("/api/me"),
  tasks: () => request<Task[]>("/api/tasks"),
  students: () => request<Student[]>("/api/students"),
  createStudent: (name: string, group_name: string) => post<Student>("/api/students", { name, group_name }),
  submit: (body: { task_id: number; student_id: number | null; code: string; stdout: string; stderr: string; test_results: TestResult[]; use_llm: boolean }) =>
    post<{ submission_id: number; tests_passed: number; tests_total: number; review: Review }>("/api/submissions", body),
  submissions: (params: { task_id?: number; student_id?: number } = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v).map(([k, v]) => [k, String(v)]));
    return request<SubmissionRow[]>(`/api/submissions?${q}`);
  },
  ouladMeta: () => request<OuladMeta>("/api/oulad/meta"),
  uploadPreview: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<UploadPreview>("/api/upload/preview", { method: "POST", body: fd });
  },
  uploadCommit: (file: File, mapping: Mapping, name: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("mapping", JSON.stringify(mapping));
    fd.append("name", name);
    return request<{ dataset_id: number; records: number; warnings: string[] }>("/api/upload/commit", { method: "POST", body: fd });
  },
  datasets: () => request<Dataset[]>("/api/datasets"),
  deleteDataset: (id: number) => request<{ ok: boolean }>(`/api/datasets/${id}`, { method: "DELETE" }),
  analytics: (q: AnalysisQuery) => post<Analytics>("/api/analytics", q),
  insights: (q: AnalysisQuery) => post<Insights>("/api/insights", q),
};

export const LEVEL_LABEL: Record<Level, string> = { high: "Высокий", medium: "Средний", low: "Низкий" };
export const LEVEL_COLOR: Record<Level, string> = { high: "#0aac23", medium: "#fbb315", low: "#dc3c3d" };
export const fmt = (v: unknown) => (typeof v === "string" ? JSON.stringify(v) : JSON.stringify(v));
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];

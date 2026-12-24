import { accessToken } from "./supabase";

export interface TaskTest { args: unknown[]; expected: unknown; kind: "basic" | "edge" }
export interface Task {
  id: number; title: string; topic: string; description: string;
  function_name: string; starter_code: string; tests: TaskTest[]; max_score: number;
  deadline: string | null; max_attempts: number | null; group_name: string | null; published: number;
  /** 1 базовый, 2 средний, 3 продвинутый */
  difficulty: number;
  /** Student task list only: why the adaptive picker suggests this task, or null. */
  recommended?: string | null;
  /** Teacher task list only: attempts, students who tried, mean of their latest score. */
  stats?: { attempts: number; students: number; mean: number | null };
  /** Grading rubric; {} = default weights. */
  rubric?: Partial<Rubric>;
}
export type StdCriterion = "correctness" | "edge_cases" | "quality" | "style";
export interface RubricCriterion { name: string; description: string; weight: number }
export interface Rubric { weights: Record<StdCriterion, number>; criteria: RubricCriterion[] }
export const DEFAULT_RUBRIC: Rubric = { weights: { correctness: 60, edge_cases: 15, quality: 15, style: 10 }, criteria: [] };
export const STD_LABEL: Record<StdCriterion, string> = {
  correctness: "Корректность", edge_cases: "Граничные случаи", quality: "Качество кода", style: "Стиль / PEP 8",
};
export const fullRubric = (r?: Partial<Rubric> | null): Rubric => ({
  weights: { ...DEFAULT_RUBRIC.weights, ...(r?.weights ?? {}) }, criteria: r?.criteria ?? [],
});
/** Bulk change: only the fields present are changed; null clears deadline / group / attempt limit. */
export interface TaskBulk {
  ids: number[]; published?: boolean; difficulty?: number;
  group_name?: string | null; deadline?: string | null; max_attempts?: number | null;
}
export type TaskInput = Omit<Task, "id" | "max_score" | "published" | "recommended" | "stats" | "rubric"> & { published: boolean; rubric?: Rubric | Record<string, never> };
export const DIFFICULTY: Record<number, string> = { 1: "Базовый", 2: "Средний", 3: "Продвинутый" };
export interface Student { id: number; name: string; group_name: string }
export interface TestResult { args: unknown[]; expected: unknown; actual: unknown; passed: boolean; error: string | null; kind: string }
export interface Issue { severity: "error" | "warning" | "info"; line: number | null; message: string; tag: string; label?: string }
export type FallbackKind = "busy" | "quota" | "timeout" | "region" | "other";
export interface Review {
  mode: "llm" | "heuristic" | "seed" | "demo"; model?: string | null; score: number; correctness: number; quality: number;
  style: number; edge_cases: number; summary: string; issues: Issue[]; error_tags: string[];
  /** Teachers only: the raw reason the AI review failed. */
  fallback_reason?: string | null;
  fallback_kind?: FallbackKind | null;
  /** Weights applied, percent: standard keys and "criterion:<name>". Empty for reviews saved before rubrics. */
  weights?: Record<string, number>;
  criteria?: { name: string; score: number; comment: string }[];
}
export type ReviewState = "pending" | "done";
export interface SubmissionRow {
  id: number; task_id: number; task_title: string; topic: string; student_id: number; student_name: string;
  group_name: string; tests_passed: number; tests_total: number; created_at: string; mode: string; score: number;
  correctness: number; quality: number; style: number; edge_cases: number; summary: string; error_tags: string[];
  review_state: ReviewState; model: string | null; comments: number;
}
export interface SubmissionDetail {
  submission: { id: number; task_id: number; student_id: number; code: string; created_at: string; tests_passed: number;
    tests_total: number; test_results: TestResult[]; review_state: ReviewState; stdout: string; stderr: string };
  review: Review | null;
  previous: { id: number; code: string; created_at: string; score: number | null; tests_passed: number; tests_total: number } | null;
  task: { id: number; title: string; function_name: string };
  student: Student;
  number: number;
}
export interface CodeComment { id: number; line: number | null; author_role: "teacher" | "student"; author_name: string; text: string; created_at: string }
export interface SubmitResult {
  submission_id: number; tests_passed: number; tests_total: number; review: Review; review_state: ReviewState;
  cached: boolean; attempts_used: number; late: boolean;
}
type Ref = { student: Pick<Student, "id" | "name" | "group_name">; task: { id: number; title: string } };
export type AttentionItem =
  | ({ kind: "question"; submission_id: number; at: string; text: string; line: number | null } & Ref)
  | ({ kind: "no_ai"; submission_id: number; at: string; score: number } & Ref)
  | ({ kind: "low"; submission_id: number; at: string; score: number; attempts: number; max_attempts: number | null } & Ref)
  | { kind: "similar"; similarity: number; at: string; task: { id: number; title: string }; students: Pick<Student, "id" | "name" | "group_name">[]; submission_ids: number[] }
  | { kind: "deadline" | "missed"; task: { id: number; title: string }; deadline: string; at: string; count: number; assigned: number; names: string[] }
  | { kind: "support"; at: string; student: Pick<Student, "id" | "name" | "group_name">; rules: { rule: "R1" | "R2"; text: string }[];
      last: number | null; delta: number | null; forecast: GaForecast | null }
  | ({ kind: "goal"; at: string; goal_id: number; status: "met" | "missed"; criterion: string; target: number; result: number | null;
      baseline: number | null; submission_id: number | null } & Ref);
export interface Attention { items: AttentionItem[]; counts: Partial<Record<AttentionItem["kind"], number>>; thresholds: { low: number; similar: number; pass: number } }
export interface TaskStatRow {
  task: { id: number; title: string; topic: string; difficulty: number; deadline: string | null; group_name: string | null };
  assigned: number; submitted: number; graded: number; mean: number | null; pass_rate: number | null; attempts: number | null;
  hints: number; late: number; missing: number; estimated_difficulty: number | null; mismatch: boolean;
  failing_tests: { args: unknown[]; expected: unknown; kind: string; share: number; fails: number; total: number; error: string | null }[];
}
export interface TaskStats {
  tasks: TaskStatRow[];
  heatmap: { groups: string[]; topics: string[]; cells: Record<string, Record<string, { mean: number | null; n: number }>> };
  thresholds: { pass: number; min_graded: number };
}
export interface TasksFile { format: string; version: number; tasks: Record<string, unknown>[] }
export interface Health { status: string; database_ok?: boolean; llm: { available: boolean; provider: string | null; model: string | null; reason: string | null }; oulad_mode: "real" | "demo"; database: string; auth_enabled: boolean }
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

export interface Me {
  id: string; email: string; name: string; role: "teacher" | "student"; student_id: number | null; group_name: string | null;
  auth_enabled: boolean; notify: boolean | null; email_enabled: boolean;
}

export interface GradeCell {
  auto: number | null; hints: number; penalty: number; override: number | null; comment: string; final: number | null;
  attempts: number; max_attempts: number | null; late: boolean; missing: boolean; submitted_at: string | null;
  submission_id: number | null; tests: string | null;
}
export interface GradeSummary { assigned: number; done: number; mean: number | null; late: number; missing: number }
export interface Gradebook {
  tasks: (Pick<Task, "id" | "title" | "topic" | "deadline" | "max_attempts" | "group_name" | "difficulty"> & { activity: number })[];
  rows: { student: Student; cells: Record<string, GradeCell>; summary: GradeSummary; level: { level: number; label: string; reason: string } }[];
  hint_penalty: number;
}
export interface DemoStudent { id: number; name: string; group_name: string; empty: number; demo: number; linked: boolean }
export interface Group { group_name: string; students: number }
export interface SimilarSub { id: number; student_id: number; student_name: string; group_name: string; code: string; created_at: string }
export interface Similarity { compared: number; pairs: { a: SimilarSub; b: SimilarSub; similarity: number }[] }
export interface Hint { id?: number; text: string; mode: "llm" | "rules"; created_at?: string }
export interface Progress {
  student: Student; summary: GradeSummary; hint_penalty: number;
  tasks: { task: Pick<Task, "id" | "title" | "topic" | "deadline" | "max_attempts" | "difficulty">; grade: GradeCell; best: number | null; scores: number[] }[];
  timeline: { id: number; task_title: string; created_at: string; score: number; tests: string }[];
  errors: { tag: string; label: string; count: number; topics: string[] }[];
  recommendations: { kind: "deadline" | "missing" | "topic" | "error" | "ok"; text: string }[];
  level: StudentLevel;
  skills: StudentSkills | null;
}
export interface StudentSkills {
  thresholds?: GaThresholds;
  works: { key: string; name: string; pct: number | null; level: Level | null }[];
  criteria: { name: string; values: (number | null)[]; last: number | null; level: Level | null; delta: number | null }[];
  delta?: number | null; forecast?: GaForecast | null; rules?: { rule: "R1" | "R2"; text: string }[];
  next?: GaRecommendation; goals: GaGoal[];
}
export interface StudentLevel {
  level: number; label: string; reason: string; to_next: string | null; lowered: boolean;
  by_level: Record<string, { done: number; mean: number | null }>;
  next: { task_id: number; title: string; topic: string; difficulty: number; reason: string }[];
}
export interface RosterRow { row: number; name: string; email: string | null; group_name: string; error: string | null; action: "create" | "update" | "same" | "error" }
export interface RosterResult { committed: boolean; counts: Record<RosterRow["action"], number>; rows: RosterRow[] }

// ---------------------------------------------------------------- AI-GradeAnalytics
export interface GaRequirement { name: string; value: number; ok: boolean }
export interface GaPreview {
  filename: string; layout: "long" | "wide"; errors: string[]; error_count: number; warnings: string[];
  stats: { records: number; empty: number; zero: number; students: number; works: number; criteria: number };
  requirements: GaRequirement[];
}
export interface GaDataset { id: number; name: string; created_at: string; records: number; students: number; works: number; meta: { filename: string; warnings: string[] } }
export interface GaThresholds { pass: number; high: number; drop: number }
export interface GaResult { obtained: number | null; max: number | null; pct: number | null; level: Level | null; counted: number; total: number; empty: string[] }
export interface GaRuleHit { rule: "R1" | "R2"; criterion: string | null; works: string[]; values: number[]; text: string }
export interface GaStudent {
  key: string; name: string; results: Record<string, GaResult>; first: number | null; last: number | null; delta: number | null;
  criteria_delta: Record<string, { first: number | null; last: number | null; delta: number | null }>;
  mean: number | null; counted_works: number; support: GaRuleHit[]; forecast: GaForecast | null;
}
export interface GaForecast { value: number; slope: number | null; points: number; horizon: number; level: Level; risk: boolean }
export interface GaGoal {
  id: number; source: "platform" | "upload"; dataset_id: number | null; student_key: string; student_name: string;
  student_id: number | null; linked_name?: string | null; task_id: number; task_title: string | null; criterion: string;
  baseline_pct: number | null; target_pct: number; note: string; status: "open" | "met" | "missed"; status_label: string;
  result_pct: number | null; submission_id?: number | null; created_at: string; checked_at: string | null; auto?: boolean;
}
export interface GaWork {
  key: string; name: string; order: number; students: number; counted: number; empty: number; partial: number;
  mean: number | null; median: number | null; pass_rate: number | null; passed: number; levels: Record<Level, number>;
  criteria: Record<string, { mean: number | null; counted: number }>;
}
export interface GaAnalysis {
  empty: boolean; thresholds: GaThresholds; thresholds_note: string;
  all_works: { key: string; name: string; order: number }[]; all_students: { key: string; name: string }[];
  works: GaWork[]; criteria: string[]; common_criteria: string[]; students: GaStudent[];
  support: { key: string; name: string; last: number | null; delta: number | null; rules: GaRuleHit[] }[];
  group_change: null | { first: string; last: string; mean: { first: number | null; last: number | null; delta: number | null };
    criteria: { criterion: string; first: number | null; last: number | null; delta: number | null }[] };
  raw: Record<string, Record<string, Record<string, { score: number | null; max: number }>>>;
  requirements: GaRequirement[]; rules: { id: string; text: string }[];
  forecast: { horizon: number; mean: number | null; note: string; risk: ({ key: string; name: string; last: number | null } & GaForecast)[] };
}
export interface GaQuery {
  source: "platform" | "upload"; dataset_id?: number | null; group?: string | null;
  works?: string[] | null; students?: string[] | null; thresholds?: Partial<GaThresholds>; horizon?: number | null;
}
export interface GaRecommendation {
  student_key: string; name: string; mode: "llm" | "rules"; model?: string; grounded: boolean; ai_rejected?: string[];
  indicator: { criterion: string; work_key: string; work: string; value_pct: number; text: string } | null;
  next_task: { task_id: number; title: string; why: string } | null;
  check: { criterion: string; target_pct: number; text: string } | null;
  advice: string;
}
export interface GaAdvice { mode: "llm" | "rules"; model?: string; fallback_reason?: string; recommendations: GaRecommendation[] }

/** Backend origin: empty = same origin (local single-server mode), else e.g. https://codeassess-api.onrender.com */
const API_BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

async function send(url: string, init: RequestInit = {}): Promise<Response> {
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
  return res;
}
const request = async <T,>(url: string, init: RequestInit = {}): Promise<T> => (await send(url, init)).json();
const qs = (params: Record<string, string | number | null | undefined>) =>
  new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => [k, String(v)])).toString();
const withBody = <T,>(method: string) => (url: string, body: unknown) =>
  request<T>(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const post = <T,>(url: string, body: unknown) => withBody<T>("POST")(url, body);
const put = <T,>(url: string, body: unknown) => withBody<T>("PUT")(url, body);

/** Fetches a file through the authorised API and hands it to the browser as a download. */
async function download(url: string, fallbackName: string, init: RequestInit = {}) {
  const res = await send(url, init);
  const cd = res.headers.get("Content-Disposition") ?? "";
  const name = decodeURIComponent(/filename\*=UTF-8''([^;]+)/.exec(cd)?.[1] ?? /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName);
  const href = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export const api = {
  health: () => request<Health>("/api/health"),
  me: () => request<Me>("/api/me"),
  tasks: () => request<Task[]>("/api/tasks"),
  students: () => request<Student[]>("/api/students"),
  createStudent: (name: string, group_name: string) => post<Student>("/api/students", { name, group_name }),
  submit: (body: { task_id: number; student_id: number | null; code: string; stdout: string; stderr: string; test_results: TestResult[]; use_llm: boolean }) =>
    post<SubmitResult>("/api/submissions", body),
  reviewStatus: (id: number) => request<{ review_state: ReviewState; review: Review | null }>(`/api/submissions/${id}/review`),
  retryReview: (id: number) => post<{ review_state: ReviewState }>(`/api/submissions/${id}/retry-review`, {}),
  submission: (id: number) => request<SubmissionDetail>(`/api/submissions/${id}`),
  comments: (id: number) => request<CodeComment[]>(`/api/submissions/${id}/comments`),
  addComment: (id: number, body: { line: number | null; text: string }) => post<CodeComment>(`/api/submissions/${id}/comments`, body),
  deleteComment: (id: number) => request<{ ok: boolean }>(`/api/comments/${id}`, { method: "DELETE" }),
  attention: (group?: string) => request<Attention>(`/api/attention?${qs({ group })}`),
  taskStats: (group?: string) => request<TaskStats>(`/api/analytics/tasks?${qs({ group })}`),
  exportTasks: (ids?: number[]) => download(`/api/tasks/export?${qs({ ids: ids?.join(",") })}`, "codeassess-tasks.json"),
  importTasks: (file: TasksFile) =>
    post<{ created: { id: number; title: string }[]; skipped: string[]; errors: string[] }>("/api/tasks/import", file),
  setNotify: (notify: boolean) => put<{ notify: boolean }>("/api/me/notify", { notify }),
  createTask: (t: TaskInput) => post<Task>("/api/tasks", t),
  updateTask: (id: number, t: TaskInput) => put<Task>(`/api/tasks/${id}`, t),
  bulkTasks: (body: TaskBulk) =>
    request<{ updated: number }>("/api/tasks/bulk", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  deleteTask: (id: number) => request<{ ok: boolean }>(`/api/tasks/${id}`, { method: "DELETE" }),
  groups: () => request<Group[]>("/api/groups"),
  updateStudent: (id: number, patch: { name?: string; group_name?: string }) =>
    request<Student>(`/api/students/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) }),
  importStudents: (file: File, group: string, commit: boolean) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("group", group);
    fd.append("commit", String(commit));
    return request<RosterResult>("/api/students/import", { method: "POST", body: fd });
  },
  gradebook: (group?: string) => request<Gradebook>(`/api/gradebook?${qs({ group })}`),
  setGrade: (body: { student_id: number; task_id: number; score: number | null; comment: string }) => put<{ ok: boolean }>("/api/grades", body),
  demoGrades: (group?: string) => request<DemoStudent[]>(`/api/grades/demo?${qs({ group })}`),
  fillDemoGrades: (student_ids: number[]) => post<{ filled: number }>("/api/grades/demo", { student_ids }),
  clearDemoGrades: (group?: string) => request<{ removed: number }>(`/api/grades/demo?${qs({ group })}`, { method: "DELETE" }),
  /** Downloads the gradebook through the authorised API and hands the file to the browser. */
  exportGradebook: (format: "xlsx" | "csv", group?: string, taskIds?: number[]) =>
    download(`/api/gradebook/export?${qs({ format, group, tasks: taskIds?.join(",") })}`, `gradebook.${format}`),
  similarity: (task_id: number, group?: string, threshold = 85) => request<Similarity>(`/api/similarity?${qs({ task_id, group, threshold })}`),
  hints: (task_id: number, student_id?: number | null) =>
    request<{ hints: Hint[]; max: number; penalty: number }>(`/api/hints?${qs({ task_id, student_id })}`),
  requestHint: (body: { task_id: number; student_id?: number | null; code: string; test_results: TestResult[] }) =>
    post<Hint & { used: number; max: number; penalty: number }>("/api/hints", body),
  draft: (task_id: number, student_id?: number | null) =>
    request<{ code: string | null; updated_at: string | null }>(`/api/drafts/${task_id}?${qs({ student_id })}`),
  saveDraft: (task_id: number, code: string, student_id?: number | null) =>
    put<{ ok: boolean; saved_at: string }>(`/api/drafts/${task_id}`, { code, student_id }),
  progress: (student_id?: number | null) => request<Progress>(`/api/progress?${qs({ student_id })}`),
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
  gaDatasets: () => request<GaDataset[]>("/api/grade-analytics/datasets"),
  gaPreview: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<GaPreview>("/api/grade-analytics/preview", { method: "POST", body: fd });
  },
  gaCommit: (file: File, name: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("name", name);
    return request<{ dataset_id: number; records: number; warnings: string[] }>("/api/grade-analytics/commit", { method: "POST", body: fd });
  },
  gaSample: () => post<{ dataset_id: number; records: number }>("/api/grade-analytics/sample", {}),
  gaTemplate: () => download("/api/grade-analytics/template", "gradeanalytics-template.csv"),
  gaDelete: (id: number) => request<{ ok: boolean }>(`/api/grade-analytics/datasets/${id}`, { method: "DELETE" }),
  gaAnalyse: (q: GaQuery) => post<GaAnalysis>("/api/grade-analytics", q),
  gaAdvice: (q: GaQuery & { student_keys?: string[]; use_llm: boolean }) => post<GaAdvice>("/api/grade-analytics/recommendations", q),
  gaExport: (q: GaQuery) => download("/api/grade-analytics/export", "gradeanalytics-report.xlsx",
    { method: "POST", body: JSON.stringify(q), headers: { "Content-Type": "application/json" } }),
  gaGoals: (source?: string, dataset_id?: number | null) => request<GaGoal[]>(`/api/grade-analytics/goals?${qs({ source, dataset_id })}`),
  gaCreateGoal: (g: { source: "platform" | "upload"; dataset_id?: number | null; student_key: string; student_name: string; task_id: number;
    criterion: string; baseline_pct?: number | null; target_pct: number; note?: string }) => post<GaGoal>("/api/grade-analytics/goals", g),
  gaGoalResult: (id: number, result_pct: number) => request<GaGoal>(`/api/grade-analytics/goals/${id}`,
    { method: "PATCH", body: JSON.stringify({ result_pct }), headers: { "Content-Type": "application/json" } }),
  gaDeleteGoal: (id: number) => request<{ ok: boolean }>(`/api/grade-analytics/goals/${id}`, { method: "DELETE" }),
};

export const LEVEL_LABEL: Record<Level, string> = { high: "Высокий", medium: "Средний", low: "Низкий" };
export const LEVEL_COLOR: Record<Level, string> = { high: "#0aac23", medium: "#fbb315", low: "#dc3c3d" };
export const fmt = (v: unknown) => (typeof v === "string" ? JSON.stringify(v) : JSON.stringify(v));
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];

/** Dates from the API are UTC ("YYYY-MM-DD HH:MM:SS" or ISO with Z); show them in the viewer's time zone. */
export const toDate = (v: string) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v : v.replace(" ", "T") + "Z");
export const fmtDate = (v: string | null | undefined, withTime = true) =>
  v ? toDate(v).toLocaleString("ru-RU", withTime ? { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" } : { day: "2-digit", month: "2-digit", year: "numeric" }) : "";
export const scoreLevel = (v: number, th = { pass: 40, high: 70 }): Level => (v >= th.high ? "high" : v >= th.pass ? "medium" : "low");

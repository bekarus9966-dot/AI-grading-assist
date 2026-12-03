import { useEffect, useMemo, useState } from "react";
import { DIFFICULTY, toDate } from "../api";

/** The fields filtering needs; Task, gradebook columns and similar shapes all have them. */
export interface FilterableTask {
  id: number; title: string; topic: string; difficulty: number;
  deadline: string | null; group_name: string | null;
  function_name?: string; published?: number; activity?: number;
}

export type Control = "status" | "topic" | "group" | "deadline" | "activity" | "sort";
export interface TaskFilter {
  q: string; level: number; topic: string; status: "all" | "published" | "draft"; group: string;
  deadline: "any" | "with" | "none" | "soon" | "past"; activity: "any" | "active" | "empty";
  sort: "level" | "title" | "deadline" | "activity" | "new";
}
export const DEFAULT_FILTER: TaskFilter = { q: "", level: 0, topic: "", status: "all", group: "", deadline: "any", activity: "any", sort: "level" };
/** group: "" — any, "*" — tasks for every group, otherwise that group's tasks (and those for everyone). */
const ALL_GROUPS = "*";

/** Filter state that survives a page reload. */
export function useStoredFilter(key: string, initial: Partial<TaskFilter> = {}) {
  const [f, setF] = useState<TaskFilter>(() => {
    try {
      return { ...DEFAULT_FILTER, ...initial, ...JSON.parse(localStorage.getItem(key) ?? "{}") };
    } catch {
      return { ...DEFAULT_FILTER, ...initial };
    }
  });
  useEffect(() => { localStorage.setItem(key, JSON.stringify(f)); }, [key, f]);
  return [f, setF] as const;
}

export function isFiltered(f: TaskFilter, initial: Partial<TaskFilter> = {}) {
  const base = { ...DEFAULT_FILTER, ...initial };
  return (Object.keys(base) as (keyof TaskFilter)[]).some((k) => k !== "sort" && f[k] !== base[k]);
}

export function applyFilter<T extends FilterableTask>(tasks: T[], f: TaskFilter): T[] {
  const q = f.q.trim().toLowerCase();
  const now = Date.now();
  const week = 7 * 86400_000;
  const out = tasks.filter((t) => {
    if (q && !`${t.title} ${t.topic} ${t.function_name ?? ""}`.toLowerCase().includes(q)) return false;
    if (f.level && t.difficulty !== f.level) return false;
    if (f.topic && t.topic !== f.topic) return false;
    if (f.status === "published" && t.published === 0) return false;
    if (f.status === "draft" && t.published !== 0) return false;
    if (f.group === ALL_GROUPS && t.group_name) return false;
    if (f.group && f.group !== ALL_GROUPS && t.group_name && t.group_name !== f.group) return false;
    const due = t.deadline ? toDate(t.deadline).getTime() : null;
    if (f.deadline === "with" && due === null) return false;
    if (f.deadline === "none" && due !== null) return false;
    if (f.deadline === "past" && (due === null || due > now)) return false;
    if (f.deadline === "soon" && (due === null || due < now || due - now > week)) return false;
    if (f.activity === "active" && !t.activity) return false;
    if (f.activity === "empty" && t.activity) return false;
    return true;
  });
  const by: Record<TaskFilter["sort"], (a: T, b: T) => number> = {
    level: (a, b) => a.difficulty - b.difficulty || a.id - b.id,
    title: (a, b) => a.title.localeCompare(b.title, "ru"),
    deadline: (a, b) => (a.deadline ?? "9999").localeCompare(b.deadline ?? "9999") || a.id - b.id,
    activity: (a, b) => (b.activity ?? 0) - (a.activity ?? 0) || a.id - b.id,
    new: (a, b) => b.id - a.id,
  };
  return out.sort(by[f.sort]);
}

const SORT_LABEL: Record<TaskFilter["sort"], string> = {
  level: "по сложности", title: "по названию", deadline: "по сроку", activity: "по активности", new: "сначала новые",
};

export function TaskFilterBar({ value: f, onChange, tasks, controls, groups = [], initial = {}, activityLabel = "решали", inline = false }: {
  value: TaskFilter; onChange: (f: TaskFilter) => void; tasks: FilterableTask[]; controls: Control[];
  groups?: string[]; initial?: Partial<TaskFilter>; activityLabel?: string; inline?: boolean;
}) {
  const topics = useMemo(() => [...new Set(tasks.map((t) => t.topic))].sort((a, b) => a.localeCompare(b, "ru")), [tasks]);
  const set = <K extends keyof TaskFilter>(k: K, v: TaskFilter[K]) => onChange({ ...f, [k]: v });
  const has = (c: Control) => controls.includes(c);

  return (
    <div className={`task-filters ${inline ? "inline" : ""}`}>
      <input type="search" className="search" placeholder="Поиск по названию, теме, функции" value={f.q}
        onChange={(e) => set("q", e.target.value)} aria-label="Поиск заданий" />
      <div className="seg" role="group" aria-label="Сложность">
        {[0, 1, 2, 3].map((n) => (
          <button key={n} className={f.level === n ? "active" : ""} onClick={() => set("level", n)} aria-pressed={f.level === n}>
            {n === 0 ? "Все" : DIFFICULTY[n]}
          </button>
        ))}
      </div>
      <div className="filter-selects">
        {has("topic") && (
          <select value={f.topic} onChange={(e) => set("topic", e.target.value)} aria-label="Тема">
            <option value="">Все темы</option>
            {topics.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        )}
        {has("status") && (
          <select value={f.status} onChange={(e) => set("status", e.target.value as TaskFilter["status"])} aria-label="Статус">
            <option value="all">Все статусы</option>
            <option value="published">Опубликованные</option>
            <option value="draft">Черновики</option>
          </select>
        )}
        {has("group") && (
          <select value={f.group} onChange={(e) => set("group", e.target.value)} aria-label="Группа">
            <option value="">Любая группа</option>
            <option value={ALL_GROUPS}>Только «для всех»</option>
            {groups.map((g) => <option key={g} value={g}>Для {g}</option>)}
          </select>
        )}
        {has("deadline") && (
          <select value={f.deadline} onChange={(e) => set("deadline", e.target.value as TaskFilter["deadline"])} aria-label="Срок сдачи">
            <option value="any">Любой срок</option>
            <option value="soon">Срок в ближайшие 7 дней</option>
            <option value="past">Срок прошёл</option>
            <option value="with">Со сроком</option>
            <option value="none">Без срока</option>
          </select>
        )}
        {has("activity") && (
          <select value={f.activity} onChange={(e) => set("activity", e.target.value as TaskFilter["activity"])} aria-label="Активность">
            <option value="any">Все задания</option>
            <option value="active">Есть сдачи или оценки</option>
            <option value="empty">Ещё никто не {activityLabel}</option>
          </select>
        )}
        {has("sort") && (
          <select value={f.sort} onChange={(e) => set("sort", e.target.value as TaskFilter["sort"])} aria-label="Сортировка">
            {(Object.keys(SORT_LABEL) as TaskFilter["sort"][]).map((k) => <option key={k} value={k}>Сортировать {SORT_LABEL[k]}</option>)}
          </select>
        )}
      </div>
      {isFiltered(f, initial) && (
        <button className="link small" onClick={() => onChange({ ...DEFAULT_FILTER, ...initial, sort: f.sort })}>Сбросить фильтры</button>
      )}
    </div>
  );
}

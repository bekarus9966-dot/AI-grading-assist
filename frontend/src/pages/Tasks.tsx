import { useEffect, useMemo, useRef, useState } from "react";
import RubricEditor, { rubricError } from "../components/RubricEditor";
import { applyFilter, TaskFilterBar, useStoredFilter } from "../components/TaskFilters";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import Difficulty from "../components/Difficulty";
import { api, DEFAULT_RUBRIC, DIFFICULTY, fmtDate, fullRubric, toDate, type Group, type Rubric, type Task, type TaskBulk, type TaskInput, type TaskTest, type TasksFile } from "../api";
import { pyRunner } from "../pyRunner";

interface TestRow { args: string; expected: string; kind: "basic" | "edge" }

const EMPTY: TaskInput = {
  title: "", topic: "", description: "", function_name: "solve",
  starter_code: "def solve(x):\n    \"\"\"Опишите, что возвращает функция.\"\"\"\n    pass\n",
  tests: [{ args: [1], expected: 1, kind: "basic" }],
  deadline: null, max_attempts: null, group_name: null, published: true, difficulty: 1, rubric: DEFAULT_RUBRIC,
};

const toRows = (tests: TaskTest[]): TestRow[] =>
  tests.map((t) => ({ args: JSON.stringify(t.args), expected: JSON.stringify(t.expected), kind: t.kind }));

const toInput = (t: Task): TaskInput => ({
  title: t.title, topic: t.topic, description: t.description, function_name: t.function_name, starter_code: t.starter_code,
  tests: t.tests, deadline: t.deadline, max_attempts: t.max_attempts, group_name: t.group_name,
  published: !!t.published, difficulty: t.difficulty, rubric: fullRubric(t.rubric),
});
const snapshot = (f: TaskInput, r: TestRow[]) => JSON.stringify([f, r]);

/** datetime-local works in local time; the API stores UTC. */
const toLocalInput = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [selected, setSelected] = useState<number | "new" | null>(null);
  const [form, setForm] = useState<TaskInput>(EMPTY);
  const [rows, setRows] = useState<TestRow[]>(toRows(EMPTY.tests));
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [saved, setSaved] = useState(snapshot(EMPTY, toRows(EMPTY.tests)));
  const [filter, setFilter] = useStoredFilter("tasks-page-filter");
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [bulkForm, setBulkForm] = useState<"" | "group" | "deadline">("");
  const [bulkValue, setBulkValue] = useState("");
  const [bulkMsg, setBulkMsg] = useState("");
  const [exchange, setExchange] = useState<{ ok: boolean; text: string; details?: string[] } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = () => api.tasks().then(setTasks).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    api.groups().then(setGroups).catch(() => {});
  }, []);

  const dirty = selected !== null && snapshot(form, rows) !== saved;
  const shown = useMemo(
    () => applyFilter(tasks.map((t) => ({ ...t, activity: t.stats?.students ?? 0 })), filter),
    [tasks, filter]);

  const open = (t: Task | "new" | TaskInput, force = false) => {
    if (!force && dirty && !confirm("Есть несохранённые изменения. Перейти без сохранения?")) return;
    setError("");
    setMsg("");
    setReference("");
    if (t === "new" || !("id" in t)) {
      // "new", or a copy of an existing task: a new task prefilled with that content
      const base = t === "new" ? EMPTY : t;
      setSelected("new");
      setForm(base);
      setRows(toRows(base.tests));
      setSaved(t === "new" ? snapshot(base, toRows(base.tests)) : "");
    } else {
      setSelected(t.id);
      setForm(toInput(t));
      setRows(toRows(t.tests));
      setSaved(snapshot(toInput(t), toRows(t.tests)));
    }
  };

  const duplicate = () => {
    const copy = { ...form, tests: parsed.error ? form.tests : parsed.tests, title: `${form.title} (копия)`, published: false };
    open(copy, true);
    setMsg("Это копия: измените что нужно и сохраните — исходное задание не изменится.");
  };

  const togglePick = (id: number) => setPicked((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });
  const allShownPicked = shown.length > 0 && shown.every((t) => picked.has(t.id));
  const bulk = async (change: Omit<TaskBulk, "ids">, label: string) => {
    setBulkMsg("");
    try {
      const r = await api.bulkTasks({ ids: [...picked], ...change });
      await load();
      setBulkForm("");
      setBulkMsg(`${label}: ${r.updated} задан.`);
    } catch (e) {
      setBulkMsg((e as Error).message);
    }
  };

  const exportTasks = async () => {
    const ids = picking && picked.size ? [...picked] : shown.map((t) => t.id);
    if (!ids.length) return;
    try {
      await api.exportTasks(ids);
      setExchange({ ok: true, text: `Выгружено заданий: ${ids.length}. Файл можно импортировать в другом курсе или у коллеги.` });
    } catch (e) {
      setExchange({ ok: false, text: `Экспорт не удался: ${(e as Error).message}` });
    }
  };

  const importTasks = async (file: File) => {
    setExchange(null);
    try {
      let data: TasksFile;
      try {
        data = JSON.parse(await file.text());
      } catch {
        throw new Error("Это не JSON-файл.");
      }
      const r = await api.importTasks(data);
      await load();
      setExchange({
        ok: r.errors.length === 0,
        text: `Импорт: создано ${r.created.length} (как черновики)${r.skipped.length ? `, пропущено повторов ${r.skipped.length}` : ""}${r.errors.length ? `, ошибок ${r.errors.length}` : ""}.`,
        details: [...r.skipped.map((t) => `Уже есть: ${t}`), ...r.errors],
      });
    } catch (e) {
      setExchange({ ok: false, text: `Импорт не удался: ${(e as Error).message}` });
    } finally {
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const set = <K extends keyof TaskInput>(k: K, v: TaskInput[K]) => setForm((f) => ({ ...f, [k]: v }));
  /** Renaming the function renames it in the starter code too, so the template always matches the tests. */
  const renameFunction = (name: string) =>
    setForm((f) => ({ ...f, function_name: name, starter_code: f.starter_code.replace(`def ${f.function_name}(`, `def ${name}(`) }));
  const setRow = (i: number, patch: Partial<TestRow>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  /** Parse the tests table; returns an error message for the first bad cell. */
  const parsed = useMemo((): { tests: TaskTest[]; error: string } => {
    const tests: TaskTest[] = [];
    for (const [i, r] of rows.entries()) {
      try {
        const args = JSON.parse(r.args || "[]");
        if (!Array.isArray(args)) return { tests, error: `Тест ${i + 1}: аргументы — это JSON-массив, например [1, 2]` };
        tests.push({ args, expected: r.expected.trim() === "" ? null : JSON.parse(r.expected), kind: r.kind });
      } catch {
        return { tests, error: `Тест ${i + 1}: неверный JSON (строки пишите в кавычках: "abc", True → true, None → null)` };
      }
    }
    return { tests, error: rows.length ? "" : "Добавьте хотя бы один тест" };
  }, [rows]);

  const fillFromReference = async () => {
    if (parsed.error) return setError(parsed.error);
    setBusy("ref");
    setError("");
    try {
      const r = await pyRunner.run(reference, { functionName: form.function_name, tests: parsed.tests, timeoutMs: 8000 });
      const failed = r.tests.find((t) => t.error);
      if (r.error || failed) throw new Error(r.error ?? `Эталон упал на ${JSON.stringify(failed?.args)}: ${failed?.error}`);
      setRows((rs) => rs.map((row, i) => ({ ...row, expected: JSON.stringify(r.tests[i].actual) })));
      setMsg("Ожидаемые значения заполнены по эталонному решению.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  const rubric = fullRubric(form.rubric as Partial<Rubric> | undefined);
  const save = async () => {
    if (parsed.error) return setError(parsed.error);
    const rErr = rubricError(rubric);
    if (rErr) return setError(`Критерии оценки: ${rErr}`);
    setBusy("save");
    setError("");
    setMsg("");
    try {
      const body = { ...form, tests: parsed.tests, group_name: form.group_name || null, rubric: { ...rubric, criteria: rubric.criteria.map((c) => ({ ...c, name: c.name.trim() })) } };
      const saved = selected === "new" ? await api.createTask(body) : await api.updateTask(selected as number, body);
      await load();
      open(saved, true);
      setMsg("Сохранено.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  const remove = async () => {
    if (typeof selected !== "number" || !confirm("Удалить задание? Это нельзя отменить.")) return;
    try {
      await api.deleteTask(selected);
      await load();
      setSelected(null);
      setPicked((s) => { const n = new Set(s); n.delete(selected); return n; });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="split">
      <aside className="panel tasks-aside">
        <div className="panel-head">
          <h3>Задания <span className="muted small">{shown.length === tasks.length ? tasks.length : `${shown.length} из ${tasks.length}`}</span></h3>
          <div className="row">
            <button className={`btn ${picking ? "active-toggle" : ""}`} aria-pressed={picking}
              onClick={() => { setPicking(!picking); setPicked(new Set()); setBulkForm(""); setBulkMsg(""); }}>
              {picking ? "Готово" : "Выбрать"}
            </button>
            <button className="btn primary" onClick={() => open("new")}>+ Новое</button>
          </div>
        </div>
        <div className="row small exchange">
          <button className="btn small ghost" onClick={exportTasks} disabled={!shown.length}
            title="Скачать задания с тестами в JSON-файл">
            ⭳ Экспорт {picking && picked.size ? `выбранных (${picked.size})` : `показанных (${shown.length})`}
          </button>
          <button className="btn small ghost" onClick={() => fileInput.current?.click()} title="Загрузить задания из JSON-файла">⭱ Импорт</button>
          <input ref={fileInput} type="file" accept="application/json,.json" hidden
            onChange={(e) => e.target.files?.[0] && importTasks(e.target.files[0])} />
        </div>
        {exchange && (
          <div className={`notice ${exchange.ok ? "info" : "error"} small`}>
            {exchange.text}
            {exchange.details && exchange.details.length > 0 && (
              <details><summary>Подробнее</summary><ul>{exchange.details.map((d, i) => <li key={i}>{d}</li>)}</ul></details>
            )}
          </div>
        )}
        <TaskFilterBar value={filter} onChange={setFilter} tasks={tasks} groups={groups.map((g) => g.group_name)}
          controls={["topic", "status", "group", "deadline", "activity", "sort"]} />

        {picking && (
          <div className="bulk-bar">
            <label className="row small">
              <input type="checkbox" checked={allShownPicked}
                onChange={() => setPicked(allShownPicked ? new Set() : new Set(shown.map((t) => t.id)))} />
              {picked.size ? `Выбрано: ${picked.size}` : "Выбрать все показанные"}
            </label>
            {picked.size > 0 && (
              <>
                <div className="row">
                  <button className="btn small" onClick={() => bulk({ published: true }, "Опубликовано")}>Опубликовать</button>
                  <button className="btn small" onClick={() => bulk({ published: false }, "Снято с публикации")}>В черновики</button>
                  <select className="small" value="" aria-label="Сложность выбранных"
                    onChange={(e) => e.target.value && bulk({ difficulty: Number(e.target.value) }, "Сложность изменена")}>
                    <option value="">Сложность…</option>
                    {[1, 2, 3].map((n) => <option key={n} value={n}>{DIFFICULTY[n]}</option>)}
                  </select>
                  <button className="btn small" onClick={() => { setBulkForm(bulkForm === "group" ? "" : "group"); setBulkValue(""); }}>Группа…</button>
                  <button className="btn small" onClick={() => { setBulkForm(bulkForm === "deadline" ? "" : "deadline"); setBulkValue(""); }}>Срок…</button>
                </div>
                {bulkForm === "group" && (
                  <div className="row">
                    <input type="text" list="groups-list-bulk" placeholder="пусто — для всех групп" value={bulkValue}
                      onChange={(e) => setBulkValue(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
                    <button className="btn small primary" onClick={() => bulk({ group_name: bulkValue.trim() || null }, "Группа назначена")}>Применить</button>
                    <datalist id="groups-list-bulk">{groups.map((g) => <option key={g.group_name} value={g.group_name} />)}</datalist>
                  </div>
                )}
                {bulkForm === "deadline" && (
                  <div className="row">
                    <input type="datetime-local" value={bulkValue} onChange={(e) => setBulkValue(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
                    <button className="btn small primary" disabled={!bulkValue}
                      onClick={() => bulk({ deadline: new Date(bulkValue).toISOString() }, "Срок назначен")}>Применить</button>
                    <button className="btn small" onClick={() => bulk({ deadline: null }, "Срок убран")}>Убрать срок</button>
                  </div>
                )}
              </>
            )}
            {bulkMsg && <div className="small muted">{bulkMsg}</div>}
          </div>
        )}

        <div className="task-list vertical scrollable tall">
          {shown.length === 0 && <div className="muted small">Нет заданий под эти фильтры.</div>}
          {shown.map((t) => {
            const past = t.deadline && toDate(t.deadline).getTime() < Date.now();
            return (
              <div key={t.id} className={`task-row ${picking ? "picking" : ""}`}>
                {picking && (
                  <input type="checkbox" checked={picked.has(t.id)} onChange={() => togglePick(t.id)} aria-label={`Выбрать «${t.title}»`} />
                )}
                <button className={`task-item ${selected === t.id ? "active" : ""}`}
                  onClick={() => (picking ? togglePick(t.id) : open(t))}>
                  <div className="t">
                    {t.title}
                    {!t.published && <span className="chip gray small" style={{ marginLeft: 6 }}>черновик</span>}
                  </div>
                  <div className="muted small">
                    <Difficulty level={t.difficulty} /> {t.topic} · {t.group_name ?? "все группы"}
                    {t.deadline && <> · <span className={past ? "fail" : ""}>до {fmtDate(t.deadline)}</span></>}
                  </div>
                  <div className="muted small">
                    {t.stats?.students ? <>решали {t.stats.students} · ср. {t.stats.mean ?? "—"}</> : "ещё никто не решал"}
                    {t.max_attempts && <> · попыток {t.max_attempts}</>}
                  </div>
                </button>
              </div>
            );
          })}
        </div>
      </aside>

      <section>
        {selected === null ? (
          <div className="panel muted">Выберите задание из списка или создайте новое.</div>
        ) : (
          <div className="panel form-grid">
            <div className="panel-head">
              <h2>
                {selected === "new" ? "Новое задание" : form.title || "Задание"}
                {dirty && <span className="chip medium small" style={{ marginLeft: 8, verticalAlign: "middle" }}>не сохранено</span>}
              </h2>
              <div className="row">
                {typeof selected === "number" && <button className="btn" onClick={duplicate}>Копия</button>}
                <label className="row small"><input type="checkbox" checked={form.published} onChange={(e) => set("published", e.target.checked)} /> Опубликовано</label>
                {typeof selected === "number" && <button className="btn danger" onClick={remove}>Удалить</button>}
                <button className="btn primary" disabled={!!busy} onClick={save}>{busy === "save" ? "Сохранение…" : "Сохранить"}</button>
              </div>
            </div>
            {error && <div className="notice error">{error}</div>}
            {msg && <div className="notice info">{msg}</div>}

            <div className="fields">
              <label className="field wide">Название<input type="text" value={form.title} onChange={(e) => set("title", e.target.value)} /></label>
              <label className="field">Тема<input type="text" value={form.topic} onChange={(e) => set("topic", e.target.value)} placeholder="Циклы, строки…" /></label>
              <label className="field">Имя функции<input type="text" className="mono" value={form.function_name} onChange={(e) => renameFunction(e.target.value)} /></label>
              <label className="field">Группа
                <input type="text" list="groups-list" value={form.group_name ?? ""} placeholder="все группы" onChange={(e) => set("group_name", e.target.value || null)} />
                <datalist id="groups-list">{groups.map((g) => <option key={g.group_name} value={g.group_name} />)}</datalist>
              </label>
              <label className="field">Срок сдачи
                <input type="datetime-local" value={toLocalInput(form.deadline)}
                  onChange={(e) => set("deadline", e.target.value ? new Date(e.target.value).toISOString() : null)} />
              </label>
              <label className="field">Сложность
                <select value={form.difficulty} onChange={(e) => set("difficulty", Number(e.target.value))}>
                  {[1, 2, 3].map((n) => <option key={n} value={n}>{DIFFICULTY[n]}</option>)}
                </select>
              </label>
              <label className="field">Лимит попыток
                <input type="number" min={1} value={form.max_attempts ?? ""} placeholder="без лимита"
                  onChange={(e) => set("max_attempts", e.target.value ? Number(e.target.value) : null)} />
              </label>
            </div>

            <label className="field">Условие
              <textarea rows={4} value={form.description} onChange={(e) => set("description", e.target.value)} />
            </label>

            <div className="field">Шаблон кода для студента
              <div className="editor-wrap">
                <CodeMirror value={form.starter_code} height="160px" extensions={[python()]} onChange={(v) => set("starter_code", v)} basicSetup={{ tabSize: 4 }} />
              </div>
            </div>

            <div>
              <div className="panel-head" style={{ margin: "8px 0" }}>
                <div>
                  <h3>Тесты</h3>
                  <div className="muted small">Аргументы — JSON-массив, ожидаемое — JSON. Граничные тесты студент не видит в примерах.</div>
                </div>
                <button className="btn" onClick={() => setRows((rs) => [...rs, { args: "[]", expected: "", kind: "basic" }])}>+ Тест</button>
              </div>
              <div className="table-scroll">
                <table className="tests-edit">
                  <thead><tr><th>#</th><th>Аргументы</th><th>Ожидается</th><th>Тип</th><th /></tr></thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i}>
                        <td className="muted">{i + 1}</td>
                        <td><input type="text" className="mono" value={r.args} onChange={(e) => setRow(i, { args: e.target.value })} /></td>
                        <td><input type="text" className="mono" value={r.expected} onChange={(e) => setRow(i, { expected: e.target.value })} /></td>
                        <td>
                          <select value={r.kind} onChange={(e) => setRow(i, { kind: e.target.value as TestRow["kind"] })}>
                            <option value="basic">базовый</option>
                            <option value="edge">граничный</option>
                          </select>
                        </td>
                        <td><button className="btn ghost" aria-label="Удалить тест" onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>✕</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {parsed.error && <div className="muted small fail" style={{ marginTop: 6 }}>{parsed.error}</div>}
            </div>

            <RubricEditor value={rubric} onChange={(r) => set("rubric", r)} />

            <details>
              <summary className="muted small" style={{ cursor: "pointer" }}>Заполнить ожидаемые значения из эталонного решения</summary>
              <div className="editor-wrap" style={{ marginTop: 8 }}>
                <CodeMirror value={reference} height="140px" extensions={[python()]} onChange={setReference}
                  placeholder={`def ${form.function_name}(...):\n    ...`} basicSetup={{ tabSize: 4 }} />
              </div>
              <button className="btn" style={{ marginTop: 8 }} disabled={!reference.trim() || !!busy} onClick={fillFromReference}>
                {busy === "ref" ? "Выполняется…" : "Запустить эталон и заполнить «Ожидается»"}
              </button>
              <div className="muted small" style={{ marginTop: 4 }}>Эталон выполняется только у вас в браузере и нигде не сохраняется.</div>
            </details>
          </div>
        )}
      </section>
    </div>
  );
}

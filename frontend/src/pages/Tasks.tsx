import { useEffect, useMemo, useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import Difficulty from "../components/Difficulty";
import { api, DIFFICULTY, fmtDate, type Group, type Task, type TaskInput, type TaskTest } from "../api";
import { pyRunner } from "../pyRunner";

interface TestRow { args: string; expected: string; kind: "basic" | "edge" }

const EMPTY: TaskInput = {
  title: "", topic: "", description: "", function_name: "solve",
  starter_code: "def solve(x):\n    \"\"\"Опишите, что возвращает функция.\"\"\"\n    pass\n",
  tests: [{ args: [1], expected: 1, kind: "basic" }],
  deadline: null, max_attempts: null, group_name: null, published: true, difficulty: 1,
};

const toRows = (tests: TaskTest[]): TestRow[] =>
  tests.map((t) => ({ args: JSON.stringify(t.args), expected: JSON.stringify(t.expected), kind: t.kind }));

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

  const load = () => api.tasks().then(setTasks).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    api.groups().then(setGroups).catch(() => {});
  }, []);

  const open = (t: Task | "new") => {
    setError("");
    setMsg("");
    setReference("");
    if (t === "new") {
      setSelected("new");
      setForm(EMPTY);
      setRows(toRows(EMPTY.tests));
    } else {
      setSelected(t.id);
      setForm({ ...t, published: !!t.published });
      setRows(toRows(t.tests));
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

  const save = async () => {
    if (parsed.error) return setError(parsed.error);
    setBusy("save");
    setError("");
    setMsg("");
    try {
      const body = { ...form, tests: parsed.tests, group_name: form.group_name || null };
      const saved = selected === "new" ? await api.createTask(body) : await api.updateTask(selected as number, body);
      await load();
      open(saved);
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
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="split">
      <aside className="panel">
        <div className="panel-head">
          <h3>Задания</h3>
          <button className="btn primary" onClick={() => open("new")}>+ Новое</button>
        </div>
        <div className="task-list vertical">
          {tasks.map((t) => (
            <button key={t.id} className={`task-item ${selected === t.id ? "active" : ""}`} onClick={() => open(t)}>
              <div className="t">{t.title}</div>
              <div className="muted small">
                <Difficulty level={t.difficulty} /> {t.topic} · {t.group_name ?? "все группы"}
                {t.deadline && <> · до {fmtDate(t.deadline)}</>}
              </div>
              {!t.published && <span className="chip gray small">черновик</span>}
            </button>
          ))}
        </div>
      </aside>

      <section>
        {selected === null ? (
          <div className="panel muted">Выберите задание из списка или создайте новое.</div>
        ) : (
          <div className="panel form-grid">
            <div className="panel-head">
              <h2>{selected === "new" ? "Новое задание" : form.title || "Задание"}</h2>
              <div className="row">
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

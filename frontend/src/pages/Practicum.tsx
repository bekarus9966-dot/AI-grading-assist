import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import { keymap } from "@codemirror/view";
import Difficulty from "../components/Difficulty";
import { applyFilter, TaskFilterBar, useStoredFilter } from "../components/TaskFilters";
import { api, DIFFICULTY, fmt, fmtDate, toDate, type Hint, type Me, type Review, type Student, type SubmissionRow, type Task, type TestResult } from "../api";
import { isLowMemoryDevice, pyRunner, type RunResult } from "../pyRunner";
import ReviewCard, { type ReviewPhase } from "../components/ReviewCard";
import SubmissionViewer from "../components/SubmissionViewer";

const POLL_MS = 2000;
const POLL_LIMIT_MS = 120_000;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const codeKey = (taskId: number, studentId: number) => `codeassess:code:${taskId}:${studentId}`;

export default function Practicum({ me, llmAvailable }: { me: Me; llmAvailable: boolean }) {
  const isTeacher = me.role === "teacher";

  // Desktop: get Python ready while the student reads the task. Phones: wait for the first run.
  useEffect(() => {
    if (!isLowMemoryDevice()) pyRunner.warmup().catch(() => {});
  }, []);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [taskId, setTaskId] = useState<number | null>(null);
  const [studentId, setStudentId] = useState<number | null>(null);
  const [code, setCode] = useState("");
  const [run, setRun] = useState<RunResult | null>(null);
  const [busy, setBusy] = useState<"" | "run" | "tests">("");
  const [phase, setPhase] = useState<ReviewPhase>("");
  const [slow, setSlow] = useState(false);
  const [review, setReview] = useState<Review | null>(null);
  const [reviewSub, setReviewSub] = useState<number | null>(null);
  const [cached, setCached] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  /** The submission whose AI review is being awaited; cleared when the task or student changes. */
  const polling = useRef<number | null>(null);
  const [useLlm, setUseLlm] = useState(true);
  const [history, setHistory] = useState<SubmissionRow[]>([]);
  const [error, setError] = useState("");
  const [newStudent, setNewStudent] = useState("");
  const [hints, setHints] = useState<{ list: Hint[]; max: number; penalty: number }>({ list: [], max: 3, penalty: 5 });
  const [hintBusy, setHintBusy] = useState(false);
  const [saved, setSaved] = useState<"" | "saving" | "saved" | "local">("");
  const saveTimer = useRef<number>();

  useEffect(() => {
    const studentsReq: Promise<Student[]> = isTeacher
      ? api.students()
      : Promise.resolve(me.student_id ? [{ id: me.student_id, name: me.name, group_name: "" }] : []);
    Promise.all([api.tasks(), studentsReq])
      .then(([t, s]) => {
        setTasks(t);
        setStudents(s);
        // Students open on the task the adaptive picker suggests for their level.
        setTaskId((t.find((x) => x.recommended) ?? t[0])?.id ?? null);
        setStudentId(s[0]?.id ?? null);
      })
      .catch((e) => setError(`Не удалось загрузить данные: ${e.message}`));
  }, [isTeacher, me]);

  const task = useMemo(() => tasks.find((t) => t.id === taskId) ?? null, [tasks, taskId]);
  /** Suggested tasks first (students), then by difficulty as the API returns them. */
  const [filter, setFilter] = useStoredFilter("practicum-filter");
  const orderedTasks = useMemo(() => {
    const shown = applyFilter(tasks, filter);
    return [...shown.filter((t) => t.recommended), ...shown.filter((t) => !t.recommended)];
  }, [tasks, filter]);

  // Reset the workspace only when the task or the student actually changes. The task list is refetched after a
  // submission (level and suggestions may change), which replaces the task object but must not wipe the review.
  const taskRef = useRef(task);
  taskRef.current = task;
  const openTaskId = task?.id ?? null;
  useEffect(() => {
    const task = taskRef.current;
    if (!task || !studentId) return;
    let cancelled = false;
    const local = localStorage.getItem(codeKey(task.id, studentId));
    setCode(local ?? task.starter_code);
    setRun(null);
    setReview(null);
    setReviewSub(null);
    setCached(false);
    setPhase("");
    polling.current = null;
    setSaved("");
    // The server copy follows the student across devices; it wins over this browser's copy.
    api.draft(task.id, studentId)
      .then((d) => { if (!cancelled && d.code !== null) setCode(d.code); })
      .catch(() => {});
    api.submissions({ task_id: task.id, student_id: studentId }).then((h) => {
      if (cancelled) return;
      setHistory(h);
      // Show the latest attempt's review (and keep waiting if the AI is still on it, e.g. after a page reload).
      if (h[0]) {
        api.reviewStatus(h[0].id).then((s) => {
          if (cancelled || !s.review) return;
          setReview(s.review);
          setReviewSub(h[0].id);
          if (s.review_state === "pending") waitForReview(h[0].id);
        }).catch(() => {});
      }
    }).catch(() => setHistory([]));
    api.hints(task.id, studentId).then((h) => setHints({ list: h.hints, max: h.max, penalty: h.penalty })).catch(() => {});
    return () => { cancelled = true; };
  }, [openTaskId, studentId]);

  const onChange = (v: string) => {
    setCode(v);
    if (!task || !studentId) return;
    localStorage.setItem(codeKey(task.id, studentId), v);
    setSaved("saving");
    window.clearTimeout(saveTimer.current);
    const [tid, sid] = [task.id, studentId];
    saveTimer.current = window.setTimeout(() => {
      api.saveDraft(tid, v, sid).then(() => setSaved("saved")).catch(() => setSaved("local"));
    }, 1200);
  };

  const askHint = async () => {
    if (!task || !studentId) return;
    if (!confirm(`Подсказка снизит итоговый балл за задание на ${hints.penalty}. Продолжить?`)) return;
    setHintBusy(true);
    setError("");
    try {
      const h = await api.requestHint({ task_id: task.id, student_id: studentId, code, test_results: run?.tests ?? [] });
      setHints((prev) => ({ ...prev, list: [...prev.list, h], max: h.max }));
    } catch (e) {
      setError(`Подсказка недоступна: ${(e as Error).message}`);
    } finally {
      setHintBusy(false);
    }
  };

  const execute = useCallback(
    async (withTests: boolean): Promise<RunResult | null> => {
      if (!task) return null;
      setBusy(withTests ? "tests" : "run");
      setError("");
      try {
        const r = await pyRunner.run(code, withTests ? { functionName: task.function_name, tests: task.tests } : {});
        setRun(r);
        return r;
      } catch (e) {
        setError(`Python недоступен: ${(e as Error).message}`);
        return null;
      } finally {
        setBusy("");
      }
    },
    [code, task],
  );

  const refreshAfterReview = (taskId: number, sid: number) => {
    api.submissions({ task_id: taskId, student_id: sid }).then(setHistory).catch(() => {});
    if (!isTeacher) api.tasks().then(setTasks).catch(() => {}); // the level and suggestions may have changed
  };

  /** Polls until the background AI review is saved; stops if the student opens another task. */
  async function waitForReview(subId: number) {
    polling.current = subId;
    setPhase("pending");
    const started = Date.now();
    while (polling.current === subId && Date.now() - started < POLL_LIMIT_MS) {
      await sleep(POLL_MS);
      if (polling.current !== subId) return;
      try {
        const s = await api.reviewStatus(subId);
        if (polling.current !== subId) return;
        if (s.review) setReview(s.review);
        if (s.review_state === "done") break;
      } catch { /* a network blip: keep waiting */ }
    }
    if (polling.current !== subId) return;
    polling.current = null;
    setPhase("");
    if (task && studentId) refreshAfterReview(task.id, studentId);
  }

  const checkWithAi = async () => {
    if (!task || !studentId) return;
    setError("");
    setPhase("tests");
    const r = await execute(true);
    if (!r) return setPhase("");
    setPhase("saving");
    setSlow(false);
    const slowTimer = window.setTimeout(() => setSlow(true), 4000);
    try {
      const res = await api.submit({
        task_id: task.id, student_id: studentId, code, stdout: r.stdout,
        stderr: [r.stderr, r.error].filter(Boolean).join("\n"), test_results: r.tests, use_llm: useLlm,
      });
      setReview(res.review);
      setReviewSub(res.submission_id);
      setCached(res.cached);
      refreshAfterReview(task.id, studentId);
      if (res.review_state === "pending") waitForReview(res.submission_id);
      else setPhase("");
    } catch (e) {
      setError(`Ошибка проверки: ${(e as Error).message}`);
      setPhase("");
    } finally {
      window.clearTimeout(slowTimer);
      setSlow(false);
    }
  };

  const retryReview = async () => {
    if (!reviewSub) return;
    setRetrying(true);
    setError("");
    try {
      await api.retryReview(reviewSub);
      setCached(false);
      waitForReview(reviewSub);
    } catch (e) {
      setError(`Не удалось запросить разбор: ${(e as Error).message}`);
    } finally {
      setRetrying(false);
    }
  };

  const addStudent = async () => {
    if (newStudent.trim().length < 2) return;
    const s = await api.createStudent(newStudent.trim(), "ПИ-21");
    setStudents((prev) => [...prev, s].sort((a, b) => a.name.localeCompare(b.name)));
    setStudentId(s.id);
    setNewStudent("");
  };

  const runKeys = useMemo(
    () => keymap.of([{ key: "Ctrl-Enter", run: () => { execute(false); return true; } }]),
    [execute],
  );

  const passed = run?.tests.filter((t) => t.passed).length ?? 0;
  const checking = phase === "tests" || phase === "saving";
  const attemptsLeft = task?.max_attempts ? Math.max(0, task.max_attempts - history.length) : null;
  const outOfAttempts = !isTeacher && attemptsLeft === 0;
  const overdue = !!task?.deadline && toDate(task.deadline) < new Date();

  return (
    <div className="practicum">
      <aside className="panel">
        {isTeacher ? (
          <>
            <h4>Обучающийся</h4>
            <select style={{ width: "100%", margin: "8px 0" }} value={studentId ?? ""} onChange={(e) => setStudentId(Number(e.target.value))}>
              {students.map((s) => <option key={s.id} value={s.id}>{s.name} · {s.group_name}</option>)}
            </select>
            <div className="row" style={{ marginBottom: 16 }}>
              <input type="text" placeholder="Новый студент" value={newStudent} onChange={(e) => setNewStudent(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
              <button className="btn" onClick={addStudent}>+</button>
            </div>
          </>
        ) : (
          <div style={{ marginBottom: 16 }}>
            <h4>Обучающийся</h4>
            <div style={{ marginTop: 6 }}><b>{me.name}</b></div>
            <div className="muted small">{me.email}</div>
          </div>
        )}
        <h4>Задания <span className="muted">{orderedTasks.length === tasks.length ? tasks.length : `${orderedTasks.length} из ${tasks.length}`}</span></h4>
        <div style={{ marginTop: 8 }}>
          <TaskFilterBar value={filter} onChange={setFilter} tasks={tasks} controls={["topic"]} />
        </div>
        {!isTeacher && tasks.some((t) => t.recommended) && (
          <div className="muted small" style={{ marginTop: 4 }}>★ — подобрано под ваш уровень</div>
        )}
        <div className="task-list scrollable" style={{ marginTop: 8 }}>
          {orderedTasks.map((t) => (
            <button key={t.id} className={`task-item ${t.id === taskId ? "active" : ""} ${t.recommended ? "recommended" : ""}`} onClick={() => setTaskId(t.id)}>
              <div className="t">
                {t.recommended && <span className="star" aria-label="Рекомендуем">★ </span>}
                {t.title}{isTeacher && !t.published && <span className="chip gray small" style={{ marginLeft: 6 }}>черновик</span>}
              </div>
              <div className="muted small">
                <Difficulty level={t.difficulty} /> {t.topic}{t.deadline ? ` · до ${fmtDate(t.deadline)}` : ""}
              </div>
              {t.recommended && <div className="small rec-reason">{t.recommended}</div>}
            </button>
          ))}
        </div>
      </aside>

      <section>
        {error && <div className="notice error" style={{ marginBottom: 12 }}>{error}</div>}
        {task && (
          <div className="panel">
            <div className="panel-head">
              <div>
                <h2>{task.title}</h2>
                <span className="chip">{task.topic}</span> <span className="chip gray"><Difficulty level={task.difficulty} /> {DIFFICULTY[task.difficulty]}</span>{" "}
                <span className="muted small mono">{task.function_name}()</span>
              </div>
              <div className="task-meta">
                {task.deadline && (
                  <span className={`chip ${overdue ? "low" : "medium"}`}>{overdue ? "Срок прошёл" : "Сдать до"} {fmtDate(task.deadline)}</span>
                )}
                {task.max_attempts && <span className={`chip ${attemptsLeft === 0 ? "low" : "gray"}`}>Попыток осталось: {attemptsLeft} из {task.max_attempts}</span>}
              </div>
            </div>
            {overdue && !isTeacher && <div className="notice small" style={{ marginBottom: 8 }}>Срок сдачи прошёл: решение можно отправить, но оно будет отмечено как просроченное.</div>}
            <p style={{ marginTop: 0 }}>{task.description}</p>
            <details>
              <summary className="muted small" style={{ cursor: "pointer" }}>Примеры тестов</summary>
              <ul className="mono">
                {task.tests.filter((t) => t.kind === "basic").map((t, i) => (
                  <li key={i}>{task.function_name}({t.args.map(fmt).join(", ")}) → {fmt(t.expected)}</li>
                ))}
              </ul>
              <div className="muted small">+ скрытые граничные случаи ({task.tests.filter((t) => t.kind === "edge").length})</div>
            </details>
          </div>
        )}

        <div className="panel">
          <div className="editor-wrap">
            <CodeMirror value={code} height="340px" extensions={[python(), runKeys]} onChange={onChange} basicSetup={{ tabSize: 4 }} />
          </div>
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn" disabled={!!busy || checking} onClick={() => execute(false)}>{busy === "run" ? "Выполняется…" : "▶ Запустить"}</button>
            <button className="btn" disabled={!!busy || checking} onClick={() => execute(true)}>{busy === "tests" && !checking ? "Тесты…" : "Прогнать тесты"}</button>
            <button className="btn primary" disabled={!!busy || checking || phase === "pending" || !studentId || outOfAttempts} onClick={checkWithAi}
              title={outOfAttempts ? "Попытки по заданию закончились" : phase === "pending" ? "Дождитесь разбора ИИ предыдущей попытки" : ""}>
              {checking ? "Проверка…" : phase === "pending" ? "ИИ разбирает…" : outOfAttempts ? "Попытки закончились" : "Проверить и сохранить"}
            </button>
            <label className="row small muted" title={llmAvailable ? "" : "ИИ не настроен на сервере — будет автоматическая проверка"}>
              <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} disabled={!llmAvailable} />
              Разбор ИИ {llmAvailable ? "" : "(недоступен)"}
            </label>
            <span className="spacer" />
            <button className="btn ghost small" onClick={() => task && onChange(task.starter_code)}>Сбросить код</button>
            <span className="muted small kbd-hint">Ctrl+Enter — запуск</span>
            {saved && <span className="muted small save-state">{{ saving: "Сохранение…", saved: "Черновик сохранён", local: "Сохранено только в браузере" }[saved]}</span>}
          </div>
        </div>

        <div className="panel">
          <div className="panel-head">
            <h3>Консоль</h3>
            {run && <span className="muted small">{run.durationMs} мс</span>}
          </div>
          <pre className="console">
            {!run && <span className="sys">Нажмите «Запустить», чтобы выполнить код в браузере (Pyodide/WebAssembly).</span>}
            {run?.stdout}
            {run?.stderr && <span className="err">{run.stderr}</span>}
            {run?.error && <span className="err">{run.error}</span>}
            {run && !run.stdout && !run.stderr && !run.error && <span className="sys">(нет вывода)</span>}
          </pre>
          {run && run.tests.length > 0 && <TestsTable tests={run.tests} passed={passed} fn={task?.function_name ?? ""} />}
        </div>
      </section>

      <aside>
        <ReviewCard review={review} phase={phase} slow={slow} isTeacher={isTeacher} cached={cached}
          testsLine={run ? `${passed}/${run.tests.length} пройдено` : undefined}
          onRetry={reviewSub && llmAvailable ? retryReview : undefined} retrying={retrying} />
        <div className="panel">
          <div className="panel-head" style={{ marginBottom: 8 }}>
            <h3>Подсказки</h3>
            <span className="muted small">{hints.list.length} из {hints.max} · −{hints.penalty} за каждую</span>
          </div>
          {hints.list.length === 0 && <div className="muted small">Застряли? Подсказка направит к следующему шагу, но не покажет готовое решение.</div>}
          <ol className="hints">
            {hints.list.map((h, i) => <li key={h.id ?? i}>{h.text}</li>)}
          </ol>
          <button className="btn" disabled={hintBusy || hints.list.length >= hints.max || !studentId} onClick={askHint}>
            {hintBusy ? "Думаю…" : hints.list.length >= hints.max ? "Подсказки закончились" : `Получить подсказку (−${hints.penalty})`}
          </button>
        </div>
        <div className="panel">
          <h3 style={{ marginBottom: 4 }}>История попыток</h3>
          {history.length === 0 ? <div className="muted small">Попыток пока нет.</div>
            : <div className="muted small" style={{ marginBottom: 6 }}>Нажмите на попытку: код, изменения и комментарии преподавателя.</div>}
          <table className="history">
            <tbody>
              {history.slice(0, 10).map((h, i) => {
                const prev = history[i + 1];
                const delta = prev ? h.score - prev.score : null;
                return (
                  <tr key={h.id} className="clickable" tabIndex={0} onClick={() => setViewing(h.id)}
                    onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setViewing(h.id)}>
                    <td className="small muted">{fmtDate(h.created_at)}</td>
                    <td className="small">{h.tests_passed}/{h.tests_total}</td>
                    <td className="small">
                      <span className="chip gray">{h.review_state === "pending" ? "ИИ…" : h.mode === "llm" ? "ИИ" : h.mode === "demo" ? "демо" : "авто"}</span>
                      {h.comments > 0 && <span className="chip" style={{ marginLeft: 4 }} title="Комментарии">💬 {h.comments}</span>}
                    </td>
                    <td className="num">
                      <b>{h.score.toFixed(0)}</b>
                      {delta !== null && delta !== 0 && <div className={`small ${delta > 0 ? "pass" : "fail"}`}>{delta > 0 ? "+" : ""}{delta.toFixed(0)}</div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {viewing !== null && (
          <SubmissionViewer submissionId={viewing} isTeacher={isTeacher} onClose={() => setViewing(null)}
            onChanged={() => task && studentId && api.submissions({ task_id: task.id, student_id: studentId }).then(setHistory).catch(() => {})} />
        )}
      </aside>
    </div>
  );
}

function TestsTable({ tests, passed, fn }: { tests: TestResult[]; passed: number; fn: string }) {
  return (
    <>
      <div className="row" style={{ margin: "12px 0 6px" }}>
        <h3>Тесты</h3>
        <span className={passed === tests.length ? "pass" : "fail"}>{passed}/{tests.length} пройдено</span>
      </div>
      <table>
        <thead>
          <tr><th>Вызов</th><th>Ожидалось</th><th>Получено</th><th>Тип</th><th /></tr>
        </thead>
        <tbody>
          {tests.map((t, i) => (
            <tr key={i}>
              <td className="mono">{fn}({t.args.map(fmt).join(", ")})</td>
              <td className="mono">{fmt(t.expected)}</td>
              <td className="mono">{t.error ? <span className="fail">{t.error}</span> : fmt(t.actual)}</td>
              <td><span className={`chip ${t.kind === "edge" ? "medium" : "gray"}`}>{t.kind === "edge" ? "граничный" : "базовый"}</span></td>
              <td className={t.passed ? "pass" : "fail"}>{t.passed ? "✓" : "✗"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

import { useEffect, useState } from "react";
import { api, fmtDate, LEVEL_COLOR, scoreLevel, type GradeCell, type Gradebook, type Group, type Similarity, type Student, type Task } from "../api";
import ProgressView from "./Progress";
import Difficulty from "../components/Difficulty";
import DemoGrades from "../components/DemoGrades";
import ImportStudents from "../components/ImportStudents";
import SubmissionViewer from "../components/SubmissionViewer";
import TaskStats from "../components/TaskStats";
import { applyFilter, TaskFilterBar, useStoredFilter } from "../components/TaskFilters";

type Tab = "grades" | "tasks" | "similarity";

export default function GradebookPage() {
  const [tab, setTab] = useState<Tab>("grades");
  const [groups, setGroups] = useState<Group[]>([]);
  const [group, setGroup] = useState("");
  useEffect(() => { api.groups().then(setGroups).catch(() => {}); }, []);

  return (
    <>
      <div className="panel-head">
        <h2>Журнал</h2>
        <div className="row">
          <label className="field inline">Группа
            <select value={group} onChange={(e) => setGroup(e.target.value)}>
              <option value="">Все группы</option>
              {groups.map((g) => <option key={g.group_name} value={g.group_name}>{g.group_name} ({g.students})</option>)}
            </select>
          </label>
          <div className="source-tabs">
            <button className={tab === "grades" ? "active" : ""} onClick={() => setTab("grades")}>Оценки</button>
            <button className={tab === "tasks" ? "active" : ""} onClick={() => setTab("tasks")}>По заданиям</button>
            <button className={tab === "similarity" ? "active" : ""} onClick={() => setTab("similarity")}>Похожие решения</button>
          </div>
        </div>
      </div>
      {tab === "grades" && <Grades group={group} onGroupsChange={setGroups} />}
      {tab === "tasks" && <TaskStats group={group} />}
      {tab === "similarity" && <SimilarityTab group={group} />}
    </>
  );
}

function Grades({ group, onGroupsChange }: { group: string; onGroupsChange: (g: Group[]) => void }) {
  const [book, setBook] = useState<Gradebook | null>(null);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState<{ student: Student; taskId: number } | null>(null);
  const [profile, setProfile] = useState<Student | null>(null);
  const [importing, setImporting] = useState(false);
  const [demo, setDemo] = useState(false);
  const [filter, setFilter] = useStoredFilter("gradebook-columns");

  const load = () => api.gradebook(group || undefined).then(setBook).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [group]); // eslint-disable-line react-hooks/exhaustive-deps

  const download = async (format: "xlsx" | "csv") => {
    try {
      // Export exactly the columns on screen (all of them when nothing is filtered).
      await api.exportGradebook(format, group || undefined, cols.length === book?.tasks.length ? undefined : cols.map((t) => t.id));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const changeGroup = async (st: Student) => {
    const g = prompt(`Группа для «${st.name}»`, st.group_name);
    if (!g || g.trim() === st.group_name) return;
    await api.updateStudent(st.id, { group_name: g.trim() });
    await load();
    onGroupsChange(await api.groups());
  };

  const cols = book ? applyFilter(book.tasks, filter) : [];

  if (error) return <div className="notice error">{error}</div>;
  if (!book) return <div className="panel muted">Загрузка журнала…</div>;
  const editing = edit && book.rows.find((r) => r.student.id === edit.student.id)?.cells[String(edit.taskId)];

  return (
    <div className="grid">
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Ведомость{group && ` · ${group}`}</h3>
            <div className="muted small">
              Итог = последняя AI-оценка − {book.hint_penalty} за каждую подсказку; ручная оценка преподавателя заменяет итог.
              Нажмите на ячейку, чтобы поставить оценку, на имя — чтобы открыть прогресс студента.
            </div>
          </div>
          <div className="row">
            <button className="btn" onClick={() => setImporting(true)}>⬆ Импорт студентов</button>
            <button className="btn" onClick={() => setDemo(true)}>Заполнить демо-оценками</button>
            <button className="btn" onClick={() => download("xlsx")}>⬇ Excel</button>
            <button className="btn" onClick={() => download("csv")}>⬇ CSV</button>
          </div>
        </div>
        <TaskFilterBar inline value={filter} onChange={setFilter} tasks={book.tasks} activityLabel="сдавал"
          controls={["topic", "deadline", "activity", "sort"]} />
        <div className="muted small" style={{ marginBottom: 6 }}>
          Столбцов: {cols.length} из {book.tasks.length}. Оценку можно поставить по любому заданию, даже если студент его не сдавал.
        </div>
        <div className="legend-inline" style={{ marginBottom: 8 }}>
          <span><i style={{ background: LEVEL_COLOR.high }} />≥ 70</span>
          <span><i style={{ background: LEVEL_COLOR.medium }} />40–69</span>
          <span><i style={{ background: LEVEL_COLOR.low }} />&lt; 40</span>
          <span>✎ ручная оценка · ⏰ после срока · ? подсказки</span>
        </div>
        {book.rows.length === 0 ? <div className="muted">В этой группе нет студентов.</div> : (
          <div className="table-scroll gradebook">
            <table>
              <thead>
                <tr>
                  <th className="sticky-col">Студент</th>
                  {cols.map((t) => (
                    <th key={t.id} className="num" title={`${t.title} · ${t.topic}`}>
                      <div className="th-task"><Difficulty level={t.difficulty} /> {t.title}</div>
                      {t.deadline && <div className="muted small">до {fmtDate(t.deadline)}</div>}
                    </th>
                  ))}
                  <th className="num">Сдано</th><th className="num">Средний</th><th>Уровень</th>
                </tr>
              </thead>
              <tbody>
                {book.rows.map((r) => (
                  <tr key={r.student.id}>
                    <td className="sticky-col">
                      <button className="link" onClick={() => setProfile(r.student)}>{r.student.name}</button>
                      <div><button className="link muted small" title="Изменить группу" onClick={() => changeGroup(r.student)}>{r.student.group_name} ✎</button></div>
                    </td>
                    {cols.map((t) => {
                      const c = r.cells[String(t.id)];
                      return (
                        <td key={t.id} className="num">
                          {c ? <GradeButton c={c} onClick={() => setEdit({ student: r.student, taskId: t.id })} /> : <span className="muted">—</span>}
                        </td>
                      );
                    })}
                    <td className="num small">{r.summary.done}/{r.summary.assigned}</td>
                    <td className="num"><b>{r.summary.mean ?? "—"}</b></td>
                    <td className="small nowrap" title={r.level.reason}><Difficulty level={r.level.level} /> {r.level.label}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {edit && editing && (
        <GradeEditor key={`${edit.student.id}-${edit.taskId}`} student={edit.student} task={book.tasks.find((t) => t.id === edit.taskId)!}
          cell={editing} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />
      )}
      {demo && <DemoGrades group={group} onClose={() => setDemo(false)} onDone={load} />}
      {importing && (
        <ImportStudents defaultGroup={group} onClose={() => setImporting(false)}
          onDone={async () => { await load(); onGroupsChange(await api.groups()); }} />
      )}
      {profile && (
        <div className="modal-backdrop" onClick={() => setProfile(null)}>
          <div className="modal wide" onClick={(e) => e.stopPropagation()}>
            <div className="panel-head">
              <h3>Прогресс: {profile.name}</h3>
              <button className="btn ghost" onClick={() => setProfile(null)}>✕</button>
            </div>
            <ProgressView studentId={profile.id} embedded />
          </div>
        </div>
      )}
    </div>
  );
}

function GradeButton({ c, onClick }: { c: GradeCell; onClick: () => void }) {
  const title = [
    c.auto !== null && `AI: ${c.auto}`,
    c.penalty && `подсказки −${c.penalty}`,
    c.override !== null && `ручная: ${c.override}`,
    c.comment && `«${c.comment}»`,
    `попыток: ${c.attempts}${c.max_attempts ? ` из ${c.max_attempts}` : ""}`,
    c.late && "сдано после срока",
    c.missing && "не сдано в срок",
  ].filter(Boolean).join("\n");
  if (c.final === null) {
    return <button className={`grade empty ${c.missing ? "missing" : ""}`} title={title} onClick={onClick}>{c.missing ? "не сдано" : "·"}</button>;
  }
  return (
    <button className="grade" title={title} onClick={onClick} style={{ borderColor: LEVEL_COLOR[scoreLevel(c.final)] }}>
      {c.final.toFixed(0)}
      {c.override !== null && <sup>✎</sup>}
      {c.late && <sup>⏰</sup>}
      {c.hints > 0 && <sup>?{c.hints}</sup>}
    </button>
  );
}

function GradeEditor({ student, task, cell, onClose, onSaved }: {
  student: Student; task: Pick<Task, "id" | "title">; cell: GradeCell; onClose: () => void; onSaved: () => void;
}) {
  const [score, setScore] = useState(cell.override !== null ? String(cell.override) : "");
  const [comment, setComment] = useState(cell.comment);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [viewing, setViewing] = useState(false);

  const save = async (value: number | null) => {
    setBusy(true);
    setError("");
    try {
      await api.setGrade({ student_id: student.id, task_id: task.id, score: value, comment });
      onSaved();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  const valid = score.trim() !== "" && Number(score) >= 0 && Number(score) <= 100;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <div>
            <h3>{student.name}</h3>
            <div className="muted small">{task.title}</div>
          </div>
          <button className="btn ghost" onClick={onClose}>✕</button>
        </div>
        <dl className="facts">
          <dt>AI-оценка</dt><dd>{cell.auto ?? "нет попыток"}{cell.tests && ` (тесты ${cell.tests})`}</dd>
          <dt>Подсказки</dt><dd>{cell.hints}{cell.penalty ? ` (−${cell.penalty})` : ""}</dd>
          <dt>Попытки</dt><dd>{cell.attempts}{cell.max_attempts ? ` из ${cell.max_attempts}` : ""}</dd>
          <dt>Сдано</dt><dd>{cell.submitted_at ? fmtDate(cell.submitted_at) : "—"}{cell.late && <span className="chip low" style={{ marginLeft: 6 }}>после срока</span>}</dd>
          <dt>Итог сейчас</dt><dd><b>{cell.final ?? "—"}</b></dd>
        </dl>
        {cell.submission_id && (
          <button className="btn small" style={{ marginBottom: 10 }} onClick={() => setViewing(true)}>
            Открыть решение: код, изменения, комментарии к строкам
          </button>
        )}
        <label className="field">Ручная оценка (0–100)
          <input type="number" min={0} max={100} value={score} onChange={(e) => setScore(e.target.value)} placeholder="оставьте пустым — итог по AI" />
        </label>
        <label className="field">Комментарий для студента
          <textarea rows={3} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="например: защитил решение устно" />
        </label>
        {error && <div className="notice error small">{error}</div>}
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn primary" disabled={busy || !valid} onClick={() => save(Number(score))}>Сохранить оценку</button>
          {cell.override !== null && <button className="btn" disabled={busy} onClick={() => save(null)}>Вернуть оценку AI</button>}
        </div>
      </div>
      {viewing && cell.submission_id && (
        <div onClick={(e) => e.stopPropagation()}>
          <SubmissionViewer submissionId={cell.submission_id} isTeacher onClose={() => setViewing(false)} />
        </div>
      )}
    </div>
  );
}

function SimilarityTab({ group }: { group: string }) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskId, setTaskId] = useState(0);
  const [threshold, setThreshold] = useState(85);
  const [res, setRes] = useState<Similarity | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.tasks().then((t) => { setTasks(t); setTaskId(t[0]?.id ?? 0); }).catch((e) => setError(e.message));
  }, []);

  const check = async () => {
    setBusy(true);
    setError("");
    try {
      setRes(await api.similarity(taskId, group || undefined, threshold));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel">
      <div className="muted small" style={{ marginBottom: 12 }}>
        Сравниваются последние решения студентов по заданию. Имена переменных, строки и комментарии не учитываются,
        поэтому переименование не скрывает копию. Высокое сходство — повод поговорить со студентами, а не доказательство списывания.
      </div>
      <div className="row" style={{ alignItems: "flex-end", marginBottom: 12 }}>
        <label className="field">Задание
          <select value={taskId} onChange={(e) => setTaskId(Number(e.target.value))}>
            {tasks.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
        </label>
        <label className="field">Порог сходства, %
          <input type="number" min={50} max={100} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} style={{ width: 90 }} />
        </label>
        <button className="btn primary" disabled={!taskId || busy} onClick={check}>{busy ? "Сравниваю…" : "Проверить"}</button>
      </div>
      {error && <div className="notice error">{error}</div>}
      {res && (
        <>
          <div className="muted small" style={{ marginBottom: 8 }}>Сравнено решений: {res.compared}. Найдено пар: {res.pairs.length}.</div>
          {res.pairs.length === 0 && <div className="notice info">Похожих решений выше порога нет.</div>}
          {res.pairs.map((p) => (
            <details key={`${p.a.id}-${p.b.id}`} className="pair">
              <summary>
                <b className={p.similarity >= 95 ? "fail" : ""}>{p.similarity}%</b> · {p.a.student_name} ↔ {p.b.student_name}
                <span className="muted small"> ({fmtDate(p.a.created_at)} / {fmtDate(p.b.created_at)})</span>
              </summary>
              <div className="grid cols-2" style={{ marginTop: 8 }}>
                <div><div className="small muted">{p.a.student_name} · {p.a.group_name}</div><pre className="code-view">{p.a.code}</pre></div>
                <div><div className="small muted">{p.b.student_name} · {p.b.group_name}</div><pre className="code-view">{p.b.code}</pre></div>
              </div>
            </details>
          ))}
        </>
      )}
    </div>
  );
}

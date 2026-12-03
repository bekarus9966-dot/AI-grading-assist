import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, DIFFICULTY, fmtDate, LEVEL_COLOR, scoreLevel, type Progress } from "../api";
import Difficulty from "../components/Difficulty";
import SubmissionViewer from "../components/SubmissionViewer";

const AXIS = { fontSize: 11, fill: "#687385" };
const REC_ICON: Record<Progress["recommendations"][number]["kind"], string> = {
  deadline: "⏰", missing: "⚠", topic: "📘", error: "🔎", ok: "✓",
};

/** Student's own progress; the teacher opens the same view for any student from the gradebook. */
export default function ProgressView({ studentId, embedded = false }: { studentId?: number; embedded?: boolean }) {
  const [p, setP] = useState<Progress | null>(null);
  const [error, setError] = useState("");
  const [viewing, setViewing] = useState<number | null>(null);

  useEffect(() => {
    setP(null);
    api.progress(studentId).then(setP).catch((e) => setError(e.message));
  }, [studentId]);

  if (error) return <div className="notice error">{error}</div>;
  if (!p) return <div className="panel muted">Загрузка…</div>;

  const s = p.summary;
  const L = p.level;
  // The table lists tasks the student has worked on or that have a deadline, not the whole task bank.
  const rows = p.tasks.filter(({ task, grade }) => grade.attempts > 0 || grade.override !== null || task.deadline);
  const timeline = p.timeline.map((t, i) => ({ ...t, n: i + 1, label: fmtDate(t.created_at) }));

  return (
    <div className="grid">
      {!embedded && (
        <div className="panel-head" style={{ marginBottom: 0 }}>
          <div>
            <h2>Мой прогресс</h2>
            <div className="muted small">{p.student.name} · группа {p.student.group_name}</div>
          </div>
        </div>
      )}

      <div className="kpis four">
        <div className="kpi"><div className="v">{s.done}/{s.assigned}</div><div className="l">Сдано заданий</div></div>
        <div className="kpi"><div className="v" style={{ color: s.mean !== null ? LEVEL_COLOR[scoreLevel(s.mean)] : undefined }}>{s.mean ?? "—"}</div><div className="l">Средний итоговый балл</div></div>
        <div className="kpi"><div className="v">{s.late}</div><div className="l">Сдано после срока</div></div>
        <div className="kpi"><div className="v">{s.missing}</div><div className="l">Не сдано в срок</div></div>
      </div>

      <div className="panel level-card">
        <div className="level-head">
          <div>
            <div className="muted small">{embedded ? "Уровень студента" : "Ваш уровень"}</div>
            <div className="level-name"><Difficulty level={L.level} /> {L.label}</div>
          </div>
          <div className="level-steps" aria-label="Результаты по уровням">
            {[1, 2, 3].map((n) => {
              const b = L.by_level[String(n)];
              return (
                <div key={n} className={`level-step ${n === L.level ? "current" : ""}`}>
                  <div className="small">{DIFFICULTY[n]}</div>
                  <div className="muted small">{b.done ? `решено ${b.done}, ср. ${b.mean}` : "пока нет решений"}</div>
                </div>
              );
            })}
          </div>
        </div>
        <p className="small" style={{ margin: "10px 0 0" }}>{L.reason}{L.to_next && <> {L.to_next}</>}</p>
        {L.next.length > 0 && (
          <>
            <h4 style={{ margin: "14px 0 6px" }}>Подобрано для вас</h4>
            <ul className="next-tasks">
              {L.next.map((x) => (
                <li key={x.task_id}>
                  <Difficulty level={x.difficulty} /> <b>{x.title}</b> <span className="muted small">· {x.topic} — {x.reason}</span>
                </li>
              ))}
            </ul>
            {!embedded && <div className="muted small" style={{ marginTop: 6 }}>Эти задания отмечены ★ в «Практикуме».</div>}
          </>
        )}
      </div>

      <div className="panel">
        <h3 style={{ marginBottom: 8 }}>Что сделать дальше</h3>
        <ul className="recs">
          {p.recommendations.map((r, i) => <li key={i}><span aria-hidden>{REC_ICON[r.kind]}</span> {r.text}</li>)}
        </ul>
      </div>

      <div className="grid cols-2">
        <div className="panel">
          <h3>Оценки по заданиям</h3>
          <div className="muted small" style={{ marginBottom: 8 }}>Итог = последняя AI-оценка − {p.hint_penalty} за подсказку, либо оценка преподавателя</div>
          {rows.length === 0 && <div className="muted small">Пока нет начатых заданий — начните с подобранных выше.</div>}
          <table hidden={rows.length === 0}>
            <thead><tr><th>Задание</th><th>Срок</th><th className="num">Попытки</th><th className="num">Итог</th></tr></thead>
            <tbody>
              {rows.map(({ task, grade }) => (
                <tr key={task.id}>
                  <td>
                    <div>{task.title}</div>
                    <div className="muted small"><Difficulty level={task.difficulty} /> {task.topic}</div>
                    {grade.comment && <div className="small teacher-note">Преподаватель: {grade.comment}</div>}
                    {grade.submission_id && (
                      <button className="link small" onClick={() => setViewing(grade.submission_id)}>
                        Последнее решение и комментарии
                      </button>
                    )}
                  </td>
                  <td className="small">
                    {task.deadline ? fmtDate(task.deadline) : <span className="muted">—</span>}
                    {grade.late && <div><span className="chip low">после срока</span></div>}
                    {grade.missing && <div><span className="chip low">не сдано</span></div>}
                  </td>
                  <td className="num small">{grade.attempts}{task.max_attempts ? `/${task.max_attempts}` : ""}{grade.hints > 0 && <div className="muted">подсказок: {grade.hints}</div>}</td>
                  <td className="num">
                    {grade.final !== null
                      ? <b style={{ color: LEVEL_COLOR[scoreLevel(grade.final)] }}>{grade.final.toFixed(0)}{grade.override !== null && <sup title="оценка преподавателя">✎</sup>}</b>
                      : <span className="muted">—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="panel">
          <h3>Динамика баллов</h3>
          <div className="muted small">все отправленные решения по порядку; пунктир — порог сдачи 40</div>
          {timeline.length === 0 ? <div className="muted" style={{ marginTop: 12 }}>Пока нет отправленных решений.</div> : (
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={timeline} margin={{ top: 12, right: 12, left: -16, bottom: 0 }}>
                <CartesianGrid stroke="#eef0f3" vertical={false} />
                <XAxis dataKey="n" tick={AXIS} />
                <YAxis domain={[0, 100]} tick={AXIS} />
                <ReferenceLine y={40} stroke="#687385" strokeDasharray="4 4" />
                <Tooltip labelFormatter={(_, pl) => { const x = pl?.[0]?.payload; return x ? `${x.task_title} · ${x.label}` : ""; }}
                  formatter={(v, _n, item) => [`${v} (тесты ${item.payload.tests})`, "Балл"]} />
                <Line dataKey="score" stroke="#257de0" strokeWidth={2} dot={{ r: 4 }} activeDot={{ r: 6 }} />
              </LineChart>
            </ResponsiveContainer>
          )}
          <h3 style={{ margin: "16px 0 8px" }}>Типичные ошибки</h3>
          {p.errors.length === 0 ? <div className="muted small">Ревью не нашло повторяющихся ошибок.</div> : (
            <div className="bars">
              {p.errors.map((e) => (
                <div key={e.tag} className="bar wide-label">
                  <span>{e.label}</span>
                  <div className="track"><div className="fill" style={{ width: `${(100 * e.count) / p.errors[0].count}%`, background: "#f47230" }} /></div>
                  <span className="num">{e.count}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      {viewing !== null && (
        <SubmissionViewer submissionId={viewing} isTeacher={studentId !== undefined} onClose={() => setViewing(null)} />
      )}
    </div>
  );
}

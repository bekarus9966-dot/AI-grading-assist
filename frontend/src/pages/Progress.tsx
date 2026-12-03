import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmtDate, LEVEL_COLOR, scoreLevel, type Progress } from "../api";

const AXIS = { fontSize: 11, fill: "#687385" };
const REC_ICON: Record<Progress["recommendations"][number]["kind"], string> = {
  deadline: "⏰", missing: "⚠", topic: "📘", error: "🔎", ok: "✓",
};

/** Student's own progress; the teacher opens the same view for any student from the gradebook. */
export default function ProgressView({ studentId, embedded = false }: { studentId?: number; embedded?: boolean }) {
  const [p, setP] = useState<Progress | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setP(null);
    api.progress(studentId).then(setP).catch((e) => setError(e.message));
  }, [studentId]);

  if (error) return <div className="notice error">{error}</div>;
  if (!p) return <div className="panel muted">Загрузка…</div>;

  const s = p.summary;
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
          <table>
            <thead><tr><th>Задание</th><th>Срок</th><th className="num">Попытки</th><th className="num">Итог</th></tr></thead>
            <tbody>
              {p.tasks.map(({ task, grade }) => (
                <tr key={task.id}>
                  <td>
                    <div>{task.title}</div>
                    <div className="muted small">{task.topic}</div>
                    {grade.comment && <div className="small teacher-note">Преподаватель: {grade.comment}</div>}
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
    </div>
  );
}

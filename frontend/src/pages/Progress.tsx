import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, DIFFICULTY, fmtDate, LEVEL_COLOR, scoreLevel, type Progress, type StudentSkills } from "../api";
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

      {p.skills && <SkillsPanel sk={p.skills} embedded={embedded} />}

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


const fmt = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v}%`);

/** AI-GradeAnalytics for the student: criteria across tasks, trend forecast, the next step and the teacher's goals. */
function SkillsPanel({ sk, embedded }: { sk: StudentSkills; embedded: boolean }) {
  const pass = sk.thresholds?.pass ?? 50;
  const f = sk.forecast;
  const next = sk.next;
  return (
    <div className="panel sk">
      <div className="panel-head">
        <div>
          <h3>{embedded ? "Навыки по критериям" : "Мои навыки"}</h3>
          <div className="muted small">процент по каждому критерию рубрики в заданиях с ИИ-проверкой, от первого к последнему</div>
        </div>
        {f && (
          <div className={`sk-forecast ${f.level}`} title="Линейный тренд по вашим заданиям — ориентир, а не оценка">
            <span>прогноз на следующее задание</span>
            <b>{f.value}%</b>
            {f.slope !== null && <em>{f.slope > 0 ? "↗ +" : f.slope < 0 ? "↘ " : "→ "}{f.slope} п.п. за задание</em>}
          </div>
        )}
      </div>

      {sk.criteria.length > 0 && (
        <div className="sk-grid">
          {sk.criteria.map((c) => (
            <div key={c.name} className="sk-card">
              <div className="sk-name">{c.name}</div>
              <div className={`sk-value ${c.level ?? ""}`}>{fmt(c.last)}</div>
              <div className="sk-bars" aria-label={`${c.name}: ${c.values.map((v) => fmt(v)).join(", ")}`}>
                {c.values.map((v, i) => (
                  <span key={i} title={`${sk.works[i]?.name ?? ""}: ${fmt(v)}`}
                    style={{ height: `${Math.max(4, v ?? 0)}%`, background: v === null ? "#e6e3dc" : LEVEL_COLOR[v >= (sk.thresholds?.high ?? 75) ? "high" : v >= pass ? "medium" : "low"] }} />
                ))}
                <i style={{ bottom: `${pass}%` }} />
              </div>
              <div className="sk-delta muted small">
                {c.delta === null ? `${sk.works.length} задан.` : <span className={c.delta > 0 ? "pass" : c.delta < 0 ? "fail" : ""}>{c.delta > 0 ? "+" : ""}{c.delta} п.п. с первого задания</span>}
              </div>
            </div>
          ))}
        </div>
      )}

      {(sk.rules?.length ?? 0) > 0 && (
        <div className="sk-rules">
          {sk.rules!.map((r, i) => <div key={i} className="small"><span className={`ga-rule-tag ${r.rule}`}>{r.rule}</span> {r.text}</div>)}
        </div>
      )}

      {next?.indicator && (
        <div className="sk-next">
          <div>
            <div className="sk-label">Слабое место</div>
            <b>{next.indicator.criterion}</b> — {next.indicator.value_pct}%
          </div>
          {next.next_task && (
            <div>
              <div className="sk-label">Следующее задание</div>
              <b>#{next.next_task.task_id} {next.next_task.title}</b>
            </div>
          )}
          {next.check && (
            <div>
              <div className="sk-label">Цель</div>
              <b>{next.check.criterion} ≥ {next.check.target_pct}%</b>
            </div>
          )}
        </div>
      )}

      {sk.goals.length > 0 && (
        <>
          <h4 style={{ margin: "16px 0 8px" }}>{embedded ? "Цели от преподавателя" : "Цели от преподавателя"}</h4>
          <div className="sk-goals">
            {sk.goals.map((g) => (
              <div key={g.id} className={`sk-goal ${g.status}`}>
                <span className={`ga-goal-status ${g.status}`}>{g.status === "open" ? "◷" : g.status === "met" ? "✓" : "✕"} {g.status_label}</span>
                <div className="sk-goal-main">
                  <b>#{g.task_id} {g.task_title}</b>
                  <div className="small">«{g.criterion}» не ниже <b>{g.target_pct}%</b>
                    {g.baseline_pct !== null && <span className="muted"> · было {g.baseline_pct}%</span>}
                    {g.result_pct !== null && <> · стало <b className={g.status === "met" ? "pass" : "fail"}>{g.result_pct}%</b></>}
                  </div>
                  {g.note && <div className="muted small">{g.note}</div>}
                </div>
              </div>
            ))}
          </div>
          {!embedded && sk.goals.some((g) => g.status !== "met") && (
            <div className="muted small" style={{ marginTop: 6 }}>Решите задание в «Практикуме» — цель проверится автоматически после ревью.</div>
          )}
        </>
      )}
    </div>
  );
}

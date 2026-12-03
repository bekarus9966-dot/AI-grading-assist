import { Fragment, useEffect, useState } from "react";
import { api, DIFFICULTY, type TaskStatRow, type TaskStats as Stats } from "../api";
import Difficulty from "./Difficulty";

const fmt = (v: unknown) => JSON.stringify(v);
const pct = (v: number | null) => (v === null ? "—" : `${v}%`);

/** Mean score → one sequential hue (light = low, dark = high). Most means sit between 40 and 100, so that range gets the whole ramp. */
function cellStyle(mean: number | null): React.CSSProperties {
  if (mean === null) return {};
  const t = Math.max(0, Math.min(1, (mean - 40) / 60));
  return { background: `color-mix(in oklab, var(--accent) ${Math.round(8 + t * 80)}%, var(--panel))`, color: t > 0.5 ? "#fff" : undefined };
}

/** Per-task statistics: how hard the task really was, which tests fail most, and a group × topic heatmap. */
export default function TaskStats({ group }: { group: string }) {
  const [data, setData] = useState<Stats | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    setData(null);
    setError("");
    api.taskStats(group || undefined).then(setData).catch((e) => setError((e as Error).message));
  }, [group]);

  if (error) return <div className="notice error">{error}</div>;
  if (!data) return <div className="panel muted">Загрузка…</div>;
  if (!data.tasks.length) return <div className="panel muted">Нет опубликованных заданий для этой группы.</div>;

  const mismatches = data.tasks.filter((t) => t.mismatch).length;
  const { groups, topics, cells } = data.heatmap;

  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Задания</h3>
            <div className="muted small">
              «Сдали» — доля оценённых студентов с итогом не ниже {data.thresholds.pass}. Нажмите на падающий тест — подробности. «Реальная сложность» считается по результатам, если оценено не меньше {data.thresholds.min_graded} решений.
              {mismatches > 0 && <> Расхождение с заявленной сложностью: <b>{mismatches}</b>.</>}
            </div>
          </div>
        </div>
        <div className="table-scroll">
          <table className="task-stats">
            <thead>
              <tr>
                <th>Задание</th><th>Сложность: заявлено → по факту</th><th className="num">Решали</th>
                <th className="num">Средний</th><th className="num">Сдали ≥ {data.thresholds.pass}</th><th className="num">Попыток</th>
                <th className="num">Подсказок</th><th className="num">Нет / поздно</th><th>Чаще всего падают</th>
              </tr>
            </thead>
            <tbody>
              {data.tasks.map((r) => (
                <Fragment key={r.task.id}>
                  <Row r={r} open={open === r.task.id} onToggle={() => setOpen(open === r.task.id ? null : r.task.id)} />
                  {open === r.task.id && r.failing_tests.length > 0 && (
                    <tr className="detail"><td colSpan={9}><FailingTests r={r} /></td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {groups.length > 0 && topics.length > 0 && (
        <div className="panel">
          <h3>Группы × темы</h3>
          <div className="muted small" style={{ marginBottom: 8 }}>Средний итоговый балл; темнее — выше. Пусто — в группе по теме ещё нет оценок.</div>
          <div className="table-scroll">
            <table className="heatmap">
              <thead><tr><th>Группа</th>{topics.map((t) => <th key={t}>{t}</th>)}</tr></thead>
              <tbody>
                {groups.map((g) => (
                  <tr key={g}>
                    <th scope="row">{g}</th>
                    {topics.map((t) => {
                      const c = cells[g]?.[t];
                      return (
                        <td key={t} className="num hm" style={cellStyle(c?.mean ?? null)}
                          title={c && c.mean !== null ? `${g} · ${t}: средний ${c.mean.toFixed(0)}, оценок ${c.n}` : `${g} · ${t}: нет оценок`}>
                          {c && c.mean !== null ? c.mean.toFixed(0) : ""}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

function Row({ r, open, onToggle }: { r: TaskStatRow; open: boolean; onToggle: () => void }) {
  const top = r.failing_tests[0];
  return (
    <tr>
      <td>
        <b>{r.task.title}</b>
        <div className="muted small">{r.task.topic}{r.task.group_name ? ` · ${r.task.group_name}` : ""}</div>
      </td>
      <td>
        <Difficulty level={r.task.difficulty} /> {DIFFICULTY[r.task.difficulty]}
        {r.estimated_difficulty !== null && (
          <>
            {" → "}<Difficulty level={r.estimated_difficulty} /> {DIFFICULTY[r.estimated_difficulty]}
            {r.mismatch && <span className="chip medium small" style={{ marginLeft: 6 }} title="Результаты студентов не совпадают с заявленной сложностью">расходится</span>}
          </>
        )}
      </td>
      <td className="num">{r.submitted}/{r.assigned}</td>
      <td className="num">{r.mean === null ? "—" : r.mean.toFixed(0)}</td>
      <td className="num">{pct(r.pass_rate)}</td>
      <td className="num">{r.attempts === null ? "—" : r.attempts.toFixed(1)}</td>
      <td className="num">{r.hints}</td>
      <td className="num">{r.missing} / {r.late}</td>
      <td>
        {top ? (
          <button className="link small" onClick={onToggle} aria-expanded={open}>
            <span className="mono">({top.args.map(fmt).join(", ")})</span> — {top.share}%
            {r.failing_tests.length > 1 && ` и ещё ${r.failing_tests.length - 1}`} {open ? "▴" : "▾"}
          </button>
        ) : <span className="muted small">—</span>}
      </td>
    </tr>
  );
}

function FailingTests({ r }: { r: TaskStatRow }) {
  return (
    <div className="failing">
      {r.failing_tests.map((t, i) => (
        <div key={i} className="small">
          <span className="chip gray">{t.kind === "edge" ? "граничный" : "базовый"}</span>{" "}
          <span className="mono">({t.args.map(fmt).join(", ")}) → {fmt(t.expected)}</span>
          {" — "}падает у <b>{t.fails}</b> из {t.total} ({t.share}%)
          {t.error && <span className="muted"> · частая ошибка: <span className="mono">{t.error}</span></span>}
        </div>
      ))}
    </div>
  );
}

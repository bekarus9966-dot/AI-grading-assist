import { useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  api, LEVEL_COLOR, LEVEL_LABEL, SERIES, type AnalysisQuery, type Analytics, type Dataset, type Group, type Insights,
  type Level, type OuladMeta, type SourceKind, type StudentStat,
} from "../api";

const LEVELS: Level[] = ["high", "medium", "low"];
const AXIS = { fontSize: 11, fill: "#687385" };
const GRID = "#eef0f3";
const BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
const cellColor = (v: number) => BLUE_RAMP[Math.min(6, Math.floor(v / (100 / 7)))];
// Category ticks show a shortened name; the tooltip title shows the full one.
const fullLabel = (label: unknown, payload: ReadonlyArray<{ payload?: { full?: string } }>) => payload?.[0]?.payload?.full ?? String(label);
const short = (s: string, n = 16) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

/** True on phone-width screens; charts drop outside labels and shorten axis ticks there. */
function useNarrow(query = "(max-width: 720px)") {
  const [narrow, setNarrow] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setNarrow(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [query]);
  return narrow;
}

interface Props { query: AnalysisQuery; onQueryChange: (q: AnalysisQuery) => void; llmAvailable: boolean }

export default function AnalyticsPage({ query, onQueryChange, llmAvailable }: Props) {
  const [data, setData] = useState<Analytics | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [thresholds, setThresholds] = useState({ pass: 40, high: 70 });
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [oulad, setOulad] = useState<OuladMeta | null>(null);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [insLoading, setInsLoading] = useState(false);
  const [useLlm, setUseLlm] = useState(true);
  // Color follows the entity: each picked student keeps its series slot while selected.
  const [picked, setPicked] = useState<Record<string, number>>({});

  useEffect(() => {
    api.datasets().then(setDatasets).catch(() => {});
    api.groups().then(setGroups).catch(() => {});
    api.ouladMeta().then(setOulad).catch(() => {});
  }, []);

  const fullQuery = useMemo(() => ({ ...query, thresholds }), [query, thresholds]);

  useEffect(() => {
    if (query.source === "upload" && !query.dataset_id) { setData(null); return; }
    setLoading(true);
    setError("");
    setInsights(null);
    api.analytics(fullQuery)
      .then((d) => {
        setData(d);
        if (!d.empty) {
          const s = d.students;
          const init = [s[0], s[1], s[Math.floor(s.length / 2)], s[s.length - 1]].filter(Boolean);
          setPicked(Object.fromEntries([...new Set(init.map((x) => x.key))].map((k, i) => [k, i])));
        }
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [fullQuery, query.source]);

  const setSource = (source: SourceKind) => {
    if (source === "upload") onQueryChange({ source, dataset_id: datasets[0]?.id ?? null });
    else if (source === "oulad") {
      const m = oulad?.module_presentations[0];
      onQueryChange({ source, oulad: { code_module: m?.code_module, code_presentation: m?.code_presentation } });
    } else onQueryChange({ source });
  };

  const generateInsights = async () => {
    setInsLoading(true);
    try {
      setInsights(await api.insights({ ...fullQuery, use_llm: useLlm }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setInsLoading(false);
    }
  };

  const togglePick = (key: string) => {
    setPicked((prev) => {
      if (key in prev) {
        const { [key]: _, ...rest } = prev;
        return rest;
      }
      const used = new Set(Object.values(prev));
      const slot = [0, 1, 2, 3, 4, 5, 6, 7].find((i) => !used.has(i));
      return slot === undefined ? prev : { ...prev, [key]: slot };
    });
  };

  const mp = query.oulad?.code_module ? `${query.oulad.code_module}|${query.oulad.code_presentation}` : "";

  return (
    <>
      <div className="panel" style={{ marginBottom: 16 }}>
        <div className="row" style={{ gap: 16, alignItems: "flex-end" }}>
          <label className="field">Источник данных
            <div className="source-tabs">
              <button className={query.source === "platform" ? "active" : ""} onClick={() => setSource("platform")}>Платформа</button>
              <button className={query.source === "oulad" ? "active" : ""} onClick={() => setSource("oulad")}>OULAD</button>
              <button className={query.source === "upload" ? "active" : ""} onClick={() => setSource("upload")}>Файлы</button>
            </div>
          </label>
          {query.source === "oulad" && oulad && (
            <label className="field">Модуль · презентация
              <select value={mp} onChange={(e) => {
                const [m, p] = e.target.value ? e.target.value.split("|") : [null, null];
                onQueryChange({ ...query, oulad: { ...query.oulad, code_module: m, code_presentation: p } });
              }}>
                <option value="">Все</option>
                {oulad.module_presentations.map((x) => (
                  <option key={x.code_module + x.code_presentation} value={`${x.code_module}|${x.code_presentation}`}>{x.code_module} · {x.code_presentation}</option>
                ))}
              </select>
            </label>
          )}
          {query.source === "platform" && (
            <label className="field">Группа
              <select value={query.platform?.group_name ?? ""}
                onChange={(e) => onQueryChange({ source: "platform", platform: { group_name: e.target.value || null } })}>
                <option value="">Все группы</option>
                {groups.map((g) => <option key={g.group_name} value={g.group_name}>{g.group_name} ({g.students})</option>)}
              </select>
            </label>
          )}
          {query.source === "upload" && (
            <label className="field">Датасет
              <select value={query.dataset_id ?? ""} onChange={(e) => onQueryChange({ source: "upload", dataset_id: Number(e.target.value) })}>
                {datasets.length === 0 && <option value="">— загрузите файл в разделе «Результаты и датасеты» —</option>}
                {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
          )}
          <label className="field">Порог сдачи
            <input type="number" min={0} max={100} value={thresholds.pass} style={{ width: 80 }}
              onChange={(e) => setThresholds({ ...thresholds, pass: Number(e.target.value) })} />
          </label>
          <label className="field">Высокий уровень от
            <input type="number" min={0} max={100} value={thresholds.high} style={{ width: 80 }}
              onChange={(e) => setThresholds({ ...thresholds, high: Number(e.target.value) })} />
          </label>
          <span className="spacer" />
          {data?.source_description && <span className="muted small">{data.source_description}</span>}
        </div>
      </div>

      {error && <div className="notice error" style={{ marginBottom: 16 }}>{error}</div>}
      {loading && <div className="muted">Расчёт метрик…</div>}
      {!loading && data?.empty && <div className="panel muted">Нет данных для выбранного источника и фильтров.</div>}
      {!loading && data && !data.empty && (
        <Dashboard data={data} picked={picked} togglePick={togglePick}
          insightsBlock={
            <InsightsPanel insights={insights} loading={insLoading} onGenerate={generateInsights}
              useLlm={useLlm} setUseLlm={setUseLlm} llmAvailable={llmAvailable} />
          } />
      )}
    </>
  );
}

function Dashboard({ data, picked, togglePick, insightsBlock }: {
  data: Analytics; picked: Record<string, number>; togglePick: (k: string) => void; insightsBlock: React.ReactNode;
}) {
  const narrow = useNarrow();
  // Rotated category labels hang to the left of their tick: give them room and shorten them on phones.
  const catAxis = narrow
    ? { tick: AXIS, interval: 0 as const, angle: -35, textAnchor: "end" as const, height: 64, tickFormatter: (v: string) => short(v, 11) }
    : { tick: AXIS, interval: 0 as const, angle: -25, textAnchor: "end" as const, height: 60 };
  const catMargin = { top: 10, right: narrow ? 12 : 8, left: narrow ? 12 : -16, bottom: 0 };
  const s = data.summary;
  const levelData = LEVELS.map((l) => ({ level: l, name: LEVEL_LABEL[l], value: data.levels[l] }));
  const assessData = data.assessments.map((a) => ({ name: short(a.name), full: a.name, mean: a.mean, pass_rate: a.pass_rate, ...a.levels }));
  const pickedStudents = data.students.filter((x) => x.key in picked);
  const compareData = data.assessments.map((a) => {
    const row: Record<string, string | number | null> = { name: short(a.name), full: a.name, "Среднее по группе": a.mean };
    pickedStudents.forEach((st) => { row[st.name] = st.scores[a.key] ?? null; });
    return row;
  });
  const color = (st: StudentStat) => SERIES[picked[st.key]];

  return (
    <div className="grid" style={{ gap: 16 }}>
      <div className="kpis">
        <Kpi v={s.students} l="Обучающихся" />
        <Kpi v={s.assessments} l={`Оценочных работ · ${s.records} оценок`} />
        <Kpi v={s.mean} l={`Средний балл (медиана ${s.median}, σ ${s.std})`} />
        <Kpi v={`${s.pass_rate}%`} l={`Успеваемость (≥ ${data.thresholds.pass})`} />
        <Kpi v={`${s.improving} / ${s.declining}`} l="Растут / снижаются" />
        <Kpi v={data.at_risk_total} l="В группе риска" />
      </div>

      {insightsBlock}

      <div className="grid cols-3">
        <div className="panel">
          <h3>Уровни результатов</h3>
          <div className="muted small">по среднему баллу студента</div>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie data={levelData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={90} paddingAngle={2} stroke="#fff" strokeWidth={2}
                label={narrow ? false : ({ name, value, percent }) => `${name}: ${value} (${Math.round(percent * 100)}%)`} labelLine={false} fontSize={11}>
                {levelData.map((d) => <Cell key={d.level} fill={LEVEL_COLOR[d.level]} />)}
              </Pie>
              <Tooltip />
            </PieChart>
          </ResponsiveContainer>
          <LevelLegend th={data.thresholds} />
        </div>

        <div className="panel">
          <h3>Распределение баллов</h3>
          <div className="muted small">все оценки, интервалы по 10 баллов</div>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={data.histogram} margin={{ top: 10, right: 8, left: -16, bottom: 0 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="bin" tick={AXIS} interval={0} angle={-30} textAnchor="end" height={40} />
              <YAxis tick={AXIS} allowDecimals={false} />
              <Tooltip formatter={(v) => [v, "Оценок"]} />
              <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                {data.histogram.map((h) => (
                  <Cell key={h.bin} fill={h.from >= data.thresholds.high ? LEVEL_COLOR.high : h.from + 10 > data.thresholds.pass ? LEVEL_COLOR.medium : LEVEL_COLOR.low} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        {data.segments ? (
          <div className="panel">
            <h3>Итоги курса OULAD (final_result)</h3>
            <div className="muted small">средний балл по группам{data.clicks_correlation !== null ? ` · корреляция кликов VLE с баллом r = ${data.clicks_correlation}` : ""}</div>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={data.segments} layout="vertical" margin={{ top: 10, right: 30, left: 10, bottom: 0 }}>
                <CartesianGrid stroke={GRID} horizontal={false} />
                <XAxis type="number" domain={[0, 100]} tick={AXIS} />
                <YAxis type="category" dataKey="final_result" tick={AXIS} width={80} />
                <Tooltip content={({ payload }) => {
                  const p = payload?.[0]?.payload;
                  return p ? <div className="panel small"><b>{p.final_result}</b><br />Студентов: {p.students}<br />Средний балл: {p.mean}{p.clicks != null && <><br />Кликов VLE в среднем: {p.clicks}</>}</div> : null;
                }} />
                <Bar dataKey="mean" fill={SERIES[0]} radius={[0, 4, 4, 0]} label={{ position: "right", fontSize: 11, fill: "#1b2330" }} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : data.error_tags && data.error_tags.length > 0 ? (
          <div className="panel">
            <h3>Типичные ошибки в Python-коде</h3>
            <div className="muted small">по последним AI-ревью</div>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={data.error_tags.slice(0, 8).map((t) => ({ ...t, short: short(t.label, 26) }))} layout="vertical" margin={{ top: 10, right: 24, left: 10, bottom: 0 }}>
                <CartesianGrid stroke={GRID} horizontal={false} />
                <XAxis type="number" tick={AXIS} allowDecimals={false} />
                <YAxis type="category" dataKey="short" tick={AXIS} width={narrow ? 110 : 160} tickFormatter={(v: string) => (narrow ? short(v, 17) : v)} />
                <Tooltip content={({ payload }) => {
                  const p = payload?.[0]?.payload;
                  return p ? <div className="panel small"><b>{p.label}</b><br />Случаев: {p.count}<br />Темы: {p.topics.join(", ")}</div> : null;
                }} />
                <Bar dataKey="count" fill={SERIES[1]} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="panel"><h3>Медиана и разброс</h3><p className="muted">Медиана {s.median}, стандартное отклонение {s.std}.</p></div>
        )}
      </div>

      <div className="grid cols-2">
        <div className="panel">
          <h3>Средний балл и успеваемость по работам</h3>
          <div className="muted small">средний балл по каждой оценочной работе; пунктир — порог сдачи</div>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={assessData} margin={catMargin}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="name" {...catAxis} />
              <YAxis tick={AXIS} domain={[0, 100]} />
              <Tooltip labelFormatter={fullLabel}
                formatter={(v, n): [string, string] => [n === "mean" ? String(v) : `${v}%`, n === "mean" ? "Средний балл" : "Сдали"]} />
              <ReferenceLine y={data.thresholds.pass} stroke="#687385" strokeDasharray="4 4" />
              <Bar dataKey="mean" fill={SERIES[0]} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="panel">
          <h3>Уровни по каждой работе</h3>
          <div className="muted small">число оценок высокого, среднего и низкого уровня</div>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={assessData} margin={catMargin}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="name" {...catAxis} />
              <YAxis tick={AXIS} allowDecimals={false} />
              <Tooltip labelFormatter={fullLabel} formatter={(v, n): [string, string] => [String(v), LEVEL_LABEL[n as Level]]} />
              <Legend formatter={(v) => LEVEL_LABEL[v as Level]} wrapperStyle={{ fontSize: 12 }} />
              {LEVELS.slice().reverse().map((l) => (
                <Bar key={l} dataKey={l} stackId="lv" fill={LEVEL_COLOR[l]} stroke="#fff" strokeWidth={1} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Сравнение обучающихся по работам и динамика</h3>
            <div className="muted small">выберите до 8 студентов в таблице ниже (клик по строке)</div>
          </div>
          <div className="row small">
            {pickedStudents.map((st) => (
              <span key={st.key} className="chip gray" style={{ cursor: "pointer" }} onClick={() => togglePick(st.key)}>
                <i style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: color(st), marginRight: 5 }} />
                {short(st.name, 22)} ✕
              </span>
            ))}
          </div>
        </div>
        <div className="grid cols-2">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={compareData} margin={catMargin} barGap={2}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="name" {...catAxis} />
              <YAxis tick={AXIS} domain={[0, 100]} />
              <Tooltip labelFormatter={fullLabel} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {pickedStudents.map((st) => <Bar key={st.key} dataKey={st.name} fill={color(st)} radius={[4, 4, 0, 0]} />)}
            </BarChart>
          </ResponsiveContainer>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={compareData} margin={{ ...catMargin, right: 16 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="name" {...catAxis} />
              <YAxis tick={AXIS} domain={[0, 100]} />
              <Tooltip labelFormatter={fullLabel} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <ReferenceLine y={data.thresholds.pass} stroke="#687385" strokeDasharray="4 4" />
              <Line dataKey="Среднее по группе" stroke="#8a93a3" strokeDasharray="5 4" strokeWidth={2} dot={false} />
              {pickedStudents.map((st) => (
                <Line key={st.key} dataKey={st.name} stroke={color(st)} strokeWidth={2} dot={{ r: 4 }} connectNulls />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="grid cols-2">
        <StudentMatrix data={data} picked={picked} togglePick={togglePick} />
        <div className="panel">
          <h3 style={{ marginBottom: 8 }}>Группа риска <span className="muted small">({data.at_risk_total})</span></h3>
          <div className="table-scroll">
            <table>
              <thead><tr><th>Студент</th><th className="num">Средний</th><th className="num">Тренд</th><th>Причины</th></tr></thead>
              <tbody>
                {data.at_risk.map((r) => (
                  <tr key={r.key}>
                    <td>{r.name}</td>
                    <td className="num">{r.mean}</td>
                    <td className="num" style={{ color: r.trend < 0 ? "var(--low)" : undefined }}>{r.trend > 0 ? "+" : ""}{r.trend}</td>
                    <td className="small">{r.reasons.join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

function Kpi({ v, l }: { v: string | number; l: string }) {
  return <div className="kpi"><div className="v">{v}</div><div className="l">{l}</div></div>;
}

function LevelLegend({ th }: { th: { pass: number; high: number } }) {
  return (
    <div className="legend-inline">
      <span><i style={{ background: LEVEL_COLOR.high }} />Высокий ≥ {th.high}</span>
      <span><i style={{ background: LEVEL_COLOR.medium }} />Средний {th.pass}–{th.high - 1}</span>
      <span><i style={{ background: LEVEL_COLOR.low }} />Низкий &lt; {th.pass}</span>
    </div>
  );
}

function StudentMatrix({ data, picked, togglePick }: { data: Analytics; picked: Record<string, number>; togglePick: (k: string) => void }) {
  const [q, setQ] = useState("");
  const rows = data.students.filter((s) => s.name.toLowerCase().includes(q.toLowerCase()));
  const showCells = data.assessments.length <= 12;
  return (
    <div className="panel">
      <div className="panel-head">
        <h3>Обучающиеся × работы</h3>
        <input type="text" placeholder="Поиск" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {data.students_truncated && <div className="muted small" style={{ marginBottom: 6 }}>Показана репрезентативная выборка {data.students.length} из {data.summary.students} студентов (метрики посчитаны по всем).</div>}
      <div className="table-scroll">
        <table className="heat">
          <thead>
            <tr>
              <th>Студент</th>
              {showCells && data.assessments.map((a) => <th key={a.key} className="num" title={a.name}>{short(a.name, 8)}</th>)}
              <th className="num">Средний</th><th>Уровень</th><th className="num">Δ</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.key} onClick={() => togglePick(s.key)} style={{ cursor: "pointer", background: s.key in picked ? "var(--accent-soft)" : undefined }}>
                <td className="small">
                  {s.key in picked && <i style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: SERIES[picked[s.key]], marginRight: 5 }} />}
                  {s.name}
                  {s.meta.final_result && <span className="muted"> · {s.meta.final_result}</span>}
                </td>
                {showCells && data.assessments.map((a) => {
                  const v = s.scores[a.key];
                  return (
                    <td key={a.key} className="cell" title={`${a.name}: ${v ?? "нет"}`}
                      style={v === undefined ? { color: "#b0b7c3" } : { background: cellColor(v), color: v >= 57 ? "#fff" : "#1b2330" }}>
                      {v === undefined ? "—" : Math.round(v)}
                    </td>
                  );
                })}
                <td className="num"><b>{s.mean}</b></td>
                <td><span className={`chip ${s.level}`}>{LEVEL_LABEL[s.level]}</span></td>
                <td className="num small" style={{ color: s.delta < 0 ? "var(--low)" : undefined }}>{s.count > 1 ? (s.delta > 0 ? "+" : "") + s.delta : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function InsightsPanel({ insights, loading, onGenerate, useLlm, setUseLlm, llmAvailable }: {
  insights: Insights | null; loading: boolean; onGenerate: () => void; useLlm: boolean; setUseLlm: (v: boolean) => void; llmAvailable: boolean;
}) {
  const PR: Record<string, string> = { high: "low", medium: "medium", low: "high" };
  const PR_LABEL: Record<string, string> = { high: "Высокий", medium: "Средний", low: "Низкий" };
  return (
    <div className="panel insight">
      <div className="panel-head">
        <div>
          <h3>AI-заключение и рекомендации преподавателю</h3>
          <div className="muted small">на основе метрик, динамики, группы риска{insights?.mode === "llm" ? "" : " и типичных ошибок"}</div>
        </div>
        <div className="row">
          <label className="row small muted">
            <input type="checkbox" checked={useLlm && llmAvailable} disabled={!llmAvailable} onChange={(e) => setUseLlm(e.target.checked)} />
            LLM {llmAvailable ? "" : "(нет ключа — режим правил)"}
          </label>
          <button className="btn primary" disabled={loading} onClick={onGenerate}>{loading ? "Формирование…" : insights ? "Обновить" : "Сформировать заключение"}</button>
        </div>
      </div>
      {!insights && !loading && <div className="muted small">Нажмите «Сформировать заключение», чтобы получить аналитический вывод по текущему срезу.</div>}
      {insights && (
        <div className="grid cols-2">
          <div>
            <span className="chip gray" title={insights.fallback_reason}>{insights.mode === "llm" ? `LLM · ${insights.model}` : "аналитические правила"}</span>
            <p style={{ marginTop: 8 }}>{insights.conclusion}</p>
            {insights.focus_topics.length > 0 && (
              <p><b>Сделать упор на:</b> {insights.focus_topics.map((t) => <span key={t} className="chip" style={{ margin: 2 }}>{t}</span>)}</p>
            )}
            {insights.students_to_help.length > 0 && (
              <>
                <h4 style={{ margin: "12px 0 6px" }}>Адресная помощь</h4>
                <table>
                  <tbody>
                    {insights.students_to_help.map((s, i) => (
                      <tr key={i}><td><b>{s.name}</b><div className="small muted">{s.reason}</div></td><td className="small">{s.action}</td></tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>
          <div>
            {insights.recommendations.map((r, i) => (
              <div className="rec" key={i}>
                <span className={`chip ${PR[r.priority]}`}>{PR_LABEL[r.priority]}</span>
                <div><b>{r.title}</b><div className="small">{r.details}</div></div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

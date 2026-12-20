import { useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  api, LEVEL_COLOR, LEVEL_LABEL, SERIES, type GaAdvice, type GaAnalysis, type GaDataset, type GaPreview, type GaQuery,
  type GaResult, type GaThresholds, type Group, type Level,
} from "../api";

const LEVELS: Level[] = ["high", "medium", "low"];
const AXIS = { fontSize: 11, fill: "#687385" };
const GRID = "#eef0f3";
// Category ticks show a shortened name; the tooltip title shows the full one.
const fullLabel = (label: unknown, payload: ReadonlyArray<{ payload?: { full?: string } }>) => payload?.[0]?.payload?.full ?? String(label);
const short = (s: string, n = 18) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
const pp = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : ""}${v} п.п.`);
const deltaClass = (v: number | null) => (v === null ? "muted" : v > 0 ? "up" : v < 0 ? "down" : "muted");

interface Props { llmAvailable: boolean }

export default function GradeAnalyticsPage({ llmAvailable }: Props) {
  const [source, setSource] = useState<GaQuery["source"]>("upload");
  const [datasets, setDatasets] = useState<GaDataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [group, setGroup] = useState("");
  const [th, setTh] = useState<GaThresholds>({ pass: 50, high: 75, drop: 10 });
  const [works, setWorks] = useState<string[]>([]);       // [] = all works
  const [student, setStudent] = useState("");             // "" = whole group
  const [data, setData] = useState<GaAnalysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const [advice, setAdvice] = useState<GaAdvice | null>(null);
  const [adviceLoading, setAdviceLoading] = useState(false);
  const [useLlm, setUseLlm] = useState(true);

  const loadDatasets = (select?: number) =>
    api.gaDatasets().then((ds) => {
      setDatasets(ds);
      setDatasetId((cur) => select ?? (ds.some((d) => d.id === cur) ? cur : ds[0]?.id ?? null));
    }).catch((e) => setError(e.message));

  useEffect(() => {
    loadDatasets();
    api.groups().then(setGroups).catch(() => {});
  }, []);

  const query: GaQuery = useMemo(() => ({
    source, dataset_id: datasetId, group: group || null, works: works.length ? works : null,
    students: student ? [student] : null, thresholds: th,
  }), [source, datasetId, group, works, student, th]);

  useEffect(() => {
    setAdvice(null);
    if (source === "upload" && !datasetId) { setData(null); return; }
    setLoading(true);
    setError("");
    const t = window.setTimeout(() => {
      api.gaAnalyse(query).then(setData).catch((e) => setError(e.message)).finally(() => setLoading(false));
    }, 250);
    return () => window.clearTimeout(t);
  }, [query]);

  // A new data source has other works and students: clear the filters.
  useEffect(() => { setWorks([]); setStudent(""); }, [source, datasetId, group]);

  const loadSample = async () => {
    try {
      const r = await api.gaSample();
      setSource("upload");
      await loadDatasets(r.dataset_id);
    } catch (e) { setError((e as Error).message); }
  };
  const removeDataset = async () => {
    const ds = datasets.find((d) => d.id === datasetId);
    if (!ds || !window.confirm(`Удалить набор «${ds.name}»? Это действие нельзя отменить.`)) return;
    await api.gaDelete(ds.id).catch((e) => setError(e.message));
    loadDatasets();
  };
  const askAdvice = async () => {
    setAdviceLoading(true);
    try {
      setAdvice(await api.gaAdvice({ ...query, students: null, student_keys: student ? [student] : undefined, use_llm: useLlm }));
    } catch (e) { setError((e as Error).message); } finally { setAdviceLoading(false); }
  };

  const toggleWork = (k: string) => setWorks((w) => (w.includes(k) ? w.filter((x) => x !== k) : [...w, k]));

  return (
    <>
      <div className="panel" style={{ marginBottom: 16 }}>
        <div className="row" style={{ gap: 16, alignItems: "flex-end", flexWrap: "wrap" }}>
          <label className="field">Источник
            <div className="source-tabs">
              <button className={source === "upload" ? "active" : ""} onClick={() => setSource("upload")}>Файл Excel/CSV</button>
              <button className={source === "platform" ? "active" : ""} onClick={() => setSource("platform")}>Из системы</button>
            </div>
          </label>
          {source === "upload" ? (
            <label className="field">Набор данных
              <select value={datasetId ?? ""} onChange={(e) => setDatasetId(Number(e.target.value) || null)}>
                {datasets.length === 0 && <option value="">— загрузите файл или демо-набор —</option>}
                {datasets.map((d) => <option key={d.id} value={d.id}>{d.name} · {d.students} студ. · {d.works} раб.</option>)}
              </select>
            </label>
          ) : (
            <label className="field">Группа
              <select value={group} onChange={(e) => setGroup(e.target.value)}>
                <option value="">Все группы</option>
                {groups.map((g) => <option key={g.group_name} value={g.group_name}>{g.group_name} ({g.students})</option>)}
              </select>
            </label>
          )}
          {source === "upload" && (
            <div className="row" style={{ gap: 6 }}>
              <button className="btn primary" onClick={() => setImporting((v) => !v)}>Загрузить файл</button>
              <button className="btn" onClick={loadSample}>Демо-набор</button>
              <button className="btn ghost" onClick={() => api.gaTemplate().catch((e) => setError(e.message))}>Шаблон CSV</button>
              {datasetId && <button className="btn ghost danger" onClick={removeDataset}>Удалить</button>}
            </div>
          )}
          <span className="spacer" />
          <ThresholdInput label="Порог сдачи, %" value={th.pass} onChange={(v) => setTh({ ...th, pass: v })} />
          <ThresholdInput label="Высокий от, %" value={th.high} onChange={(v) => setTh({ ...th, high: v })} />
          <ThresholdInput label="Падение, п.п." value={th.drop} onChange={(v) => setTh({ ...th, drop: v })} />
        </div>
        {source === "platform" && (
          <div className="muted small" style={{ marginTop: 10 }}>
            Работы — задания с AI-проверкой; критерии — четыре критерия рубрики, балл = оценка критерия × его вес. Нет попытки — пустая ячейка, не ноль.
          </div>
        )}
      </div>

      {importing && <ImportPanel onDone={(id) => { setImporting(false); setSource("upload"); loadDatasets(id); }} />}
      {error && <div className="notice error" style={{ marginBottom: 16 }}>{error}</div>}
      {loading && !data && <div className="muted">Расчёт…</div>}
      {data?.empty && <div className="panel muted">Нет оценок для выбранного источника.</div>}

      {data && !data.empty && (
        <div className="grid" style={{ gap: 16, opacity: loading ? 0.6 : 1 }}>
          <div className="panel">
            <div className="row" style={{ gap: 18, flexWrap: "wrap", alignItems: "flex-start" }}>
              <div className="field" style={{ minWidth: 240 }}>Работы
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {data.all_works.map((w) => (
                    <button key={w.key} className={`chip ${works.length === 0 || works.includes(w.key) ? "" : "gray"}`}
                      style={{ border: 0, cursor: "pointer" }} onClick={() => toggleWork(w.key)} title={w.name}>
                      {short(w.name, 28)}
                    </button>
                  ))}
                  {works.length > 0 && <button className="btn ghost small" onClick={() => setWorks([])}>все</button>}
                </div>
              </div>
              <label className="field">Обучающийся
                <select value={student} onChange={(e) => setStudent(e.target.value)}>
                  <option value="">Вся группа ({data.all_students.length})</option>
                  {data.all_students.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
                </select>
              </label>
              <span className="spacer" />
              <div className="small">
                {data.requirements.map((r) => (
                  <div key={r.name} className={r.ok ? "" : "down"}>{r.ok ? "✓" : "✗"} {r.name}: <b>{r.value}</b></div>
                ))}
              </div>
            </div>
            <details style={{ marginTop: 10 }}>
              <summary className="small muted" style={{ cursor: "pointer" }}>Как считается и почему такие пороги</summary>
              <p className="small" style={{ margin: "8px 0 4px" }}>
                Результат за работу = 100 × Σ полученных баллов / Σ максимальных баллов по критериям, у которых есть оценка.
                Пустая ячейка — не ноль: она не входит ни в числитель, ни в знаменатель, а в таблицах показано, сколько
                критериев и студентов вошло в расчёт. Работа без единой оценки не учитывается в средних.
              </p>
              <p className="small" style={{ margin: 0 }}>{data.thresholds_note}</p>
            </details>
          </div>

          <GroupPanel data={data} />
          <IndividualPanel data={data} />
          <RawPanel data={data} />
          <SupportPanel data={data} advice={advice} loading={adviceLoading} onAsk={askAdvice}
            useLlm={useLlm} setUseLlm={setUseLlm} llmAvailable={llmAvailable} studentChosen={!!student} />
        </div>
      )}
    </>
  );
}

function ThresholdInput({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  return (
    <label className="field">{label}
      <input type="number" min={1} max={100} value={value} style={{ width: 76 }} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

function ImportPanel({ onDone }: { onDone: (id: number) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [pv, setPv] = useState<GaPreview | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const pick = async (f: File | null) => {
    setFile(f); setPv(null); setErr("");
    if (!f) return;
    setName(f.name.replace(/\.(csv|xlsx)$/i, ""));
    try { setPv(await api.gaPreview(f)); } catch (e) { setErr((e as Error).message); }
  };
  const save = async () => {
    if (!file) return;
    setBusy(true);
    try { onDone((await api.gaCommit(file, name)).dataset_id); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="panel" style={{ marginBottom: 16 }}>
      <h3>Загрузка результатов</h3>
      <p className="muted small" style={{ marginTop: 0 }}>
        Колонки: <b>Студент; Работа; Критерий; Балл; Макс</b> — одна строка на критерий. Или по строке на студента с
        заголовками вида «Работа 1 | Корректность | 10». Пустой «Балл» — нет оценки, 0 — ноль баллов.
      </p>
      <div className="row" style={{ gap: 10, alignItems: "flex-end", flexWrap: "wrap" }}>
        <input type="file" accept=".csv,.xlsx" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        {pv && <label className="field">Название<input value={name} onChange={(e) => setName(e.target.value)} /></label>}
        {pv && <button className="btn primary" disabled={busy || pv.error_count > 0 || pv.stats.records === 0} onClick={save}>Сохранить</button>}
      </div>
      {err && <div className="notice error" style={{ marginTop: 10 }}>{err}</div>}
      {pv && (
        <div style={{ marginTop: 12 }}>
          <div className="small">
            Принято оценок: <b>{pv.stats.records}</b> (пустых {pv.stats.empty}, нулей {pv.stats.zero}) · студентов {pv.stats.students} ·
            работ {pv.stats.works} · критериев {pv.stats.criteria}
          </div>
          <div className="small" style={{ marginTop: 4 }}>
            {pv.requirements.map((r) => <span key={r.name} className={`chip ${r.ok ? "high" : "low"}`} style={{ marginRight: 6 }}>{r.ok ? "✓" : "✗"} {r.name}: {r.value}</span>)}
          </div>
          {pv.error_count > 0 && (
            <div className="notice error" style={{ marginTop: 10 }}>
              <b>Недопустимые значения — {pv.error_count}. Файл не будет сохранён, пока они не исправлены:</b>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{pv.errors.map((e) => <li key={e}>{e}</li>)}</ul>
            </div>
          )}
          {pv.warnings.length > 0 && <div className="notice" style={{ marginTop: 10 }}>{pv.warnings.map((w) => <div key={w}>{w}</div>)}</div>}
        </div>
      )}
    </div>
  );
}

function GroupPanel({ data }: { data: GaAnalysis }) {
  const th = data.thresholds;
  const chart = data.works.map((w) => ({ name: short(w.name), full: w.name, ...w.levels }));
  const gc = data.group_change;
  const names = Object.fromEntries(data.works.map((w) => [w.key, w.name]));
  return (
    <div className="grid cols-2">
      <div className="panel">
        <h3>Группа по работам</h3>
        <div className="muted small">средний результат, доля сдавших (≥ {th.pass}%) и уровни; «учтено» — у кого есть результат</div>
        <div className="table-scroll">
          <table>
            <thead><tr><th>Работа</th><th>Учтено</th><th>Средний</th><th>Сдали</th><th>Выс.</th><th>Сред.</th><th>Низ.</th></tr></thead>
            <tbody>
              {data.works.map((w) => (
                <tr key={w.key}>
                  <td>{w.name}</td>
                  <td title={`пустых работ: ${w.empty}, с пропущенными критериями: ${w.partial}`}>
                    {w.counted} / {w.students}{w.empty > 0 && <span className="muted small"> · {w.empty} без оценки</span>}
                    {w.partial > 0 && <span className="muted small"> · {w.partial} неполн.</span>}
                  </td>
                  <td><b>{w.mean ?? "—"}</b>%</td>
                  <td>{w.pass_rate ?? "—"}% <span className="muted small">({w.passed})</span></td>
                  {LEVELS.map((l) => <td key={l}>{w.levels[l]}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {gc && (
          <>
            <h3 style={{ marginTop: 16 }}>Изменение: «{short(names[gc.first], 24)}» → «{short(names[gc.last], 24)}»</h3>
            <table>
              <thead><tr><th>Показатель</th><th>Первая</th><th>Последняя</th><th>Разница</th></tr></thead>
              <tbody>
                <tr><td><b>Средний результат</b></td><td>{gc.mean.first}%</td><td>{gc.mean.last}%</td><td className={deltaClass(gc.mean.delta)}>{pp(gc.mean.delta)}</td></tr>
                {gc.criteria.map((c) => (
                  <tr key={c.criterion}><td>{c.criterion}</td><td>{c.first ?? "—"}%</td><td>{c.last ?? "—"}%</td>
                    <td className={deltaClass(c.delta)}>{pp(c.delta)}</td></tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
      <div className="panel">
        <h3>Распределение по уровням</h3>
        <div className="muted small">число обучающихся с результатом высокого, среднего и низкого уровня в каждой работе</div>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={chart} margin={{ top: 10, right: 8, left: -16, bottom: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="name" tick={AXIS} interval={0} />
            <YAxis tick={AXIS} allowDecimals={false} />
            <Tooltip labelFormatter={fullLabel} formatter={(v, n): [string, string] => [String(v), LEVEL_LABEL[n as Level]]} />
            <Legend formatter={(v) => LEVEL_LABEL[v as Level]} wrapperStyle={{ fontSize: 12 }} />
            {LEVELS.slice().reverse().map((l) => <Bar key={l} dataKey={l} stackId="lv" fill={LEVEL_COLOR[l]} stroke="#fff" strokeWidth={2} />)}
          </BarChart>
        </ResponsiveContainer>
        <div className="legend-inline small">
          <span><i style={{ background: LEVEL_COLOR.high }} />Высокий ≥ {th.high}%</span>
          <span><i style={{ background: LEVEL_COLOR.medium }} />Средний {th.pass}–{th.high}%</span>
          <span><i style={{ background: LEVEL_COLOR.low }} />Низкий &lt; {th.pass}%</span>
        </div>
      </div>
    </div>
  );
}

function ResultCell({ r }: { r: GaResult | undefined }) {
  if (!r || r.pct === null) return <td className="muted" title="нет ни одной оценки — не учитывается">нет оценки</td>;
  return (
    <td title={`${r.obtained} из ${r.max} баллов; учтено критериев ${r.counted} из ${r.total}${r.empty.length ? `, пусто: ${r.empty.join(", ")}` : ""}`}>
      <span className={`chip ${r.level}`}>{r.pct}%</span>
      <span className="muted small"> {r.obtained}/{r.max}</span>
      {r.counted < r.total && <span className="muted small"> · {r.counted}/{r.total} крит.</span>}
    </td>
  );
}

function IndividualPanel({ data }: { data: GaAnalysis }) {
  const shown = data.students.length <= 8 ? data.students : data.students.filter((s) => s.support.length).slice(0, 6);
  const line = data.works.map((w) => {
    const row: Record<string, string | number | null> = { name: short(w.name), full: w.name, "Среднее по группе": w.mean };
    shown.forEach((s) => { row[s.name] = s.results[w.key]?.pct ?? null; });
    return row;
  });
  return (
    <div className="panel">
      <h3>Индивидуальные результаты</h3>
      <div className="muted small">
        результат = 100 × полученные / максимальные баллы; разница — между первой и последней работой в процентных пунктах
      </div>
      <div className="grid cols-2" style={{ marginTop: 8 }}>
        <div className="table-scroll" style={{ maxHeight: 420 }}>
          <table>
            <thead><tr><th>Обучающийся</th>{data.works.map((w) => <th key={w.key} title={w.name}>{short(w.name, 14)}</th>)}<th>Разница</th></tr></thead>
            <tbody>
              {data.students.map((s) => (
                <tr key={s.key}>
                  <td>{s.name}{s.support.length > 0 && <span className="chip low" style={{ marginLeft: 6 }} title={s.support.map((h) => h.text).join("\n")}>поддержка</span>}</td>
                  {data.works.map((w) => <ResultCell key={w.key} r={s.results[w.key]} />)}
                  <td className={deltaClass(s.delta)}>{pp(s.delta)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div>
          <div className="small muted" style={{ marginBottom: 4 }}>
            {data.students.length <= 8 ? "Изменение результата выбранных обучающихся" : "Изменение результата у тех, кому нужна поддержка"} — и среднее по группе
          </div>
          <ResponsiveContainer width="100%" height={340}>
            <LineChart data={line} margin={{ top: 10, right: 16, left: -16, bottom: 0 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="name" tick={AXIS} interval={0} />
              <YAxis tick={AXIS} domain={[0, 100]} />
              <Tooltip labelFormatter={fullLabel} formatter={(v) => (v === null ? "нет оценки" : `${v}%`)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <ReferenceLine y={data.thresholds.pass} stroke="#687385" strokeDasharray="4 4" />
              <Line dataKey="Среднее по группе" stroke="#9aa3af" strokeWidth={2} strokeDasharray="6 3" dot={false} />
              {shown.map((s, i) => <Line key={s.key} dataKey={s.name} stroke={SERIES[i % SERIES.length]} strokeWidth={2} dot={{ r: 4 }} connectNulls={false} />)}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}

function RawPanel({ data }: { data: GaAnalysis }) {
  const [crit, setCrit] = useState(data.criteria[0] ?? "");
  const c = data.criteria.includes(crit) ? crit : data.criteria[0];
  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Исходные баллы по критерию</h3>
          <div className="muted small">полученный / максимальный балл, как в источнике; «пусто» — оценки нет, 0 — ноль баллов</div>
        </div>
        <select value={c} onChange={(e) => setCrit(e.target.value)}>
          {data.criteria.map((x) => <option key={x} value={x}>{x}{data.common_criteria.includes(x) ? "" : " (не во всех работах)"}</option>)}
        </select>
      </div>
      <div className="table-scroll" style={{ maxHeight: 360 }}>
        <table>
          <thead><tr><th>Обучающийся</th>{data.works.map((w) => <th key={w.key} title={w.name}>{short(w.name, 16)}</th>)}<th>Разница</th></tr></thead>
          <tbody>
            {data.students.map((s) => {
              const d = s.criteria_delta[c];
              return (
                <tr key={s.key}>
                  <td>{s.name}</td>
                  {data.works.map((w) => {
                    const v = data.raw[s.key]?.[w.key]?.[c];
                    if (!v) return <td key={w.key} className="muted">—</td>;
                    return <td key={w.key} className={v.score === null ? "muted" : ""}>{v.score === null ? "пусто" : v.score} / {v.max}</td>;
                  })}
                  <td className={deltaClass(d?.delta ?? null)}>{pp(d?.delta ?? null)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SupportPanel({ data, advice, loading, onAsk, useLlm, setUseLlm, llmAvailable, studentChosen }: {
  data: GaAnalysis; advice: GaAdvice | null; loading: boolean; onAsk: () => void; useLlm: boolean;
  setUseLlm: (v: boolean) => void; llmAvailable: boolean; studentChosen: boolean;
}) {
  return (
    <div className="grid cols-2">
      <div className="panel">
        <h3>Кому нужна поддержка</h3>
        <div className="small" style={{ marginBottom: 8 }}>
          {data.rules.map((r) => <div key={r.id}><b>{r.id}.</b> {r.text}</div>)}
        </div>
        {data.support.length === 0 ? <div className="muted small">Ни одно правило не сработало.</div> : (
          <table>
            <thead><tr><th>Обучающийся</th><th>Сработавшие правила</th></tr></thead>
            <tbody>
              {data.support.map((s) => (
                <tr key={s.key}><td>{s.name}</td><td className="small">{s.rules.map((h, i) => <div key={i}><b>{h.rule}</b> {h.text}</div>)}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Персональные ЖИ-рекомендации</h3>
            <div className="muted small">
              {studentChosen ? "для выбранного обучающегося" : "для двух первых обучающихся из списка поддержки"}: показатель, следующее задание и критерий проверки
            </div>
          </div>
          <div className="row" style={{ gap: 8 }}>
            <label className="small row" style={{ gap: 4 }}>
              <input type="checkbox" checked={useLlm && llmAvailable} disabled={!llmAvailable} onChange={(e) => setUseLlm(e.target.checked)} /> ЖИ
            </label>
            <button className="btn primary" disabled={loading || (!studentChosen && data.support.length === 0)} onClick={onAsk}>
              {loading ? "Готовлю…" : "Подготовить"}
            </button>
          </div>
        </div>
        {!llmAvailable && <div className="muted small">ЖИ не подключён на сервере — рекомендации строятся по правилам.</div>}
        {advice?.fallback_reason && <div className="notice small">ЖИ не ответил, показаны рекомендации по правилам.</div>}
        {advice?.recommendations.map((r) => (
          <div key={r.student_key} className="panel" style={{ marginTop: 10, boxShadow: "none" }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <b>{r.name}</b>
              <span className={`chip ${r.mode === "llm" ? "" : "gray"}`}>{r.mode === "llm" ? `ЖИ · ${r.model ?? ""}` : "по правилам"}</span>
            </div>
            {r.indicator && <div className="small" style={{ marginTop: 6 }}><b>Показатель:</b> {r.indicator.text} <span className="muted">({r.indicator.criterion}, {r.indicator.work}: {r.indicator.value_pct}%)</span></div>}
            {r.next_task && <div className="small"><b>Следующее задание:</b> #{r.next_task.task_id} «{r.next_task.title}» — {r.next_task.why}</div>}
            {r.check && <div className="small"><b>Проверка продвижения:</b> {r.check.text} <span className="muted">({r.check.criterion} ≥ {r.check.target_pct}%)</span></div>}
            <div className="small" style={{ marginTop: 4 }}>{r.advice}</div>
            {r.ai_rejected && (
              <div className="notice small" style={{ marginTop: 6 }}>
                Ответ ЖИ отклонён проверкой обоснованности ({r.ai_rejected.join("; ")}) — показана рекомендация по правилам.
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

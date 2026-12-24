import { useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  api, LEVEL_COLOR, LEVEL_LABEL, SERIES, type GaAdvice, type GaAnalysis, type GaDataset, type GaForecast, type GaGoal,
  type GaPreview, type GaQuery, type GaRecommendation, type GaResult, type GaThresholds, type Group, type Level,
} from "../api";

const LEVELS: Level[] = ["high", "medium", "low"];
const AXIS = { fontSize: 11, fill: "#687385" };
const GRID = "#eef0f3";
const COLOR_A = "#3a4fd6";
const COLOR_B = "#e07b39";
// Category ticks show a shortened name; the tooltip title shows the full one.
const fullLabel = (label: unknown, payload: ReadonlyArray<{ payload?: { full?: string } }>) => payload?.[0]?.payload?.full ?? String(label);
const short = (s: string, n = 18) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
const initials = (name: string) => name.split(/\s+/).slice(0, 2).map((p) => p[0] ?? "").join("").toUpperCase();
const fmtPct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v}%`);
const today = () => new Date().toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });

interface Props { llmAvailable: boolean }

export default function GradeAnalyticsPage({ llmAvailable }: Props) {
  const [view, setView] = useState<"analysis" | "compare">("analysis");
  const [source, setSource] = useState<GaQuery["source"]>("upload");
  const [datasets, setDatasets] = useState<GaDataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [group, setGroup] = useState("");
  const [th, setTh] = useState<GaThresholds>({ pass: 50, high: 75, drop: 10 });
  const [horizon, setHorizon] = useState<number | null>(null); // null = the next work
  const [works, setWorks] = useState<string[]>([]);       // [] = all works
  const [student, setStudent] = useState("");             // "" = whole group
  const [data, setData] = useState<GaAnalysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const [advice, setAdvice] = useState<GaAdvice | null>(null);
  const [adviceLoading, setAdviceLoading] = useState(false);
  const [useLlm, setUseLlm] = useState(true);
  const [datasetsLoaded, setDatasetsLoaded] = useState(false);
  const [goals, setGoals] = useState<GaGoal[]>([]);
  const [exporting, setExporting] = useState(false);

  const loadDatasets = (select?: number) =>
    api.gaDatasets().then((ds) => {
      setDatasets(ds);
      if (!ds.length && select === undefined) setSource("platform");  // nothing uploaded: show the platform's own results
      setDatasetId((cur) => select ?? (ds.some((d) => d.id === cur) ? cur : ds[0]?.id ?? null));
    }).catch((e) => setError(e.message)).finally(() => setDatasetsLoaded(true));

  useEffect(() => {
    loadDatasets();
    api.groups().then(setGroups).catch(() => {});
  }, []);

  const query: GaQuery = useMemo(() => ({
    source, dataset_id: datasetId, group: group || null, works: works.length ? works : null,
    students: student ? [student] : null, thresholds: th, horizon,
  }), [source, datasetId, group, works, student, th, horizon]);

  useEffect(() => {
    setAdvice(null);
    if (view !== "analysis") return;
    if (source === "upload" && !datasetId) { setData(null); return; }
    setLoading(true);
    setError("");
    const t = window.setTimeout(() => {
      api.gaAnalyse(query).then(setData).catch((e) => setError(e.message)).finally(() => setLoading(false));
    }, 250);
    return () => window.clearTimeout(t);
  }, [query, view]);

  const loadGoals = () => {
    if (source === "upload" && !datasetId) { setGoals([]); return; }
    api.gaGoals(source, source === "upload" ? datasetId : undefined).then(setGoals).catch(() => {});
  };
  useEffect(loadGoals, [source, datasetId]);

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
    if (!ds || !window.confirm(`Удалить набор «${ds.name}» вместе с его целями? Это действие нельзя отменить.`)) return;
    await api.gaDelete(ds.id).catch((e) => setError(e.message));
    loadDatasets();
  };
  const askAdvice = async () => {
    setAdviceLoading(true);
    try {
      setAdvice(await api.gaAdvice({ ...query, students: null, student_keys: student ? [student] : undefined, use_llm: useLlm }));
    } catch (e) { setError((e as Error).message); } finally { setAdviceLoading(false); }
  };
  const assign = async (r: GaRecommendation) => {
    if (!r.next_task || !r.check) return;
    try {
      await api.gaCreateGoal({
        source, dataset_id: source === "upload" ? datasetId : null, student_key: r.student_key, student_name: r.name,
        task_id: r.next_task.task_id, criterion: r.check.criterion, baseline_pct: r.indicator?.value_pct ?? null,
        target_pct: r.check.target_pct, note: r.advice,
      });
      loadGoals();
    } catch (e) { setError((e as Error).message); }
  };
  const exportExcel = async () => {
    setExporting(true);
    try { await api.gaExport(query); } catch (e) { setError((e as Error).message); } finally { setExporting(false); }
  };

  const toggleWork = (k: string) => setWorks((w) => (w.includes(k) ? w.filter((x) => x !== k) : [...w, k]));
  const noData = source === "upload" && datasetsLoaded && datasets.length === 0;
  const sourceName = source === "upload" ? datasets.find((d) => d.id === datasetId)?.name ?? "Файл" : group ? `Группа ${group}` : "Все группы системы";
  const thresholds = (
    <div className="ga-thresholds" title="Пороги уровней, правило R2 и горизонт прогноза">
      <ThresholdInput label="Сдача" unit="%" value={th.pass} onChange={(v) => setTh({ ...th, pass: v })} />
      <ThresholdInput label="Высокий" unit="%" value={th.high} onChange={(v) => setTh({ ...th, high: v })} />
      <ThresholdInput label="Падение" unit="п.п." value={th.drop} onChange={(v) => setTh({ ...th, drop: v })} />
      <ThresholdInput label="Прогноз к №" unit="" value={horizon ?? data?.forecast?.horizon ?? 0}
        onChange={(v) => setHorizon(v > 0 ? Math.min(50, v) : null)} />
    </div>
  );

  return (
    <div className="ga">
      <header className="ga-hero">
        <div>
          <div className="ga-eyebrow">Аналитика по критериям</div>
          <h2>AI-GradeAnalytics</h2>
          <p className="muted">Результаты группы и каждого обучающегося, динамика по навыкам, прогноз и персональные рекомендации ИИ.</p>
        </div>
        <div className="source-tabs ga-view-tabs">
          <button className={view === "analysis" ? "active" : ""} onClick={() => setView("analysis")}>Анализ</button>
          <button className={view === "compare" ? "active" : ""} onClick={() => setView("compare")}>Сравнение групп</button>
        </div>
      </header>

      {view === "compare" ? (
        <ComparePanel datasets={datasets} groups={groups} th={th} horizon={horizon} thresholds={thresholds} />
      ) : (
        <>
          <div className="panel ga-toolbar">
            <div className="source-tabs ga-source">
              <button className={source === "upload" ? "active" : ""} onClick={() => setSource("upload")}>Файл Excel/CSV</button>
              <button className={source === "platform" ? "active" : ""} onClick={() => setSource("platform")}>Из системы</button>
            </div>
            {source === "upload" ? (
              <label className="field ga-grow">Набор данных
                <select value={datasetId ?? ""} onChange={(e) => setDatasetId(Number(e.target.value) || null)} disabled={datasets.length === 0}>
                  {datasets.length === 0 && <option value="">Наборов пока нет</option>}
                  {datasets.map((d) => <option key={d.id} value={d.id}>{d.name} · {d.students} студ. · {d.works} раб.</option>)}
                </select>
              </label>
            ) : (
              <label className="field ga-grow">Группа
                <select value={group} onChange={(e) => setGroup(e.target.value)}>
                  <option value="">Все группы</option>
                  {groups.map((g) => <option key={g.group_name} value={g.group_name}>{g.group_name} ({g.students})</option>)}
                </select>
              </label>
            )}
            {source === "upload" && (
              <div className="ga-actions">
                <button className="btn primary" onClick={() => setImporting((v) => !v)}>{importing ? "Скрыть загрузку" : "Загрузить файл"}</button>
                <button className="btn" onClick={loadSample}>Демо-набор</button>
                <button className="btn ghost" onClick={() => api.gaTemplate().catch((e) => setError(e.message))}>Шаблон CSV</button>
                {datasetId && <button className="btn ghost danger" onClick={removeDataset}>Удалить</button>}
              </div>
            )}
            <div className="ga-toolbar-row">
              {thresholds}
              {data && !data.empty && (
                <div className="ga-export">
                  <button className="btn" disabled={exporting} onClick={exportExcel}>
                    <span className="ga-ico xls" aria-hidden>X</span>{exporting ? "Готовлю…" : "Отчёт Excel"}
                  </button>
                  <button className="btn" onClick={() => window.print()} title="Откроется печать — выберите «Сохранить как PDF»">
                    <span className="ga-ico pdf" aria-hidden>P</span>Отчёт PDF
                  </button>
                </div>
              )}
            </div>
            {source === "platform" && (
              <p className="muted small ga-note">
                Работа — задание с ИИ-проверкой, критерии — четыре критерия рубрики (балл = оценка × вес). Нет попытки — пустая ячейка, а не ноль.
              </p>
            )}
          </div>

          {importing && <ImportPanel onDone={(id) => { setImporting(false); setSource("upload"); loadDatasets(id); }} />}
          {error && <div className="notice error">{error}</div>}

          {noData && !importing && (
            <div className="panel ga-empty">
              <div className="ga-empty-icon" aria-hidden>▦</div>
              <h3>Загрузите результаты, чтобы начать</h3>
              <p className="muted">Файл Excel или CSV с колонками «Студент, Работа, Критерий, Балл, Макс» — или готовый демо-набор на 18 обучающихся.</p>
              <div className="row" style={{ justifyContent: "center" }}>
                <button className="btn primary" onClick={() => setImporting(true)}>Загрузить файл</button>
                <button className="btn" onClick={loadSample}>Открыть демо-набор</button>
              </div>
            </div>
          )}
          {loading && !data && <div className="panel muted">Считаю результаты…</div>}
          {data?.empty && <div className="panel muted">Нет оценок для выбранного источника.</div>}

          {data && !data.empty && (
            <div className={`ga-body ${loading ? "is-loading" : ""}`}>
              <div className="ga-print-head">
                <div className="ga-eyebrow">Отчёт AI-GradeAnalytics · {today()}</div>
                <h2>{sourceName}</h2>
                <div className="muted small">
                  Порог сдачи {th.pass}%, высокий уровень от {th.high}%, правило R2 — падение на {th.drop} п.п.
                  {works.length > 0 && ` · Работы: ${data.works.map((w) => w.name).join(", ")}`}
                </div>
              </div>
              <KpiStrip data={data} />

              <div className="panel ga-filters">
                <div className="ga-filter-works">
                  <span className="ga-label">Работы</span>
                  <div className="ga-pills">
                    <button className={`ga-pill ${works.length === 0 ? "on" : ""}`} onClick={() => setWorks([])}>Все</button>
                    {data.all_works.map((w, i) => (
                      <button key={w.key} className={`ga-pill ${works.includes(w.key) ? "on" : ""}`} onClick={() => toggleWork(w.key)} title={w.name}>
                        <span className="ga-pill-n">{i + 1}</span>{short(w.name, 30)}
                      </button>
                    ))}
                  </div>
                </div>
                <label className="field ga-student">Обучающийся
                  <select value={student} onChange={(e) => setStudent(e.target.value)}>
                    <option value="">Вся группа ({data.all_students.length})</option>
                    {data.all_students.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
                  </select>
                </label>
                <div className="ga-reqs">
                  {data.requirements.map((r) => (
                    <span key={r.name} className={`ga-req ${r.ok ? "ok" : "bad"}`} title={r.name}>
                      {r.ok ? "✓" : "!"} {r.name.replace("Не меньше ", "≥ ")} · <b>{r.value}</b>
                    </span>
                  ))}
                </div>
                <details className="ga-method">
                  <summary>Как считается и почему такие пороги</summary>
                  <p>
                    Результат за работу = 100 × Σ полученных баллов / Σ максимальных по критериям, у которых есть оценка.
                    Пустая ячейка — не ноль: она не входит ни в числитель, ни в знаменатель, а в таблицах видно, сколько
                    критериев и студентов вошло в расчёт. Работа без единой оценки не учитывается в средних.
                  </p>
                  <p>{data.thresholds_note}</p>
                  <p>{data.forecast.note}</p>
                </details>
              </div>

              <GroupPanel data={data} />
              <CriteriaChange data={data} />
              <IndividualPanel data={data} />
              <div className="ga-split">
                <DynamicsPanel data={data} />
                <ForecastPanel data={data} />
              </div>
              <RawPanel data={data} />
              <SupportPanel data={data} />
              <AdvicePanel data={data} advice={advice} loading={adviceLoading} onAsk={askAdvice}
                useLlm={useLlm} setUseLlm={setUseLlm} llmAvailable={llmAvailable} studentChosen={!!student}
                goals={goals} onAssign={assign} />
              <GoalsPanel goals={goals} onChange={loadGoals} onError={setError} />
            </div>
          )}
        </>
      )}
    </div>
  );
}

function ThresholdInput({ label, unit, value, onChange }: { label: string; unit: string; value: number; onChange: (v: number) => void }) {
  return (
    <label className="ga-th">
      <span>{label}</span>
      <input type="number" min={1} max={100} value={value} onChange={(e) => onChange(Number(e.target.value))} />
      <em>{unit}</em>
    </label>
  );
}

function Delta({ v, unit = "п.п." }: { v: number | null; unit?: string }) {
  if (v === null) return <span className="ga-delta none">—</span>;
  const cls = v > 0 ? "up" : v < 0 ? "down" : "flat";
  return <span className={`ga-delta ${cls}`}>{v > 0 ? "↑" : v < 0 ? "↓" : "→"} {v > 0 ? "+" : ""}{v} {unit}</span>;
}

function KpiStrip({ data }: { data: GaAnalysis }) {
  const first = data.works[0];
  const last = data.works[data.works.length - 1];
  const gc = data.group_change;
  return (
    <div className="ga-kpis">
      <div className="ga-kpi">
        <div className="l">Обучающихся</div>
        <div className="v">{data.students.length < data.all_students.length ? `${data.students.length} / ` : ""}{data.all_students.length}</div>
        <div className="s">{data.works.length} работ · {data.criteria.length} критерия</div>
      </div>
      <div className="ga-kpi">
        <div className="l">Средний результат</div>
        <div className="v">{fmtPct(last?.mean)}</div>
        <div className="s">{gc ? <>к первой работе <Delta v={gc.mean.delta} /></> : `по работе «${short(last?.name ?? "", 22)}»`}</div>
      </div>
      <div className="ga-kpi">
        <div className="l">Сдали последнюю работу</div>
        <div className="v">{fmtPct(last?.pass_rate)}</div>
        <div className="s">{last ? `${last.passed} из ${last.counted} учтённых · порог ${data.thresholds.pass}%` : "—"}</div>
      </div>
      <div className="ga-kpi">
        <div className="l">Уровни в последней работе</div>
        <LevelBar levels={last?.levels} big />
        <div className="s">{first && last && first !== last ? `в первой: ${LEVELS.map((l) => first.levels[l]).join(" / ")}` : "высокий / средний / низкий"}</div>
      </div>
      <div className={`ga-kpi ${data.support.length ? "alert" : ""}`}>
        <div className="l">Нужна поддержка</div>
        <div className="v">{data.support.length}</div>
        <div className="s">по правилам R1 и R2</div>
      </div>
      <div className={`ga-kpi ${data.forecast.risk.length ? "warn" : ""}`}>
        <div className="l">Прогноз к работе № {data.forecast.horizon}</div>
        <div className="v">{fmtPct(data.forecast.mean)}</div>
        <div className="s">{data.forecast.risk.length ? `${data.forecast.risk.length} рискуют не набрать ${data.thresholds.pass}%` : "все выше порога"}</div>
      </div>
    </div>
  );
}

function LevelBar({ levels, big }: { levels?: Record<Level, number>; big?: boolean }) {
  if (!levels) return null;
  const total = LEVELS.reduce((s, l) => s + levels[l], 0) || 1;
  return (
    <div className={`ga-levelbar ${big ? "big" : ""}`} title={LEVELS.map((l) => `${LEVEL_LABEL[l]}: ${levels[l]}`).join(", ")}>
      {LEVELS.map((l) => levels[l] > 0 && (
        <span key={l} style={{ flexGrow: levels[l], background: LEVEL_COLOR[l] }}>{levels[l] / total >= 0.12 ? levels[l] : ""}</span>
      ))}
    </div>
  );
}

function ImportPanel({ onDone }: { onDone: (id: number) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [pv, setPv] = useState<GaPreview | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);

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
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Загрузка результатов</h3>
          <div className="muted small">
            Колонки <b>Студент · Работа · Критерий · Балл · Макс</b>, по строке на критерий — или по строке на студента с заголовками
            «Работа 1 | Корректность | 10». Пустой балл — нет оценки, 0 — ноль баллов.
          </div>
        </div>
      </div>
      <label className={`dropzone ${over ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files?.[0] ?? null); }}>
        <input type="file" accept=".csv,.xlsx" hidden onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        <b>{file ? file.name : "Перетащите файл сюда или нажмите, чтобы выбрать"}</b>
        <div className="muted small">.xlsx или .csv, до 10 МБ</div>
      </label>
      {err && <div className="notice error" style={{ marginTop: 12 }}>{err}</div>}
      {pv && (
        <div className="ga-preview">
          <div className="ga-preview-stats">
            <div><b>{pv.stats.records}</b><span>оценок</span></div>
            <div><b>{pv.stats.empty}</b><span>пустых</span></div>
            <div><b>{pv.stats.zero}</b><span>нулей</span></div>
            <div><b>{pv.stats.students}</b><span>студентов</span></div>
            <div><b>{pv.stats.works}</b><span>работ</span></div>
            <div><b>{pv.stats.criteria}</b><span>критериев</span></div>
          </div>
          <div className="ga-reqs">
            {pv.requirements.map((r) => <span key={r.name} className={`ga-req ${r.ok ? "ok" : "bad"}`}>{r.ok ? "✓" : "!"} {r.name.replace("Не меньше ", "≥ ")} · <b>{r.value}</b></span>)}
          </div>
          {pv.error_count > 0 && (
            <div className="notice error">
              <b>Недопустимые значения: {pv.error_count}. Файл не сохранится, пока они не исправлены.</b>
              <ul>{pv.errors.map((e) => <li key={e}>{e}</li>)}</ul>
            </div>
          )}
          {pv.warnings.length > 0 && <div className="notice">{pv.warnings.map((w) => <div key={w}>{w}</div>)}</div>}
          <div className="row">
            <label className="field ga-grow">Название набора<input value={name} onChange={(e) => setName(e.target.value)} /></label>
            <button className="btn primary" style={{ alignSelf: "flex-end" }} disabled={busy || pv.error_count > 0 || pv.stats.records === 0} onClick={save}>
              {busy ? "Сохраняю…" : "Сохранить набор"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function GroupPanel({ data }: { data: GaAnalysis }) {
  const th = data.thresholds;
  const chart = data.works.map((w) => ({ name: short(w.name), full: w.name, ...w.levels }));
  return (
    <div className="ga-split">
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Группа по работам</h3>
            <div className="muted small">средний результат, доля сдавших (≥ {th.pass}%) и уровни</div>
          </div>
        </div>
        <div className="ga-works">
          {data.works.map((w, i) => (
            <div key={w.key} className="ga-work">
              <div className="ga-work-head">
                <span className="ga-pill-n">{i + 1}</span>
                <b title={w.name}>{w.name}</b>
                <span className="muted small">
                  учтено {w.counted} из {w.students}
                  {w.empty > 0 && ` · ${w.empty} без оценки`}{w.partial > 0 && ` · ${w.partial} неполн.`}
                </span>
              </div>
              <div className="ga-work-metrics">
                <div className="ga-metric">
                  <span className="muted small">Средний</span>
                  <b>{fmtPct(w.mean)}</b>
                  <div className="ga-meter" title={`порог сдачи ${th.pass}%`}>
                    <i style={{ width: `${w.mean ?? 0}%`, background: w.mean !== null && w.mean >= th.pass ? "var(--accent)" : "var(--low)" }} />
                    <em style={{ left: `${th.pass}%` }} />
                  </div>
                </div>
                <div className="ga-metric">
                  <span className="muted small">Сдали</span>
                  <b>{fmtPct(w.pass_rate)}</b>
                  <span className="muted small">{w.passed} чел.</span>
                </div>
                <div className="ga-metric ga-metric-wide">
                  <span className="muted small">Высокий · средний · низкий</span>
                  <LevelBar levels={w.levels} />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="panel">
        <h3>Распределение по уровням</h3>
        <div className="muted small">число обучающихся каждого уровня в работе</div>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={chart} margin={{ top: 12, right: 8, left: -18, bottom: 0 }} barCategoryGap="28%">
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="name" tick={AXIS} interval={0} tickLine={false} axisLine={{ stroke: GRID }} />
            <YAxis tick={AXIS} allowDecimals={false} tickLine={false} axisLine={false} />
            <Tooltip cursor={{ fill: "rgba(58,79,214,.06)" }} labelFormatter={fullLabel}
              formatter={(v, n): [string, string] => [String(v), LEVEL_LABEL[n as Level]]} />
            {LEVELS.slice().reverse().map((l, i) => (
              <Bar key={l} dataKey={l} stackId="lv" fill={LEVEL_COLOR[l]} stroke="#fff" strokeWidth={2}
                radius={i === LEVELS.length - 1 ? [5, 5, 0, 0] : [0, 0, 0, 0]} />
            ))}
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

/** First vs last work for the group mean and every criterion: two dots on a 0–100 track joined by a line. */
function CriteriaChange({ data }: { data: GaAnalysis }) {
  const gc = data.group_change;
  if (!gc) return null;
  const names = Object.fromEntries(data.works.map((w) => [w.key, w.name]));
  const rows = [{ criterion: "Средний результат", ...gc.mean, total: true }, ...gc.criteria.map((c) => ({ ...c, total: false }))];
  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Что изменилось по навыкам</h3>
          <div className="muted small">«{short(names[gc.first], 28)}» → «{short(names[gc.last], 28)}», средний процент группы по критерию</div>
        </div>
        <div className="legend-inline small">
          <span><i className="ga-dot first" />первая работа</span>
          <span><i className="ga-dot last" />последняя</span>
        </div>
      </div>
      <div className="ga-dumbbells">
        {rows.map((r) => {
          const lo = Math.min(r.first ?? 0, r.last ?? 0), hi = Math.max(r.first ?? 0, r.last ?? 0);
          const cls = r.delta === null ? "" : r.delta > 0 ? "up" : r.delta < 0 ? "down" : "";
          return (
            <div key={r.criterion} className={`ga-db ${r.total ? "total" : ""}`}>
              <span className="ga-db-name">{r.criterion}</span>
              <div className="ga-db-track">
                <em style={{ left: `${data.thresholds.pass}%` }} title={`порог ${data.thresholds.pass}%`} />
                {r.first !== null && r.last !== null && <span className={`ga-db-line ${cls}`} style={{ left: `${lo}%`, width: `${hi - lo}%` }} />}
                {r.first !== null && <i className="ga-dot first" style={{ left: `${r.first}%` }} title={`первая: ${r.first}%`} />}
                {r.last !== null && <i className="ga-dot last" style={{ left: `${r.last}%` }} title={`последняя: ${r.last}%`} />}
              </div>
              <span className="ga-db-vals small muted">{fmtPct(r.first)} → <b>{fmtPct(r.last)}</b></span>
              <Delta v={r.delta} />
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ResultCell({ r }: { r: GaResult | undefined }) {
  if (!r || r.pct === null) return <td className="ga-cell none" title="нет ни одной оценки — не учитывается">нет оценки</td>;
  return (
    <td className={`ga-cell ${r.level}`}
      title={`${r.obtained} из ${r.max} баллов; учтено критериев ${r.counted} из ${r.total}${r.empty.length ? `, пусто: ${r.empty.join(", ")}` : ""}`}>
      <b>{r.pct}%</b>
      <span>{r.obtained}/{r.max}{r.counted < r.total && ` · ${r.counted}/${r.total} кр.`}</span>
    </td>
  );
}

function IndividualPanel({ data }: { data: GaAnalysis }) {
  return (
      <div className="panel">
        <div className="panel-head">
          <div>
            <h3>Индивидуальные результаты</h3>
            <div className="muted small">процент = 100 × полученные / максимальные баллы · разница первой и последней работы в п.п.</div>
          </div>
        </div>
        <div className="table-scroll ga-table">
          <table>
            <thead>
              <tr>
                <th>Обучающийся</th>
                {data.works.map((w, i) => <th key={w.key} title={w.name} className="ga-th-work"><span className="ga-pill-n">{i + 1}</span>{short(w.name, 14)}</th>)}
                <th>Разница</th>
                <th title={data.forecast.note}>Прогноз · № {data.forecast.horizon}</th>
              </tr>
            </thead>
            <tbody>
              {data.students.map((s) => (
                <tr key={s.key}>
                  <td>
                    <div className="ga-person">
                      <span className={`ga-avatar ${s.support.length ? "warn" : ""}`}>{initials(s.name)}</span>
                      <span>
                        {s.name}
                        {s.support.length > 0 && <span className="ga-flag" title={s.support.map((h) => h.text).join("\n")}>{s.support.map((h) => h.rule).filter((v, i, a) => a.indexOf(v) === i).join(" · ")}</span>}
                      </span>
                    </div>
                  </td>
                  {data.works.map((w) => <ResultCell key={w.key} r={s.results[w.key]} />)}
                  <td><Delta v={s.delta} /></td>
                  <td><ForecastPill f={s.forecast} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
  );
}

function DynamicsPanel({ data }: { data: GaAnalysis }) {
  const shown = data.students.length <= 8 ? data.students : data.students.filter((s) => s.support.length).slice(0, 6);
  const line = data.works.map((w) => {
    const row: Record<string, string | number | null> = { name: short(w.name), full: w.name, "Среднее по группе": w.mean };
    shown.forEach((s) => { row[s.name] = s.results[w.key]?.pct ?? null; });
    return row;
  });
  return (
      <div className="panel">
        <h3>Динамика</h3>
        <div className="muted small">
          {data.students.length <= 8 ? "выбранные обучающиеся" : "те, кому нужна поддержка"} и среднее по группе (пунктир)
        </div>
        <ResponsiveContainer width="100%" height={360}>
          <LineChart data={line} margin={{ top: 14, right: 16, left: -18, bottom: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="name" tick={AXIS} interval={0} tickLine={false} axisLine={{ stroke: GRID }} padding={{ left: 36, right: 36 }} />
            <YAxis tick={AXIS} domain={[0, 100]} tickLine={false} axisLine={false} />
            <Tooltip labelFormatter={fullLabel} formatter={(v) => (v === null ? "нет оценки" : `${v}%`)} />
            <Legend wrapperStyle={{ fontSize: 12 }} iconType="plainline" />
            <ReferenceLine y={data.thresholds.pass} stroke="#cf4a45" strokeOpacity={0.5} strokeDasharray="3 4"
              label={{ value: `порог ${data.thresholds.pass}%`, position: "insideBottomRight", fontSize: 10, fill: "#cf4a45" }} />
            <Line dataKey="Среднее по группе" stroke="#9aa3af" strokeWidth={2} strokeDasharray="6 4" dot={false} />
            {shown.map((s, i) => (
              <Line key={s.key} dataKey={s.name} stroke={SERIES[i % SERIES.length]} strokeWidth={2.5}
                dot={{ r: 4, strokeWidth: 2, fill: "#fff" }} activeDot={{ r: 6 }} connectNulls={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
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
          <div className="muted small">балл / максимум, как в источнике · «пусто» — оценки нет, 0 — ноль баллов</div>
        </div>
        <div className="source-tabs ga-crit-tabs">
          {data.criteria.map((x) => (
            <button key={x} className={x === c ? "active" : ""} onClick={() => setCrit(x)}
              title={data.common_criteria.includes(x) ? x : `${x} — есть не во всех работах`}>{x}</button>
          ))}
        </div>
      </div>
      <div className="table-scroll ga-table">
        <table>
          <thead><tr><th>Обучающийся</th>{data.works.map((w, i) => <th key={w.key} title={w.name} className="ga-th-work"><span className="ga-pill-n">{i + 1}</span>{short(w.name, 16)}</th>)}<th>Разница</th></tr></thead>
          <tbody>
            {data.students.map((s) => {
              const d = s.criteria_delta[c];
              return (
                <tr key={s.key}>
                  <td>{s.name}</td>
                  {data.works.map((w) => {
                    const v = data.raw[s.key]?.[w.key]?.[c];
                    if (!v) return <td key={w.key} className="muted">—</td>;
                    if (v.score === null) return <td key={w.key}><span className="ga-empty-cell">пусто</span> <span className="muted small">/ {v.max}</span></td>;
                    const share = v.score / v.max;
                    return (
                      <td key={w.key}>
                        <div className="ga-raw">
                          <b className={v.score === 0 ? "zero" : ""}>{v.score}</b><span className="muted small">/ {v.max}</span>
                          <i><em style={{ width: `${share * 100}%` }} /></i>
                        </div>
                      </td>
                    );
                  })}
                  <td><Delta v={d?.delta ?? null} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SupportPanel({ data }: { data: GaAnalysis }) {
  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Кому нужна поддержка</h3>
          <div className="muted small">обучающиеся, у которых сработало хотя бы одно правило</div>
        </div>
        <div className="ga-rules">
          {data.rules.map((r) => <span key={r.id} className="ga-rule"><b>{r.id}</b>{r.text}</span>)}
        </div>
      </div>
      {data.support.length === 0 ? (
        <div className="ga-ok">✓ Ни одно правило не сработало — поддержка по этим данным не нужна.</div>
      ) : (
        <div className="ga-support">
          {data.support.map((s) => (
            <div key={s.key} className="ga-support-card">
              <div className="ga-person">
                <span className="ga-avatar warn">{initials(s.name)}</span>
                <div>
                  <b>{s.name}</b>
                  <div className="muted small">последняя работа {fmtPct(s.last)} · <Delta v={s.delta} /></div>
                </div>
              </div>
              <ul>
                {s.rules.map((h, i) => <li key={i}><span className={`ga-rule-tag ${h.rule}`}>{h.rule}</span>{h.text}</li>)}
              </ul>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AdvicePanel({ data, advice, loading, onAsk, useLlm, setUseLlm, llmAvailable, studentChosen, goals, onAssign }: {
  data: GaAnalysis; advice: GaAdvice | null; loading: boolean; onAsk: () => void; useLlm: boolean;
  setUseLlm: (v: boolean) => void; llmAvailable: boolean; studentChosen: boolean;
  goals: GaGoal[]; onAssign: (r: GaRecommendation) => Promise<void>;
}) {
  return (
    <div className="panel ga-advice">
      <div className="panel-head">
        <div>
          <h3>Персональные рекомендации ИИ</h3>
          <div className="muted small">
            {studentChosen ? "для выбранного обучающегося" : "для двух первых обучающихся из списка поддержки"} — показатель, следующее задание
            и критерий, по которому видно продвижение. Каждая цифра сверяется с данными.
          </div>
        </div>
        <div className="row">
          <label className="ga-switch">
            <input type="checkbox" checked={useLlm && llmAvailable} disabled={!llmAvailable} onChange={(e) => setUseLlm(e.target.checked)} />
            <span />ИИ
          </label>
          <button className="btn primary" disabled={loading || (!studentChosen && data.support.length === 0)} onClick={onAsk}>
            {loading ? "Готовлю…" : advice ? "Обновить" : "Подготовить"}
          </button>
        </div>
      </div>
      {!llmAvailable && <div className="muted small">ИИ не подключён на сервере — рекомендации строятся по правилам.</div>}
      {advice?.fallback_reason && <div className="notice small">ИИ не ответил, показаны рекомендации по правилам.</div>}
      {loading && !advice && <div className="ga-skeleton"><i /><i /></div>}
      {advice && <div className="ga-recs">{advice.recommendations.map((r) => (
        <RecCard key={r.student_key} r={r} onAssign={onAssign}
          goal={goals.find((g) => g.student_key === r.student_key && g.task_id === r.next_task?.task_id)} />
      ))}</div>}
    </div>
  );
}

function RecCard({ r, goal, onAssign }: { r: GaRecommendation; goal?: GaGoal; onAssign: (r: GaRecommendation) => Promise<void> }) {
  const now = r.indicator?.value_pct ?? 0;
  const target = r.check?.target_pct ?? 0;
  const [busy, setBusy] = useState(false);
  return (
    <div className="ga-rec">
      <div className="ga-rec-head">
        <div className="ga-person">
          <span className="ga-avatar">{initials(r.name)}</span>
          <b>{r.name}</b>
        </div>
        <span className={`chip ${r.mode === "llm" ? "" : "gray"}`}>{r.mode === "llm" ? `ИИ · ${r.model ?? ""}` : "по правилам"}</span>
      </div>
      <div className="ga-rec-grid">
        <div className="ga-rec-block">
          <h4>Показатель</h4>
          {r.indicator ? (
            <>
              <div className="ga-rec-big">{r.indicator.value_pct}%</div>
              <div className="small"><b>{r.indicator.criterion}</b> · {short(r.indicator.work, 30)}</div>
              <div className="muted small">{r.indicator.text}</div>
            </>
          ) : <div className="muted small">нет оценённых работ</div>}
        </div>
        <div className="ga-rec-block">
          <h4>Следующее задание</h4>
          {r.next_task ? (
            <>
              <div className="ga-rec-task">#{r.next_task.task_id} {r.next_task.title}</div>
              <div className="muted small">{r.next_task.why}</div>
            </>
          ) : <div className="muted small">в банке нет подходящего задания</div>}
        </div>
        <div className="ga-rec-block">
          <h4>Проверка продвижения</h4>
          {r.check ? (
            <>
              <div className="small"><b>{r.check.criterion}</b> ≥ {target}%</div>
              <div className="ga-goal" title={`сейчас ${now}%, цель ${target}%`}>
                <i style={{ width: `${now}%` }} />
                <em style={{ left: `${target}%` }} />
              </div>
              <div className="muted small">{r.check.text}</div>
            </>
          ) : <div className="muted small">—</div>}
        </div>
      </div>
      {r.advice && <p className="ga-rec-advice">{r.advice}</p>}
      <div className="ga-rec-foot">
        {goal ? (
          <span className={`ga-goal-status ${goal.status}`}>
            {goal.status === "open" ? "◷ Задание назначено — ждём решения" : goal.status === "met" ? `✓ Цель достигнута: ${goal.result_pct}%` : `✕ Пока не достигнута: ${goal.result_pct}%`}
          </span>
        ) : (
          <>
            <span className="muted small">
              Назначьте задание — после следующего ревью система сама сравнит «{r.check?.criterion ?? "критерий"}» с целью {target}%.
            </span>
            <button className="btn primary" disabled={busy || !r.next_task || !r.check}
              onClick={async () => { setBusy(true); await onAssign(r); setBusy(false); }}>
              {busy ? "Назначаю…" : `Назначить задание #${r.next_task?.task_id ?? ""}`}
            </button>
          </>
        )}
      </div>
      {r.ai_rejected && (
        <div className="notice small">Ответ ИИ не прошёл сверку с данными ({r.ai_rejected.join("; ")}) — показана рекомендация по правилам.</div>
      )}
    </div>
  );
}

function ForecastPill({ f }: { f: GaForecast | null }) {
  if (!f) return <span className="muted small">—</span>;
  const arrow = f.slope === null ? "" : f.slope > 0.5 ? "↗" : f.slope < -0.5 ? "↘" : "→";
  return (
    <span className={`ga-fc ${f.level}`} title={f.slope === null ? "одна работа — прогноз равен её результату" : `тренд ${f.slope > 0 ? "+" : ""}${f.slope} п.п. за работу, по ${f.points} работам`}>
      {arrow} {f.value}%
    </span>
  );
}

/** Results per work (solid) and the trend continued to the forecast work (dashed), on a 0–100 scale. */
function Spark({ values, f, pass, width = 220, height = 78 }: { values: (number | null)[]; f: GaForecast; pass: number; width?: number; height?: number }) {
  const n = Math.max(f.horizon, values.length);
  const pad = 8;
  const x = (i: number) => pad + (n === 1 ? 0 : (i * (width - 2 * pad)) / (n - 1));
  const plotH = height - 2 * pad - 12;
  const y = (v: number) => pad + ((100 - v) * plotH) / 100;
  const pts = values.map((v, i) => (v === null ? null : [x(i), y(v)] as const)).filter((p): p is readonly [number, number] => !!p);
  const last = pts[pts.length - 1];
  const fx = x(f.horizon - 1), fy = y(f.value);
  return (
    <svg className="ga-spark" viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img"
      aria-label={`Результаты ${values.map((v) => (v === null ? "нет" : `${v}%`)).join(", ")}; прогноз ${f.value}%`}>
      <line x1={pad} x2={width - pad} y1={y(pass)} y2={y(pass)} className="pass" />
      {Array.from({ length: n }, (_, i) => (
        <text key={i} x={x(i)} y={height - 2} className={`lbl ${i === f.horizon - 1 ? "fc-lbl" : ""}`} textAnchor="middle">
          {i === f.horizon - 1 ? `№${i + 1}` : i + 1}
        </text>
      ))}
      {pts.length > 1 && <polyline points={pts.map((p) => p.join(",")).join(" ")} className="actual" />}
      {last && <line x1={last[0]} y1={last[1]} x2={fx} y2={fy} className={`trend ${f.level}`} />}
      {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={3.5} className="dot" />)}
      <circle cx={fx} cy={fy} r={5} className={`fc ${f.level}`} />
    </svg>
  );
}

function ForecastPanel({ data }: { data: GaAnalysis }) {
  const fc = data.forecast;
  const byKey = Object.fromEntries(data.students.map((s) => [s.key, s]));
  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Прогноз к работе № {fc.horizon}</h3>
          <div className="muted small">кто при текущем темпе может не набрать {data.thresholds.pass}% — сплошная линия: результаты, пунктир: тренд</div>
        </div>
        <div className="ga-fc-sum">
          <span>средний прогноз <b>{fmtPct(fc.mean)}</b></span>
          <span className={fc.risk.length ? "bad" : "ok"}>в зоне риска <b>{fc.risk.length}</b></span>
        </div>
      </div>
      {fc.risk.length === 0 ? (
        <div className="ga-ok">✓ По тренду все обучающиеся остаются выше порога {data.thresholds.pass}%.</div>
      ) : (
        <div className="ga-risk">
          {fc.risk.map((r) => {
            const s = byKey[r.key];
            return (
              <div key={r.key} className="ga-risk-card">
                <div className="ga-person">
                  <span className="ga-avatar warn">{initials(r.name)}</span>
                  <div>
                    <b>{r.name}</b>
                    <div className="muted small">
                      {r.slope === null ? "одна оценённая работа" : `${r.slope > 0 ? "+" : ""}${r.slope} п.п. за работу · по ${r.points} работам`}
                    </div>
                  </div>
                  <span className={`ga-fc big ${r.level}`}>{r.value}%</span>
                </div>
                {s && <Spark values={data.works.map((w) => s.results[w.key]?.pct ?? null)} f={r} pass={data.thresholds.pass} />}
              </div>
            );
          })}
        </div>
      )}
      <p className="muted small ga-fc-note">{fc.note}</p>
    </div>
  );
}

function GoalsPanel({ goals, onChange, onError }: { goals: GaGoal[]; onChange: () => void; onError: (m: string) => void }) {
  const [manual, setManual] = useState<Record<number, string>>({});
  const counts = { open: 0, met: 0, missed: 0 };
  goals.forEach((g) => { counts[g.status] += 1; });
  const close = async (g: GaGoal) => {
    const v = Number(manual[g.id]);
    if (!Number.isFinite(v) || v < 0 || v > 100) { onError("Результат — число от 0 до 100"); return; }
    await api.gaGoalResult(g.id, v).then(onChange).catch((e) => onError(e.message));
  };
  const remove = async (g: GaGoal) => {
    if (!window.confirm(`Удалить цель «${g.criterion}» для ${g.student_name}?`)) return;
    await api.gaDeleteGoal(g.id).then(onChange).catch((e) => onError(e.message));
  };
  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Цели из рекомендаций</h3>
          <div className="muted small">задание назначено — после следующего ревью критерий сравнивается с целью автоматически</div>
        </div>
        {goals.length > 0 && (
          <div className="ga-goal-counts">
            <span className="open">в работе <b>{counts.open}</b></span>
            <span className="met">достигнуты <b>{counts.met}</b></span>
            <span className="missed">не достигнуты <b>{counts.missed}</b></span>
          </div>
        )}
      </div>
      {goals.length === 0 ? (
        <div className="ga-goal-empty muted small">Пока нет целей. Подготовьте рекомендации выше и нажмите «Назначить задание».</div>
      ) : (
        <div className="ga-goals">
          {goals.map((g) => {
            const res = g.result_pct;
            return (
              <div key={g.id} className={`ga-goalrow ${g.status}`}>
                <div className="ga-person">
                  <span className="ga-avatar">{initials(g.student_name)}</span>
                  <div>
                    <b>{g.student_name}</b>
                    <div className="muted small">#{g.task_id} {g.task_title ?? "задание удалено"}</div>
                  </div>
                </div>
                <div className="ga-goal-track">
                  <div className="small"><b>{g.criterion}</b> · цель {g.target_pct}%</div>
                  <div className="ga-goal-bar" title={`было ${fmtPct(g.baseline_pct)}, цель ${g.target_pct}%, результат ${fmtPct(res)}`}>
                    {g.baseline_pct !== null && <i className="base" style={{ left: `${g.baseline_pct}%` }} />}
                    {res !== null && <span className={`res ${g.status}`} style={{ width: `${res}%` }} />}
                    <em style={{ left: `${g.target_pct}%` }} />
                  </div>
                  <div className="muted small">было {fmtPct(g.baseline_pct)} → {res === null ? "ждём решения" : <>стало <b>{res}%</b></>}</div>
                </div>
                <div className="ga-goal-side">
                  <span className={`ga-goal-status ${g.status}`}>{g.status === "open" ? "◷" : g.status === "met" ? "✓" : "✕"} {g.status_label}</span>
                  {!g.auto && g.status === "open" && (
                    <div className="ga-goal-manual" title="Студент из файла не найден среди учеников платформы — отметьте результат вручную">
                      <input type="number" min={0} max={100} placeholder="%" value={manual[g.id] ?? ""}
                        onChange={(e) => setManual({ ...manual, [g.id]: e.target.value })} />
                      <button className="btn small" onClick={() => close(g)}>Отметить</button>
                    </div>
                  )}
                  {g.auto && g.status === "open" && <span className="muted small">проверится автоматически</span>}
                  <button className="btn small ghost danger ga-goal-del" onClick={() => remove(g)} aria-label="Удалить цель">Удалить</button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

type SrcKey = string; // "ds:<id>" | "grp:<name>" | "all"

function ComparePanel({ datasets, groups, th, horizon, thresholds }: {
  datasets: GaDataset[]; groups: Group[]; th: GaThresholds; horizon: number | null; thresholds: React.ReactNode;
}) {
  const options = [
    ...datasets.map((d) => ({ key: `ds:${d.id}`, label: `Файл · ${d.name}` })),
    { key: "all", label: "Система · все группы" },
    ...groups.map((g) => ({ key: `grp:${g.group_name}`, label: `Система · группа ${g.group_name}` })),
  ];
  const [a, setA] = useState<SrcKey>("");
  const [b, setB] = useState<SrcKey>("");
  const [res, setRes] = useState<{ a: GaAnalysis | null; b: GaAnalysis | null }>({ a: null, b: null });
  const [error, setError] = useState("");

  useEffect(() => {
    if (a || options.length < 2) return;
    const pool = options.filter((o) => o.key !== "all");
    setA((pool[0] ?? options[0]).key);
    setB((pool[1] ?? options.find((o) => o.key !== (pool[0] ?? options[0]).key) ?? options[0]).key);
  }, [options.length]);

  const toQuery = (k: SrcKey): GaQuery => k.startsWith("ds:")
    ? { source: "upload", dataset_id: Number(k.slice(3)), thresholds: th, horizon }
    : { source: "platform", group: k.startsWith("grp:") ? k.slice(4) : null, thresholds: th, horizon };

  useEffect(() => {
    if (!a || !b) return;
    setError("");
    Promise.all([api.gaAnalyse(toQuery(a)), api.gaAnalyse(toQuery(b))])
      .then(([x, y]) => setRes({ a: x, b: y })).catch((e) => setError(e.message));
  }, [a, b, th, horizon]);

  const name = (k: SrcKey) => options.find((o) => o.key === k)?.label.replace(/^(Файл|Система) · /, "") ?? "";
  const A = res.a, B = res.b;
  const ready = A && B && !A.empty && !B.empty;

  return (
    <>
      <div className="panel ga-toolbar">
        <label className="field ga-grow"><span><i className="ga-key a" />Группа A</span>
          <select value={a} onChange={(e) => setA(e.target.value)}>{options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}</select>
        </label>
        <span className="ga-vs">vs</span>
        <label className="field ga-grow"><span><i className="ga-key b" />Группа B</span>
          <select value={b} onChange={(e) => setB(e.target.value)}>{options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}</select>
        </label>
        <div className="ga-toolbar-row">{thresholds}</div>
        <p className="muted small ga-note">Работы сопоставляются по порядку: первая с первой, вторая со второй. Пороги общие для обеих групп.</p>
      </div>
      {error && <div className="notice error">{error}</div>}
      {options.length < 2 && <div className="panel muted">Для сравнения нужны два источника: загрузите ещё один файл или добавьте группы.</div>}
      {A && B && (A.empty || B.empty) && <div className="panel muted">В одном из источников нет оценок.</div>}
      {ready && <CompareBody A={A} B={B} nameA={name(a)} nameB={name(b)} />}
    </>
  );
}

function CompareBody({ A, B, nameA, nameB }: { A: GaAnalysis; B: GaAnalysis; nameA: string; nameB: string }) {
  const lastA = A.works[A.works.length - 1], lastB = B.works[B.works.length - 1];
  const rows: { label: string; a: number | null; b: number | null; unit: string; better: "up" | "down" | "none" }[] = [
    { label: "Обучающихся", a: A.all_students.length, b: B.all_students.length, unit: "", better: "none" },
    { label: "Средний результат (последняя работа)", a: lastA?.mean ?? null, b: lastB?.mean ?? null, unit: "%", better: "up" },
    { label: "Сдали последнюю работу", a: lastA?.pass_rate ?? null, b: lastB?.pass_rate ?? null, unit: "%", better: "up" },
    { label: "Изменение от первой работы", a: A.group_change?.mean.delta ?? null, b: B.group_change?.mean.delta ?? null, unit: " п.п.", better: "up" },
    { label: `Прогноз (работа № ${A.forecast.horizon} / № ${B.forecast.horizon})`, a: A.forecast.mean, b: B.forecast.mean, unit: "%", better: "up" },
    { label: "Нужна поддержка", a: A.support.length, b: B.support.length, unit: "", better: "down" },
  ];
  const n = Math.max(A.works.length, B.works.length);
  const chart = Array.from({ length: n }, (_, i) => ({
    name: `Работа ${i + 1}`, full: `${A.works[i]?.name ?? "—"} / ${B.works[i]?.name ?? "—"}`, A: A.works[i]?.mean ?? null, B: B.works[i]?.mean ?? null,
  }));
  const crits = A.criteria.filter((c) => B.criteria.includes(c));
  const fmt = (v: number | null, unit: string) => (v === null ? "—" : `${v}${unit}`);
  return (
    <div className="ga-body">
      <div className="ga-split">
        <div className="panel">
          <h3>Ключевые показатели</h3>
          <div className="ga-cmp-table">
            <div className="ga-cmp-row head">
              <span />
              <span><i className="ga-key a" />{short(nameA, 22)}</span>
              <span><i className="ga-key b" />{short(nameB, 22)}</span>
              <span>A − B</span>
            </div>
            {rows.map((r) => {
              const d = r.a !== null && r.b !== null ? Math.round((r.a - r.b) * 10) / 10 : null;
              const good = d === null || d === 0 || r.better === "none" ? "flat" : (d > 0) === (r.better === "up") ? "up" : "down";
              const dUnit = r.unit === "%" ? " п.п." : r.unit;
              return (
                <div key={r.label} className="ga-cmp-row">
                  <span className="small">{r.label}</span>
                  <b>{fmt(r.a, r.unit)}</b>
                  <b>{fmt(r.b, r.unit)}</b>
                  <span className={`ga-delta ${d === null ? "none" : good}`}>{d === null ? "—" : `${d > 0 ? "+" : ""}${d}${dUnit}`}</span>
                </div>
              );
            })}
          </div>
        </div>
        <div className="panel">
          <h3>Средний результат по работам</h3>
          <div className="muted small">процент группы; пунктир — порог сдачи {A.thresholds.pass}%</div>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={chart} margin={{ top: 14, right: 8, left: -18, bottom: 0 }} barGap={4} barCategoryGap="26%">
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="name" tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} />
              <YAxis tick={AXIS} domain={[0, 100]} tickLine={false} axisLine={false} />
              <Tooltip cursor={{ fill: "rgba(58,79,214,.06)" }} labelFormatter={fullLabel}
                formatter={(v, k): [string, string] => [v === null ? "нет оценок" : `${v}%`, k === "A" ? nameA : nameB]} />
              <ReferenceLine y={A.thresholds.pass} stroke="#cf4a45" strokeOpacity={0.55} strokeDasharray="3 4" />
              <Bar dataKey="A" fill={COLOR_A} radius={[4, 4, 0, 0]} />
              <Bar dataKey="B" fill={COLOR_B} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
          <div className="legend-inline small">
            <span><i style={{ background: COLOR_A }} />{nameA}</span>
            <span><i style={{ background: COLOR_B }} />{nameB}</span>
          </div>
        </div>
      </div>

      <div className="ga-split">
        <div className="panel">
          <h3>Уровни по работам</h3>
          <div className="muted small">высокий · средний · низкий, число обучающихся</div>
          <div className="ga-cmp-levels">
            {Array.from({ length: n }, (_, i) => (
              <div key={i} className="ga-cmp-level">
                <span className="ga-pill-n">{i + 1}</span>
                <div>
                  <div className="ga-cmp-lv"><i className="ga-key a" /><LevelBar levels={A.works[i]?.levels} /></div>
                  <div className="ga-cmp-lv"><i className="ga-key b" /><LevelBar levels={B.works[i]?.levels} /></div>
                </div>
              </div>
            ))}
          </div>
          <div className="legend-inline small">
            <span><i style={{ background: LEVEL_COLOR.high }} />Высокий</span>
            <span><i style={{ background: LEVEL_COLOR.medium }} />Средний</span>
            <span><i style={{ background: LEVEL_COLOR.low }} />Низкий</span>
          </div>
        </div>
        <div className="panel">
          <h3>Навыки в последней работе</h3>
          <div className="muted small">средний процент по критерию; линия — разрыв между группами</div>
          {crits.length === 0 ? <div className="muted small" style={{ marginTop: 12 }}>У групп нет общих критериев.</div> : (
            <div className="ga-dumbbells" style={{ marginTop: 10 }}>
              {crits.map((c) => {
                const va = lastA?.criteria[c]?.mean ?? null, vb = lastB?.criteria[c]?.mean ?? null;
                const lo = Math.min(va ?? 0, vb ?? 0), hi = Math.max(va ?? 0, vb ?? 0);
                const d = va !== null && vb !== null ? Math.round((va - vb) * 10) / 10 : null;
                return (
                  <div key={c} className="ga-db cmp">
                    <span className="ga-db-name">{c}</span>
                    <div className="ga-db-track">
                      <em style={{ left: `${A.thresholds.pass}%` }} />
                      {va !== null && vb !== null && <span className="ga-db-line" style={{ left: `${lo}%`, width: `${hi - lo}%` }} />}
                      {va !== null && <i className="ga-dot a" style={{ left: `${va}%` }} title={`${nameA}: ${va}%`} />}
                      {vb !== null && <i className="ga-dot b" style={{ left: `${vb}%` }} title={`${nameB}: ${vb}%`} />}
                    </div>
                    <span className={`ga-delta ${d === null ? "none" : d > 0 ? "up" : d < 0 ? "down" : "flat"}`}>{d === null ? "—" : `A ${d > 0 ? "+" : ""}${d} п.п.`}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

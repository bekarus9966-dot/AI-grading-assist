import { useEffect, useRef, useState } from "react";
import { api, type AnalysisQuery, type Dataset, type Mapping, type OuladMeta, type SourceKind, type SubmissionRow, type Task, type UploadPreview } from "../api";

const FR_LABEL: Record<string, string> = { Distinction: "С отличием", Pass: "Сдал", Fail: "Не сдал", Withdrawn: "Отчислился" };

export default function DataSources({ onAnalyze }: { onAnalyze: (q: AnalysisQuery) => void }) {
  const [tab, setTab] = useState<SourceKind>("platform");
  return (
    <>
      <div className="panel-head">
        <h2>Источники данных</h2>
        <div className="source-tabs">
          <button className={tab === "platform" ? "active" : ""} onClick={() => setTab("platform")}>Работы платформы</button>
          <button className={tab === "oulad" ? "active" : ""} onClick={() => setTab("oulad")}>OULAD</button>
          <button className={tab === "upload" ? "active" : ""} onClick={() => setTab("upload")}>Файлы CSV / XLSX</button>
        </div>
      </div>
      {tab === "platform" && <PlatformSource onAnalyze={onAnalyze} />}
      {tab === "oulad" && <OuladSource onAnalyze={onAnalyze} />}
      {tab === "upload" && <UploadSource onAnalyze={onAnalyze} />}
    </>
  );
}

function PlatformSource({ onAnalyze }: { onAnalyze: (q: AnalysisQuery) => void }) {
  const [rows, setRows] = useState<SubmissionRow[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskId, setTaskId] = useState(0);
  useEffect(() => { api.tasks().then(setTasks); }, []);
  useEffect(() => { api.submissions({ task_id: taskId || undefined }).then(setRows); }, [taskId]);
  return (
    <div className="panel">
      <div className="panel-head">
        <div>
          <h3>Результаты AI-проверки Python-кода</h3>
          <div className="muted small">Каждая попытка: прогон тестов в Pyodide → AI-ревью → балл. В аналитику идёт последняя попытка студента по каждому заданию.</div>
        </div>
        <div className="row">
          <select value={taskId} onChange={(e) => setTaskId(Number(e.target.value))}>
            <option value={0}>Все задания</option>
            {tasks.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
          <button className="btn primary" onClick={() => onAnalyze({ source: "platform" })}>Анализировать →</button>
        </div>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th>Дата</th><th>Студент</th><th>Группа</th><th>Задание</th><th className="num">Тесты</th><th className="num">Балл</th><th>Режим</th><th>Типичные ошибки</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="small muted">{r.created_at.slice(0, 16)}</td>
                <td>{r.student_name}</td>
                <td className="small">{r.group_name}</td>
                <td>{r.task_title}</td>
                <td className="num">{r.tests_passed}/{r.tests_total}</td>
                <td className="num"><b>{r.score.toFixed(0)}</b></td>
                <td><span className="chip gray">{r.mode}</span></td>
                <td className="small">{r.error_tags.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="muted small" style={{ marginTop: 8 }}>Показано {rows.length} попыток</div>
    </div>
  );
}

function OuladSource({ onAnalyze }: { onAnalyze: (q: AnalysisQuery) => void }) {
  const [meta, setMeta] = useState<OuladMeta | null>(null);
  const [mp, setMp] = useState("");
  const [fr, setFr] = useState<string[]>([]);
  const [types, setTypes] = useState<string[]>(["TMA", "CMA", "Exam"]);
  useEffect(() => {
    api.ouladMeta().then((m) => {
      setMeta(m);
      setFr(m.final_results);
      const first = m.module_presentations[0];
      if (first) setMp(`${first.code_module}|${first.code_presentation}`);
    });
  }, []);
  if (!meta) return <div className="panel muted">Загрузка OULAD…</div>;
  const [code_module, code_presentation] = mp ? mp.split("|") : [null, null];
  const toggle = (list: string[], v: string, set: (x: string[]) => void) => set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <div className="grid cols-2">
      <div className="panel">
        <h3>Open University Learning Analytics Dataset</h3>
        <div className={`notice ${meta.mode === "real" ? "info" : ""}`} style={{ margin: "10px 0" }}>
          {meta.mode === "real"
            ? <>Подключён реальный датасет OULAD из <span className="mono">{meta.data_dir}</span>.</>
            : <>Используется встроенный демо-срез со схемой OULAD. Чтобы подключить реальный датасет, положите файлы{" "}
              <span className="mono">{meta.required_files.join(", ")}</span> (и опционально <span className="mono">studentVle.csv</span>) в{" "}
              <span className="mono">{meta.data_dir}</span> и перезапустите бэкенд.</>}
        </div>
        <table>
          <tbody>
            <tr><td>Записей studentInfo</td><td className="num">{meta.counts.students.toLocaleString("ru")}</td></tr>
            <tr><td>Оценочных работ (assessments)</td><td className="num">{meta.counts.assessments.toLocaleString("ru")}</td></tr>
            <tr><td>Оценок (studentAssessment)</td><td className="num">{meta.counts.student_assessments.toLocaleString("ru")}</td></tr>
            <tr><td>Активность VLE (клики)</td><td className="num">{meta.vle_available ? "есть" : "нет"}</td></tr>
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h3 style={{ marginBottom: 12 }}>Срез для анализа</h3>
        <div className="grid" style={{ gap: 12 }}>
          <label className="field">Модуль и презентация (code_module · code_presentation)
            <select value={mp} onChange={(e) => setMp(e.target.value)}>
              <option value="">Все модули и презентации</option>
              {meta.module_presentations.map((m) => (
                <option key={m.code_module + m.code_presentation} value={`${m.code_module}|${m.code_presentation}`}>
                  {m.code_module} · {m.code_presentation}
                </option>
              ))}
            </select>
          </label>
          <div className="field">Итог курса (final_result)
            <div className="checklist">
              {meta.final_results.map((f) => (
                <label key={f}><input type="checkbox" checked={fr.includes(f)} onChange={() => toggle(fr, f, setFr)} />{FR_LABEL[f] ?? f} ({f})</label>
              ))}
            </div>
          </div>
          <div className="field">Тип работ (assessment_type)
            <div className="checklist">
              {["TMA", "CMA", "Exam"].map((t) => (
                <label key={t}><input type="checkbox" checked={types.includes(t)} onChange={() => toggle(types, t, setTypes)} />{t}</label>
              ))}
            </div>
          </div>
          <div>
            <button className="btn primary" disabled={!fr.length || !types.length}
              onClick={() => onAnalyze({ source: "oulad", oulad: { code_module, code_presentation, final_result: fr, assessment_types: types } })}>
              Анализировать срез →
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function UploadSource({ onAnalyze }: { onAnalyze: (q: AnalysisQuery) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<UploadPreview | null>(null);
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [msg, setMsg] = useState("");
  const input = useRef<HTMLInputElement>(null);

  const reload = () => api.datasets().then(setDatasets);
  useEffect(() => { reload(); }, []);

  const pick = async (f: File) => {
    setFile(f);
    setError("");
    setMsg("");
    setPreview(null);
    try {
      const p = await api.uploadPreview(f);
      setPreview(p);
      setMapping(p.mapping);
      setName(f.name.replace(/\.(csv|xlsx)$/i, ""));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const commit = async () => {
    if (!file || !mapping) return;
    try {
      const r = await api.uploadCommit(file, mapping, name);
      setMsg(`Импортировано ${r.records} оценок.`);
      setPreview(null);
      setFile(null);
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const cols = preview?.columns ?? [];
  return (
    <div className="grid" style={{ gap: 16 }}>
      <div className="panel">
        <div
          className={`dropzone ${over ? "over" : ""}`}
          onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) pick(f); }}
        >
          <b>Перетащите .xlsx или .csv</b> или нажмите, чтобы выбрать файл
          <div className="muted small" style={{ marginTop: 6 }}>
            Форматы: «широкий» (строка = студент, колонки = работы) или «длинный» (студент · работа · балл). Шкалы 0–5, 0–10, 0–100 распознаются автоматически.
          </div>
          <input ref={input} type="file" accept=".csv,.xlsx" hidden onChange={(e) => e.target.files?.[0] && pick(e.target.files[0])} />
        </div>
        {error && <div className="notice error" style={{ marginTop: 12 }}>{error}</div>}
        {msg && <div className="notice info" style={{ marginTop: 12 }}>{msg}</div>}
      </div>

      {preview && mapping && (
        <div className="panel">
          <div className="panel-head">
            <h3>Предпросмотр: {preview.filename} <span className="muted small">({preview.total_rows} строк)</span></h3>
          </div>
          <div className="row" style={{ gap: 16, alignItems: "flex-end", marginBottom: 12 }}>
            <label className="field">Формат
              <select value={mapping.format} onChange={(e) => setMapping({ ...mapping, format: e.target.value as Mapping["format"] })}>
                <option value="wide">Широкий</option>
                <option value="long">Длинный</option>
              </select>
            </label>
            <label className="field">Колонка студента
              <select value={mapping.student_col} onChange={(e) => setMapping({ ...mapping, student_col: e.target.value })}>
                {cols.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
            {mapping.format === "long" && (
              <>
                <label className="field">Колонка работы
                  <select value={mapping.assessment_col ?? ""} onChange={(e) => setMapping({ ...mapping, assessment_col: e.target.value })}>
                    <option value="" />
                    {cols.map((c) => <option key={c}>{c}</option>)}
                  </select>
                </label>
                <label className="field">Колонка балла
                  <select value={mapping.score_col ?? ""} onChange={(e) => setMapping({ ...mapping, score_col: e.target.value })}>
                    <option value="" />
                    {cols.map((c) => <option key={c}>{c}</option>)}
                  </select>
                </label>
              </>
            )}
            <label className="field">Шкала
              <select value={mapping.scale_max ?? 0} onChange={(e) => setMapping({ ...mapping, scale_max: Number(e.target.value) || undefined })}>
                <option value={0}>авто</option>
                <option value={5}>0–5</option>
                <option value={10}>0–10</option>
                <option value={100}>0–100</option>
              </select>
            </label>
            <label className="field">Название датасета
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <button className="btn primary" onClick={commit}>Импортировать</button>
          </div>
          {mapping.format === "wide" && (
            <div className="field" style={{ marginBottom: 12 }}>Колонки с баллами (оценочные работы)
              <div className="checklist">
                {cols.filter((c) => c !== mapping.student_col).map((c) => (
                  <label key={c}>
                    <input type="checkbox" checked={mapping.score_cols.includes(c)}
                      onChange={() => setMapping({ ...mapping, score_cols: mapping.score_cols.includes(c) ? mapping.score_cols.filter((x) => x !== c) : [...mapping.score_cols, c] })} />
                    {c}
                  </label>
                ))}
              </div>
            </div>
          )}
          <div className="row small" style={{ marginBottom: 8 }}>
            <span className="chip">{preview.stats.students} студентов</span>
            <span className="chip">{preview.stats.assessments} работ</span>
            <span className="chip">{preview.stats.records} оценок</span>
            <span className="muted">(статистика по автоопределённому маппингу)</span>
          </div>
          {preview.errors.map((e, i) => <div key={i} className="notice error small" style={{ marginBottom: 4 }}>{e}</div>)}
          {preview.warnings.slice(0, 6).map((w, i) => <div key={i} className="notice small" style={{ marginBottom: 4 }}>{w}</div>)}
          <div className="table-scroll" style={{ marginTop: 8 }}>
            <table>
              <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>{preview.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className="small">{v}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </div>
      )}

      <div className="panel">
        <h3 style={{ marginBottom: 8 }}>Загруженные датасеты</h3>
        {datasets.length === 0 && <div className="muted small">Пока нет загруженных файлов.</div>}
        <table>
          <tbody>
            {datasets.map((d) => (
              <tr key={d.id}>
                <td><b>{d.name}</b><div className="muted small">{d.meta.filename} · {d.created_at}</div></td>
                <td className="small">{d.students} студ. · {d.assessments} работ · {d.records} оценок</td>
                <td className="num">
                  <button className="btn" onClick={() => onAnalyze({ source: "upload", dataset_id: d.id })}>Анализировать →</button>{" "}
                  <button className="btn danger" onClick={() => api.deleteDataset(d.id).then(reload)}>Удалить</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

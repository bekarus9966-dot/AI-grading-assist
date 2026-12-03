import { DEFAULT_RUBRIC, STD_LABEL, type Rubric, type StdCriterion } from "../api";

const STD: StdCriterion[] = ["correctness", "edge_cases", "quality", "style"];
export const MAX_CRITERIA = 5;

/** Mirrors the server's checks (backend/app/rubric.py) so the teacher sees problems before saving. */
export function rubricError(r: Rubric): string {
  const total = STD.reduce((s, k) => s + (r.weights[k] || 0), 0) + r.criteria.reduce((s, c) => s + (c.weight || 0), 0);
  if (Math.round(total) !== 100) return `Сумма весов должна быть 100, сейчас ${Math.round(total)}.`;
  if (!(r.weights.correctness > 0)) return "Вес корректности должен быть больше нуля.";
  const names = new Set<string>();
  for (const c of r.criteria) {
    const n = c.name.trim();
    if (n.length < 2 || n.length > 80) return "Название критерия — от 2 до 80 символов.";
    if (names.has(n.toLowerCase())) return `Критерий «${n}» повторяется.`;
    names.add(n.toLowerCase());
    if (!(c.weight >= 1 && c.weight <= 100)) return `Вес критерия «${n}» — от 1 до 100.`;
  }
  return "";
}

export default function RubricEditor({ value, onChange }: { value: Rubric; onChange: (r: Rubric) => void }) {
  const total = STD.reduce((s, k) => s + (value.weights[k] || 0), 0) + value.criteria.reduce((s, c) => s + (c.weight || 0), 0);
  const error = rubricError(value);
  const isDefault = JSON.stringify(value) === JSON.stringify(DEFAULT_RUBRIC);

  const setW = (k: StdCriterion, v: number) => onChange({ ...value, weights: { ...value.weights, [k]: v } });
  const setC = (i: number, patch: Partial<Rubric["criteria"][number]>) =>
    onChange({ ...value, criteria: value.criteria.map((c, j) => (j === i ? { ...c, ...patch } : c)) });

  return (
    <details className="rubric" open={!isDefault}>
      <summary>
        <b>Критерии оценки</b>{" "}
        <span className="muted small">
          {isDefault ? "стандартные: корректность 60, граничные 15, качество 15, стиль 10" : `своя рубрика · ${value.criteria.length} доп. критери${value.criteria.length === 1 ? "й" : "ев"}`}
        </span>
      </summary>
      <div className="muted small" style={{ margin: "6px 0 10px" }}>
        Веса в процентах, сумма — 100. Вес 0 исключает стандартный критерий. Свои критерии ИИ оценивает по описанию;
        если ИИ недоступен, оценка считается по стандартным критериям.
      </div>
      <div className="rubric-grid">
        {STD.map((k) => (
          <label key={k} className="rubric-row">
            <span>{STD_LABEL[k]}</span>
            <input type="number" min={k === "correctness" ? 1 : 0} max={100} value={value.weights[k]}
              onChange={(e) => setW(k, Number(e.target.value))} aria-label={`Вес: ${STD_LABEL[k]}`} />
          </label>
        ))}
      </div>
      {value.criteria.map((c, i) => (
        <div key={i} className="rubric-criterion">
          <input type="text" placeholder="Название, например «Рекурсия»" value={c.name} maxLength={80}
            onChange={(e) => setC(i, { name: e.target.value })} aria-label="Название критерия" />
          <input type="number" min={1} max={100} value={c.weight} onChange={(e) => setC(i, { weight: Number(e.target.value) })} aria-label="Вес критерия" />
          <button className="btn ghost" aria-label="Удалить критерий"
            onClick={() => onChange({ ...value, criteria: value.criteria.filter((_, j) => j !== i) })}>✕</button>
          <textarea rows={2} placeholder="Что проверить: «решение использует рекурсию, а не цикл»" value={c.description}
            onChange={(e) => setC(i, { description: e.target.value })} aria-label="Описание критерия" />
        </div>
      ))}
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn small" disabled={value.criteria.length >= MAX_CRITERIA}
          onClick={() => onChange({ ...value, criteria: [...value.criteria, { name: "", description: "", weight: 10 }] })}>
          + Свой критерий
        </button>
        {!isDefault && <button className="btn small ghost" onClick={() => onChange(structuredClone(DEFAULT_RUBRIC))}>Сбросить к стандартным</button>}
        <span className={`small ${Math.round(total) === 100 ? "muted" : "fail"}`}>Сумма: <b>{Math.round(total)}</b> / 100</span>
      </div>
      {error && Math.round(total) === 100 && <div className="small fail" style={{ marginTop: 4 }}>{error}</div>}
    </details>
  );
}

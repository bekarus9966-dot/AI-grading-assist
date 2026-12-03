import type { Review } from "../api";

const CRITERIA: { key: keyof Review; label: string; weight: string }[] = [
  { key: "correctness", label: "Корректность", weight: "60%" },
  { key: "edge_cases", label: "Граничные случаи", weight: "15%" },
  { key: "quality", label: "Качество кода", weight: "15%" },
  { key: "style", label: "Стиль / PEP 8", weight: "10%" },
];

const color = (v: number) => (v >= 70 ? "var(--high)" : v >= 40 ? "var(--medium)" : "var(--low)");

export default function ReviewCard({ review, busy }: { review: Review | null; busy: boolean }) {
  if (busy) return <div className="panel"><h3>AI-ревью</h3><p className="muted">Анализ кода…</p></div>;
  if (!review)
    return (
      <div className="panel">
        <h3>AI-ревью</h3>
        <p className="muted small">
          Нажмите «Проверить ИИ и сохранить»: код прогоняется по тестам, затем ИИ разбирает логику, граничные случаи и стиль,
          выставляет балл и сохраняет результат в систему оценивания.
        </p>
      </div>
    );
  return (
    <div className="panel">
      <div className="panel-head">
        <h3>AI-ревью</h3>
        <span className="chip gray" title={review.fallback_reason}>
          {review.mode === "llm" ? `LLM · ${review.model ?? ""}` : "эвристический анализ"}
        </span>
      </div>
      <div className="score-ring">
        <b style={{ color: color(review.score) }}>{review.score.toFixed(0)}</b>
        <span className="muted">/ 100</span>
      </div>
      <div className="bars" style={{ margin: "12px 0" }}>
        {CRITERIA.map((c) => {
          const v = review[c.key] as number;
          return (
            <div className="bar" key={c.key}>
              <span>{c.label} <span className="muted">{c.weight}</span></span>
              <div className="track"><div className="fill" style={{ width: `${v}%`, background: color(v) }} /></div>
              <span className="num">{v.toFixed(0)}</span>
            </div>
          );
        })}
      </div>
      <p>{review.summary}</p>
      {review.fallback_reason && <div className="notice small">LLM недоступен, применён эвристический анализ: {review.fallback_reason}</div>}
      {review.issues.length > 0 && <h4 style={{ marginTop: 12 }}>Замечания ({review.issues.length})</h4>}
      {review.issues.map((i, k) => (
        <div key={k} className={`issue ${i.severity}`}>
          <div className="small muted">
            {i.line ? `строка ${i.line} · ` : ""}{i.label ?? i.tag}
          </div>
          {i.message}
        </div>
      ))}
    </div>
  );
}

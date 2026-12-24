import { DEFAULT_RUBRIC, STD_LABEL, type FallbackKind, type Review, type StdCriterion } from "../api";

/** What the student waits for after «Проверить»: tests in the browser → saving on the server → AI review. */
export type ReviewPhase = "" | "tests" | "saving" | "pending";

const color = (v: number) => (v >= 70 ? "var(--high)" : v >= 40 ? "var(--medium)" : "var(--low)");

const FALLBACK_TEXT: Record<FallbackKind, string> = {
  busy: "ИИ-сервис сейчас перегружен.",
  quota: "Лимит запросов к ИИ временно исчерпан.",
  timeout: "ИИ не успел ответить.",
  region: "ИИ-сервис недоступен с сервера.",
  other: "ИИ временно недоступен.",
};

const STD: StdCriterion[] = ["correctness", "edge_cases", "quality", "style"];

function Steps({ phase, testsLine, slow }: { phase: ReviewPhase; testsLine?: string; slow?: boolean }) {
  const order: ReviewPhase[] = ["tests", "saving", "pending"];
  const at = order.indexOf(phase);
  const steps = [
    { label: "Тесты в браузере", detail: at > 0 ? testsLine : undefined },
    { label: "Сохранение", detail: phase === "saving" && slow ? "сервер просыпается, это до минуты" : undefined },
    { label: "Разбор ИИ", detail: phase === "pending" ? "обычно 5–20 секунд" : undefined },
  ];
  return (
    <ol className="steps" aria-label="Ход проверки">
      {steps.map((s, i) => {
        const state = i < at ? "done" : i === at ? "active" : "todo";
        return (
          <li key={s.label} className={state} aria-current={state === "active" ? "step" : undefined}>
            <span className="mark" aria-hidden>{state === "done" ? "✓" : i + 1}</span>
            <span>{s.label}{s.detail && <span className="muted small"> · {s.detail}</span>}</span>
          </li>
        );
      })}
    </ol>
  );
}

export default function ReviewCard({ review, phase, slow, testsLine, isTeacher, onRetry, retrying, cached }: {
  review: Review | null; phase: ReviewPhase; slow?: boolean; testsLine?: string; isTeacher: boolean;
  onRetry?: () => void; retrying?: boolean; cached?: boolean;
}) {
  if (!review) {
    return (
      <div className="panel">
        <h3>AI-ревью</h3>
        {phase ? <Steps phase={phase} slow={slow} testsLine={testsLine} /> : (
          <p className="muted small">
            Нажмите «Проверить и сохранить»: код пройдёт тесты, сразу появится предварительная оценка, а ИИ допишет
            разбор логики, граничных случаев и стиля.
          </p>
        )}
      </div>
    );
  }

  const weights = review.weights && Object.keys(review.weights).length ? review.weights
    : Object.fromEntries(STD.map((k) => [k, DEFAULT_RUBRIC.weights[k]]));
  const pending = phase === "pending";
  const failed = review.mode === "heuristic" && !!review.fallback_kind && !pending;

  return (
    <div className="panel" aria-busy={pending}>
      <div className="panel-head">
        <h3>AI-ревью</h3>
        <span className="chip gray">
          {pending ? "предварительно" : review.mode === "llm" ? `ИИ · ${review.model ?? ""}` : review.mode === "demo" ? "демо-данные" : "автоматическая проверка"}
          {cached && " · из кэша"}
        </span>
      </div>
      {pending && <Steps phase={phase} testsLine={testsLine} />}
      <div className={`score-ring ${pending ? "provisional" : ""}`}>
        <b style={{ color: color(review.score) }}>{review.score.toFixed(0)}</b>
        <span className="muted">/ 100</span>
      </div>
      {pending && (
        <div className="notice info small">
          Предварительная оценка по тестам и анализу кода. Она уже сохранена; когда ИИ закончит разбор, оценка и замечания обновятся.
        </div>
      )}
      <div className="bars" style={{ margin: "12px 0" }}>
        {STD.filter((k) => (weights[k] ?? 0) > 0).map((k) => (
          <Bar key={k} label={STD_LABEL[k]} weight={weights[k]} value={review[k]} />
        ))}
        {review.criteria?.map((c) => (
          <Bar key={c.name} label={c.name} weight={weights[`criterion:${c.name}`]} value={c.score} note={c.comment} />
        ))}
      </div>
      <p>{review.summary}</p>
      {failed && (
        <div className="notice small">
          <b>{FALLBACK_TEXT[review.fallback_kind!]}</b> Оценка выставлена автоматической проверкой (тесты и анализ кода) и
          уже засчитана. {onRetry && "Можно запросить разбор ИИ ещё раз — попытка не тратится."}
          {onRetry && (
            <div style={{ marginTop: 8 }}>
              <button className="btn small" disabled={retrying} onClick={onRetry}>{retrying ? "Запрос…" : "Повторить разбор ИИ"}</button>
            </div>
          )}
          {isTeacher && review.fallback_reason && (
            <details style={{ marginTop: 6 }}>
              <summary className="muted small">Техническая причина (видна только преподавателю)</summary>
              <div className="mono small" style={{ wordBreak: "break-word" }}>{review.fallback_reason}</div>
            </details>
          )}
        </div>
      )}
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

function Bar({ label, weight, value, note }: { label: string; weight?: number; value: number; note?: string }) {
  return (
    <div className="bar" title={note}>
      <span>{label} {weight !== undefined && <span className="muted">{Math.round(weight)}%</span>}</span>
      <div className="track"><div className="fill" style={{ width: `${value}%`, background: color(value) }} /></div>
      <span className="num">{value.toFixed(0)}</span>
      {note && <span className="bar-note muted small">{note}</span>}
    </div>
  );
}

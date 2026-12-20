import { useCallback, useEffect, useState } from "react";
import { api, fmtDate, type Attention, type AttentionItem, type Group } from "../api";
import SubmissionViewer from "../components/SubmissionViewer";

type Kind = AttentionItem["kind"];

const KINDS: { kind: Kind; label: string; icon: string; hint: string }[] = [
  { kind: "question", label: "Вопросы студентов", icon: "💬", hint: "Комментарии студентов к решениям без ответа преподавателя" },
  { kind: "no_ai", label: "Без разбора ИИ", icon: "⚠", hint: "ИИ не ответил — оценка выставлена автоматической проверкой" },
  { kind: "low", label: "Низкий балл", icon: "↓", hint: "Последняя попытка ниже порога за 14 дней" },
  { kind: "support", label: "Нужна поддержка", icon: "◎", hint: "AI-GradeAnalytics: сработало правило R1/R2 или прогноз ниже порога" },
  { kind: "goal", label: "Цели проверены", icon: "◇", hint: "Результат задания, назначенного из рекомендации ИИ" },
  { kind: "similar", label: "Похожие решения", icon: "≈", hint: "Почти одинаковый код у разных студентов" },
  { kind: "deadline", label: "Скоро дедлайн", icon: "⏰", hint: "В ближайшие 72 часа, решения сдали не все" },
  { kind: "missed", label: "Пропущенные дедлайны", icon: "✕", hint: "Дедлайн прошёл за последние 14 дней, решения нет" },
];

/** Teacher's start page: everything that needs a look, newest first. */
export default function Overview({ onOpen }: { onOpen?: (page: "gradebook" | "tasks" | "grades") => void }) {
  const [groups, setGroups] = useState<Group[]>([]);
  const [group, setGroup] = useState("");
  const [data, setData] = useState<Attention | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<Kind | "">("");
  const [viewing, setViewing] = useState<number | null>(null);
  const [retrying, setRetrying] = useState<number | null>(null);

  const load = useCallback(() => {
    setError("");
    api.attention(group || undefined).then(setData).catch((e) => setError((e as Error).message));
  }, [group]);

  useEffect(() => { api.groups().then(setGroups).catch(() => {}); }, []);
  useEffect(load, [load]);

  const retry = async (id: number) => {
    setRetrying(id);
    try {
      await api.retryReview(id);
      setTimeout(load, 8000);
    } catch (e) {
      setError(`Не удалось запросить разбор: ${(e as Error).message}`);
    } finally {
      setRetrying(null);
    }
  };

  const items = (data?.items ?? []).filter((i) => !filter || i.kind === filter);
  const total = data?.items.length ?? 0;

  return (
    <div className="overview">
      <div className="panel">
        <div className="panel-head">
          <div>
            <h2>Требует внимания</h2>
            <div className="muted small">Вопросы, сбои проверки, отстающие студенты и дедлайны — в одном месте.</div>
          </div>
          <div className="row">
            <select value={group} onChange={(e) => setGroup(e.target.value)} aria-label="Группа">
              <option value="">Все группы</option>
              {groups.map((g) => <option key={g.group_name} value={g.group_name}>{g.group_name}</option>)}
            </select>
            <button className="btn small" onClick={load}>Обновить</button>
          </div>
        </div>
        {error && <div className="notice error">{error}</div>}
        {!data && !error && <div className="muted">Загрузка…</div>}
        {data && (
          <div className="att-kinds" role="group" aria-label="Фильтр по типу">
            <button className={`att-kind ${filter === "" ? "active" : ""}`} onClick={() => setFilter("")}>
              <b>{total}</b><span>Всё</span>
            </button>
            {KINDS.map((k) => (
              <button key={k.kind} title={k.hint} className={`att-kind ${k.kind} ${filter === k.kind ? "active" : ""}`}
                disabled={!data.counts[k.kind]} onClick={() => setFilter(filter === k.kind ? "" : k.kind)}>
                <b>{data.counts[k.kind] ?? 0}</b><span>{k.icon} {k.label}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {data && total === 0 && (
        <div className="panel empty-state">
          <h3>Всё спокойно ✓</h3>
          <p className="muted">Нет вопросов без ответа, сбоев проверки, низких баллов и горящих дедлайнов.</p>
        </div>
      )}

      {items.length > 0 && (
        <div className="panel att-list">
          {items.map((it, k) => (
            <Item key={k} it={it} lowThreshold={data!.thresholds.low}
              onView={setViewing} onRetry={retry} retrying={retrying} onOpen={onOpen} />
          ))}
        </div>
      )}

      {viewing !== null && <SubmissionViewer submissionId={viewing} isTeacher onClose={() => { setViewing(null); load(); }} />}
    </div>
  );
}

function Item({ it, lowThreshold, onView, onRetry, retrying, onOpen }: {
  it: AttentionItem; lowThreshold: number; onView: (id: number) => void; onRetry: (id: number) => void;
  retrying: number | null; onOpen?: (page: "gradebook" | "tasks" | "grades") => void;
}) {
  const meta = KINDS.find((k) => k.kind === it.kind)!;
  let title: React.ReactNode;
  let body: React.ReactNode = null;
  let actions: React.ReactNode = null;

  switch (it.kind) {
    case "question":
      title = <>{it.student.name} <span className="muted">({it.student.group_name})</span> · {it.task.title}</>;
      body = <div className="quote">{it.line ? <span className="muted small">строка {it.line}: </span> : null}{it.text}</div>;
      actions = <button className="btn small primary" onClick={() => onView(it.submission_id)}>Ответить</button>;
      break;
    case "no_ai":
      title = <>{it.student.name} <span className="muted">({it.student.group_name})</span> · {it.task.title}</>;
      body = <span className="muted small">Автоматическая оценка {it.score.toFixed(0)} — ИИ не ответил.</span>;
      actions = (
        <>
          <button className="btn small" disabled={retrying === it.submission_id} onClick={() => onRetry(it.submission_id)}>
            {retrying === it.submission_id ? "Запрос…" : "Повторить разбор ИИ"}
          </button>
          <button className="btn small ghost" onClick={() => onView(it.submission_id)}>Открыть</button>
        </>
      );
      break;
    case "low":
      title = <>{it.student.name} <span className="muted">({it.student.group_name})</span> · {it.task.title}</>;
      body = (
        <span className="small">
          Балл <b className="fail">{it.score.toFixed(0)}</b> <span className="muted">(порог {lowThreshold})</span>
          {" · "}попыток {it.attempts}{it.max_attempts ? ` из ${it.max_attempts}` : ""}
        </span>
      );
      actions = <button className="btn small" onClick={() => onView(it.submission_id)}>Открыть решение</button>;
      break;
    case "similar":
      title = <>{it.task.title} · сходство {(it.similarity * 100).toFixed(0)}%</>;
      body = <span className="small">{it.students.map((s) => `${s.name} (${s.group_name})`).join(" и ")}</span>;
      actions = it.submission_ids.map((id, i) => (
        <button key={id} className="btn small ghost" onClick={() => onView(id)}>Решение {i + 1}</button>
      ));
      break;
    case "support": {
      const f = it.forecast;
      title = <>{it.student.name} <span className="muted">({it.student.group_name})</span></>;
      body = (
        <div className="att-support">
          {it.rules.map((r, i) => <div key={i} className="small"><span className={`ga-rule-tag ${r.rule}`}>{r.rule}</span> {r.text}</div>)}
          {f && (
            <div className="small">
              <span className={`ga-rule-tag ${f.risk ? "R2" : "ok"}`}>прогноз</span>{" "}
              к заданию № {f.horizon}: <b className={f.risk ? "fail" : ""}>{f.value}%</b>
              {f.slope !== null && <span className="muted"> · {f.slope > 0 ? "+" : ""}{f.slope} п.п. за задание</span>}
            </div>
          )}
        </div>
      );
      actions = onOpen && <button className="btn small" onClick={() => onOpen("grades")}>В GradeAnalytics</button>;
      break;
    }
    case "goal":
      title = <>{it.student.name} <span className="muted">({it.student.group_name})</span> · {it.task.title}</>;
      body = (
        <span className="small">
          «{it.criterion}»: {it.baseline !== null && <>было {it.baseline}% → </>}стало <b className={it.status === "met" ? "pass" : "fail"}>{it.result}%</b>
          {" "}при цели {it.target}% — <b>{it.status === "met" ? "цель достигнута" : "цель пока не достигнута"}</b>
        </span>
      );
      actions = it.submission_id && <button className="btn small ghost" onClick={() => onView(it.submission_id!)}>Открыть решение</button>;
      break;
    case "deadline":
    case "missed":
      title = <>{it.task.title} · {it.kind === "deadline" ? "дедлайн" : "был"} {fmtDate(it.deadline)}</>;
      body = (
        <span className="small">
          Без решения: <b>{it.count}</b> из {it.assigned}
          {it.names.length > 0 && <span className="muted"> — {it.names.join(", ")}{it.count > it.names.length ? " …" : ""}</span>}
        </span>
      );
      actions = onOpen && <button className="btn small ghost" onClick={() => onOpen("gradebook")}>В журнал</button>;
      break;
  }

  return (
    <div className={`att-item ${it.kind}`}>
      <span className="att-icon" aria-hidden title={meta.label}>{meta.icon}</span>
      <div className="att-main">
        <div className="small muted">{meta.label} · {fmtDate(it.at)}</div>
        <div className="att-title">{title}</div>
        {body}
      </div>
      <div className="att-actions">{actions}</div>
    </div>
  );
}

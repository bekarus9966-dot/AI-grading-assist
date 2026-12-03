import { Fragment, useEffect, useMemo, useState } from "react";
import { api, fmtDate, type CodeComment, type SubmissionDetail } from "../api";
import { diffLines, diffStats } from "../lib/diff";

/**
 * One attempt: the code with line numbers, comments on lines (teacher ↔ student) and the changes since the previous
 * attempt. Click a line number to comment on that line.
 */
export default function SubmissionViewer({ submissionId, isTeacher, onClose, onChanged }: {
  submissionId: number; isTeacher: boolean; onClose: () => void; onChanged?: () => void;
}) {
  const [data, setData] = useState<SubmissionDetail | null>(null);
  const [comments, setComments] = useState<CodeComment[]>([]);
  const [tab, setTab] = useState<"code" | "diff">("code");
  const [lineFor, setLineFor] = useState<number | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    Promise.all([api.submission(submissionId), api.comments(submissionId)])
      .then(([d, c]) => { if (live) { setData(d); setComments(c); } })
      .catch((e) => live && setError((e as Error).message));
    return () => { live = false; };
  }, [submissionId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const diff = useMemo(() => (data?.previous ? diffLines(data.previous.code, data.submission.code) : null), [data]);
  const byLine = useMemo(() => {
    const m = new Map<number | null, CodeComment[]>();
    for (const c of comments) m.set(c.line, [...(m.get(c.line) ?? []), c]);
    return m;
  }, [comments]);
  const issuesByLine = useMemo(() => {
    const m = new Map<number, { severity: string; message: string }[]>();
    for (const i of data?.review?.issues ?? []) if (i.line) m.set(i.line, [...(m.get(i.line) ?? []), i]);
    return m;
  }, [data]);

  const add = async (line: number | null, text: string) => {
    const c = await api.addComment(submissionId, { line, text });
    setComments((cs) => [...cs, c]);
    setLineFor(null);
    onChanged?.();
  };
  const remove = async (c: CodeComment) => {
    if (!confirm("Удалить комментарий?")) return;
    await api.deleteComment(c.id);
    setComments((cs) => cs.filter((x) => x.id !== c.id));
    onChanged?.();
  };
  const canDelete = (c: CodeComment) => isTeacher || c.author_role === "student";

  const lines = data?.submission.code.replace(/\r\n/g, "\n").split("\n") ?? [];
  const prevScore = data?.previous?.score;
  const score = data?.review?.score;
  const delta = score !== undefined && prevScore !== null && prevScore !== undefined ? score - prevScore : null;
  const stats = diff ? diffStats(diff) : null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal viewer" role="dialog" aria-modal="true" aria-label="Решение" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <div>
            <h3>{data ? `${data.task.title} · попытка ${data.number}` : "Решение"}</h3>
            {data && (
              <div className="muted small">
                {isTeacher && <>{data.student.name} · {data.student.group_name} · </>}
                {fmtDate(data.submission.created_at)} · тесты {data.submission.tests_passed}/{data.submission.tests_total}
                {score !== undefined && <> · балл <b>{score.toFixed(0)}</b></>}
                {delta !== null && <span className={delta > 0 ? "pass" : delta < 0 ? "fail" : "muted"}> ({delta > 0 ? "+" : ""}{delta.toFixed(0)} к прошлой)</span>}
              </div>
            )}
          </div>
          <button className="btn ghost" onClick={onClose} aria-label="Закрыть">✕</button>
        </div>
        {error && <div className="notice error">{error}</div>}
        {!data && !error && <div className="muted">Загрузка…</div>}
        {data && (
          <>
            {data.previous && (
              <div className="source-tabs" style={{ marginBottom: 10 }}>
                <button className={tab === "code" ? "active" : ""} onClick={() => setTab("code")}>Код и комментарии</button>
                <button className={tab === "diff" ? "active" : ""} onClick={() => setTab("diff")}>
                  Изменения <span className="small">+{stats!.added} −{stats!.removed}</span>
                </button>
              </div>
            )}
            {tab === "code" ? (
              <>
                <div className="muted small" style={{ marginBottom: 6 }}>Нажмите на номер строки, чтобы оставить комментарий к ней.</div>
                <div className="code-lines" role="table" aria-label="Код решения">
                  {lines.map((text, i) => {
                    const n = i + 1;
                    const issues = issuesByLine.get(n);
                    return (
                      <Fragment key={n}>
                        <div className={`cl ${issues ? `has-issue ${issues[0].severity}` : ""}`} role="row"
                          title={issues?.map((x) => x.message).join("\n")}>
                          <button className="ln" onClick={() => setLineFor(lineFor === n ? null : n)}
                            aria-label={`Комментарий к строке ${n}`}>{n}</button>
                          <code>{text || " "}</code>
                        </div>
                        {byLine.get(n)?.map((c) => <Comment key={c.id} c={c} onDelete={canDelete(c) ? () => remove(c) : undefined} />)}
                        {lineFor === n && <CommentForm label={`Комментарий к строке ${n}`} onSend={(t) => add(n, t)} onCancel={() => setLineFor(null)} autoFocus />}
                      </Fragment>
                    );
                  })}
                </div>
                <h4 style={{ marginTop: 14 }}>Общие комментарии</h4>
                {(byLine.get(null) ?? []).length === 0 && <div className="muted small">Пока нет.</div>}
                {byLine.get(null)?.map((c) => <Comment key={c.id} c={c} onDelete={canDelete(c) ? () => remove(c) : undefined} />)}
                <CommentForm label={isTeacher ? "Комментарий к решению" : "Вопрос преподавателю"} onSend={(t) => add(null, t)} />
              </>
            ) : (
              <>
                <div className="muted small" style={{ marginBottom: 6 }}>
                  Попытка {data.number - 1} ({fmtDate(data.previous!.created_at)}, балл {data.previous!.score?.toFixed(0) ?? "—"}) → попытка {data.number}
                </div>
                <div className="code-lines diff" role="table" aria-label="Изменения">
                  {diff!.map((l, k) => (
                    <div key={k} className={`cl ${l.type}`} role="row">
                      <span className="ln">{l.a ?? ""}</span>
                      <span className="ln">{l.b ?? ""}</span>
                      <code><span className="sign" aria-hidden>{l.type === "add" ? "+" : l.type === "del" ? "−" : " "}</span>{l.text || " "}</code>
                    </div>
                  ))}
                </div>
                {stats!.added + stats!.removed === 0 && <div className="notice info small" style={{ marginTop: 8 }}>Код не менялся.</div>}
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Comment({ c, onDelete }: { c: CodeComment; onDelete?: () => void }) {
  return (
    <div className={`comment ${c.author_role}`}>
      <div className="small">
        <b>{c.author_name}</b> <span className="muted">· {c.author_role === "teacher" ? "преподаватель" : "студент"} · {fmtDate(c.created_at)}</span>
        {onDelete && <button className="link muted small" style={{ marginLeft: 8 }} onClick={onDelete}>удалить</button>}
      </div>
      <div style={{ whiteSpace: "pre-wrap" }}>{c.text}</div>
    </div>
  );
}

function CommentForm({ label, onSend, onCancel, autoFocus }: {
  label: string; onSend: (text: string) => Promise<void>; onCancel?: () => void; autoFocus?: boolean;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const send = async () => {
    if (!text.trim()) return;
    setBusy(true);
    setError("");
    try {
      await onSend(text.trim());
      setText("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="comment-form">
      <textarea rows={2} value={text} aria-label={label} placeholder={label} autoFocus={autoFocus}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send(); }} />
      {error && <div className="notice error small">{error}</div>}
      <div className="row">
        <button className="btn small primary" disabled={busy || !text.trim()} onClick={send}>{busy ? "Отправка…" : "Отправить"}</button>
        {onCancel && <button className="btn small ghost" onClick={onCancel}>Отмена</button>}
        <span className="muted small">Ctrl+Enter — отправить</span>
      </div>
    </div>
  );
}

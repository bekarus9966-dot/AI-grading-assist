import { useState } from "react";
import { api, type RosterResult, type RosterRow } from "../api";

const ACTION: Record<RosterRow["action"], { text: string; cls: string }> = {
  create: { text: "добавить", cls: "high" },
  update: { text: "обновить", cls: "medium" },
  same: { text: "без изменений", cls: "gray" },
  error: { text: "ошибка", cls: "low" },
};

/** Two steps: check the file (nothing is written), then import. */
export default function ImportStudents({ defaultGroup, onClose, onDone }: {
  defaultGroup: string; onClose: () => void; onDone: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [group, setGroup] = useState(defaultGroup);
  const [res, setRes] = useState<RosterResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const send = async (commit: boolean) => {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const r = await api.importStudents(file, group.trim(), commit);
      setRes(r);
      if (commit) onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const changes = res ? res.counts.create + res.counts.update : 0;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal import-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Импорт студентов">
        <div className="panel-head">
          <h3>Импорт студентов</h3>
          <button className="btn ghost" onClick={onClose} aria-label="Закрыть">✕</button>
        </div>
        <p className="muted small" style={{ marginTop: 0 }}>
          Файл .xlsx или .csv: столбцы «ФИО» (или «Фамилия», «Имя», «Отчество»), «Email», «Группа». Email нужен, чтобы
          при регистрации с этим адресом студент сразу попал в свою запись и группу. Существующие студенты
          находятся по email или по ФИО в группе и обновляются, а не дублируются.
        </p>
        <div className="fields">
          <label className="field wide">Файл
            <input type="file" accept=".xlsx,.csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setRes(null); }} />
          </label>
          <label className="field">Группа по умолчанию
            <input type="text" value={group} placeholder="для строк без группы" onChange={(e) => { setGroup(e.target.value); setRes(null); }} />
          </label>
        </div>
        {error && <div className="notice error" style={{ marginTop: 8 }}>{error}</div>}

        {res && (
          <>
            <div className={`notice ${res.committed ? "info" : ""}`} style={{ marginTop: 10 }}>
              {res.committed ? "Готово: " : "Проверка: "}
              {res.committed ? "добавлено" : "будет добавлено"} {res.counts.create}, {res.committed ? "обновлено" : "будет обновлено"} {res.counts.update},
              без изменений {res.counts.same}, с ошибками {res.counts.error}.
            </div>
            <div className="table-scroll" style={{ maxHeight: 300, marginTop: 8 }}>
              <table>
                <thead><tr><th className="num">Стр.</th><th>ФИО</th><th>Email</th><th>Группа</th><th>Действие</th></tr></thead>
                <tbody>
                  {res.rows.map((r) => (
                    <tr key={r.row}>
                      <td className="num muted">{r.row}</td>
                      <td>{r.name || <span className="muted">—</span>}</td>
                      <td className="small">{r.email ?? <span className="muted">—</span>}</td>
                      <td className="small">{r.group_name || <span className="muted">—</span>}</td>
                      <td className="small">
                        <span className={`chip ${ACTION[r.action].cls}`}>{ACTION[r.action].text}</span>
                        {r.error && <div className="fail">{r.error}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
          {res?.committed ? (
            <button className="btn primary" onClick={onClose}>Закрыть</button>
          ) : res ? (
            <>
              <button className="btn" disabled={busy} onClick={() => send(false)}>Проверить снова</button>
              <button className="btn primary" disabled={busy || changes === 0} onClick={() => send(true)}>
                {busy ? "Импорт…" : `Импортировать (${changes})`}
              </button>
            </>
          ) : (
            <button className="btn primary" disabled={!file || busy} onClick={() => send(false)}>{busy ? "Проверка…" : "Проверить файл"}</button>
          )}
        </div>
      </div>
    </div>
  );
}

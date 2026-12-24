import { useEffect, useState } from "react";
import { api, type DemoStudent } from "../api";

/** Fills empty gradebook cells with made-up attempts for the picked students, and removes them. */
export default function DemoGrades({ group, onClose, onDone }: { group: string; onClose: () => void; onDone: () => void }) {
  const [students, setStudents] = useState<DemoStudent[] | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.demoGrades(group || undefined).then((list) => {
      setStudents(list);
      setPicked(new Set(list.filter((s) => !s.linked && s.empty > 0).map((s) => s.id)));
    }).catch((e) => setError(e.message));
  }, [group]);

  const act = async (job: () => Promise<string>) => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      setMessage(await job());
      onDone();
      setStudents(await api.demoGrades(group || undefined));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const toggle = (id: number) => setPicked((p) => {
    const next = new Set(p);
    if (!next.delete(id)) next.add(id);
    return next;
  });

  const cells = (students ?? []).filter((s) => picked.has(s.id)).reduce((n, s) => n + s.empty, 0);
  const demo = (students ?? []).reduce((n, s) => n + s.demo, 0);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Демо-данные">
        <div className="panel-head">
          <h3>Демо-данные{group && ` · ${group}`}</h3>
          <button className="btn ghost" onClick={onClose} aria-label="Закрыть">✕</button>
        </div>
        <p className="muted small" style={{ marginTop: 0 }}>
          Для пустых ячеек отмеченных студентов создаются вымышленные попытки за последние 8 недель: тесты, баллы
          по критериям, замечания. По ним строятся все страницы аналитики. Настоящие результаты не меняются, письма
          не отправляются. Снимите отметку с настоящих студентов: они увидят эти данные в своём прогрессе.
        </p>
        {!students && !error && <div className="muted">Загрузка…</div>}
        {students && (
          <div className="table-scroll" style={{ maxHeight: 300 }}>
            <table>
              <thead><tr><th>Студент</th><th className="num">Пусто</th><th className="num">Демо</th></tr></thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <label>
                        <input type="checkbox" checked={picked.has(s.id)} disabled={busy} onChange={() => toggle(s.id)} /> {s.name}
                      </label>
                      <div className="muted small">{s.group_name}{s.linked && " · есть email или аккаунт"}</div>
                    </td>
                    <td className="num">{s.empty}</td>
                    <td className="num">{s.demo}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {error && <div className="notice error small" style={{ marginTop: 8 }}>{error}</div>}
        {message && <div className="notice info small" style={{ marginTop: 8 }}>{message}</div>}
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn primary" disabled={busy || cells === 0}
            onClick={() => act(async () => `Заполнено ячеек: ${(await api.fillDemoGrades([...picked])).filled}.`)}>
            {busy ? "Подождите…" : `Заполнить демо-данными (${cells})`}
          </button>
          {demo > 0 && (
            <button className="btn" disabled={busy}
              onClick={() => confirm(`Удалить демо-данные (ячеек: ${demo})? Настоящие результаты останутся.`)
                && act(async () => `Очищено ячеек: ${(await api.clearDemoGrades(group || undefined)).removed}.`)}>
              Удалить демо-данные ({demo})
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

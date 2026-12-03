import { useEffect, useState } from "react";
import { api, type Me } from "../api";
import { authMessage, supabase } from "../supabase";

/** Profile: change the password and (for students) email notifications. */
export default function Account({ me, onClose, onChange }: { me: Me; onClose: () => void; onChange: (me: Me) => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [notifyBusy, setNotifyBusy] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const problem = next && next.length < 8 ? "Не короче 8 символов."
    : again && next !== again ? "Пароли не совпадают."
      : next && next === current ? "Новый пароль совпадает с текущим." : "";

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase || problem || !current || !next) return;
    setBusy(true);
    setMsg(null);
    try {
      // Re-checking the current password keeps a forgotten open session from being used to take over the account.
      const check = await supabase.auth.signInWithPassword({ email: me.email, password: current });
      if (check.error) throw new Error("Текущий пароль неверный.");
      const { error } = await supabase.auth.updateUser({ password: next });
      if (error) throw error;
      setCurrent(""); setNext(""); setAgain("");
      setMsg({ ok: true, text: "Пароль изменён." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error && err.message.startsWith("Текущий") ? err.message : authMessage(err) });
    } finally {
      setBusy(false);
    }
  };

  const toggleNotify = async (on: boolean) => {
    setNotifyBusy(true);
    try {
      const r = await api.setNotify(on);
      onChange({ ...me, notify: r.notify });
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    } finally {
      setNotifyBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="Профиль" onClick={(e) => e.stopPropagation()}>
        <div className="panel-head">
          <div>
            <h3>{me.name}</h3>
            <div className="muted small">{me.email} · {me.role === "teacher" ? "преподаватель" : `студент${me.group_name ? `, ${me.group_name}` : ""}`}</div>
          </div>
          <button className="btn ghost" onClick={onClose} aria-label="Закрыть">✕</button>
        </div>

        {me.role === "student" && (
          <section style={{ marginBottom: 18 }}>
            <h4>Уведомления на почту</h4>
            <label className="row">
              <input type="checkbox" checked={!!me.notify} disabled={notifyBusy} onChange={(e) => toggleNotify(e.target.checked)} />
              Оценки, комментарии преподавателя и напоминание за 24 часа до дедлайна
            </label>
            {!me.email_enabled && (
              <div className="muted small" style={{ marginTop: 4 }}>Отправка писем на сервере пока не настроена — настройка сохранится и заработает позже.</div>
            )}
          </section>
        )}

        {supabase && (
          <form onSubmit={changePassword} className="stack">
            <h4>Смена пароля</h4>
            <label>Текущий пароль
              <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
            </label>
            <label>Новый пароль
              <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={8} />
            </label>
            <label>Повторите новый пароль
              <input type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required />
            </label>
            {problem && <div className="muted small fail">{problem}</div>}
            {msg && <div className={`notice ${msg.ok ? "info" : "error"} small`}>{msg.text}</div>}
            <div className="row">
              <button className="btn primary" disabled={busy || !!problem || !current || !next || !again}>{busy ? "Сохранение…" : "Сменить пароль"}</button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

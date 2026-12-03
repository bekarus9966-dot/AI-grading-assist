import { useState } from "react";
import { appUrl, authLinkError, authMessage, supabase } from "../supabase";

type Mode = "signin" | "signup" | "reset";

const TITLE: Record<Mode, string> = { signin: "Вход", signup: "Регистрация студента", reset: "Восстановление пароля" };

const LINK_ERROR = "Ссылка из письма устарела или уже использована. Запросите восстановление пароля ещё раз.";

export default function Login() {
  const [mode, setMode] = useState<Mode>(authLinkError ? "reset" : "signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [group, setGroup] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(authLinkError ? LINK_ERROR : "");
  const [info, setInfo] = useState("");

  const go = (m: Mode) => { setMode(m); setError(""); setInfo(""); };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase) return;
    setBusy(true);
    setError("");
    setInfo("");
    try {
      if (mode === "signin") {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw error;
      } else if (mode === "reset") {
        const { error } = await supabase.auth.resetPasswordForEmail(email.trim(), { redirectTo: appUrl() });
        if (error) throw error;
        setInfo(`Если аккаунт с адресом ${email.trim()} существует, на него придёт письмо со ссылкой. ` +
          "Перейдите по ней и задайте новый пароль. Письмо может попасть в «Спам».");
      } else {
        const { data, error } = await supabase.auth.signUp({
          email, password,
          options: { data: { full_name: fullName.trim(), group: group.trim() }, emailRedirectTo: appUrl() },
        });
        if (error) throw error;
        if (!data.session) setInfo("Мы отправили письмо для подтверждения. Перейдите по ссылке из письма и войдите.");
      }
    } catch (err) {
      setError(authMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="panel login" onSubmit={submit}>
        <div className="brand dark">AI-<span>CodeAssess</span></div>
        <h2>{TITLE[mode]}</h2>
        {mode === "reset" && (
          <p className="muted small" style={{ margin: 0 }}>Укажите email, с которым регистрировались, — пришлём ссылку для смены пароля.</p>
        )}
        {mode === "signup" && (
          <>
            <label className="field">ФИО
              <input type="text" required minLength={2} value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="name" />
            </label>
            <label className="field">Группа
              <input type="text" value={group} onChange={(e) => setGroup(e.target.value)} placeholder="например, ПИ-21" />
            </label>
          </>
        )}
        <label className="field">Email
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </label>
        {mode !== "reset" && (
          <label className="field">
            <span className="row" style={{ justifyContent: "space-between" }}>
              Пароль
              {mode === "signin" && <button type="button" className="link small" onClick={() => go("reset")}>Забыли пароль?</button>}
            </span>
            <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === "signin" ? "current-password" : "new-password"} />
          </label>
        )}
        {error && <div className="notice error small">{error}</div>}
        {info && <div className="notice info small">{info}</div>}
        <button className="btn primary" disabled={busy}>
          {busy ? "Подождите…" : mode === "signin" ? "Войти" : mode === "signup" ? "Зарегистрироваться" : info ? "Отправить ещё раз" : "Отправить ссылку"}
        </button>
        {mode === "reset" ? (
          <button type="button" className="btn ghost small" onClick={() => go("signin")}>Вспомнили пароль? Войти</button>
        ) : (
          <button type="button" className="btn ghost small" onClick={() => go(mode === "signin" ? "signup" : "signin")}>
            {mode === "signin" ? "Нет аккаунта? Регистрация" : "Уже есть аккаунт? Войти"}
          </button>
        )}
        <div className="muted small">Преподавательский доступ выдаётся по email администратором платформы.</div>
      </form>
    </div>
  );
}

/** Shown after following the link from a password-reset email: the user is signed in and sets a new password. */
export function SetPassword({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase) return;
    if (password !== repeat) {
      setError("Пароли не совпадают.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const { error } = await supabase.auth.updateUser({ password });
      if (error) throw error;
      onDone();
    } catch (err) {
      setError(authMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="panel login" onSubmit={submit}>
        <div className="brand dark">AI-<span>CodeAssess</span></div>
        <h2>Новый пароль</h2>
        <label className="field">Новый пароль
          <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" autoFocus />
        </label>
        <label className="field">Повторите пароль
          <input type="password" required minLength={6} value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" />
        </label>
        {error && <div className="notice error small">{error}</div>}
        <button className="btn primary" disabled={busy}>{busy ? "Сохранение…" : "Сохранить и войти"}</button>
        <button type="button" className="btn ghost small" onClick={() => supabase?.auth.signOut()}>Отмена</button>
      </form>
    </div>
  );
}

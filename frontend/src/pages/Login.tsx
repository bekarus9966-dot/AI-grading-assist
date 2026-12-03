import { useState } from "react";
import { supabase } from "../supabase";

export default function Login() {
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [group, setGroup] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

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
      } else {
        const { data, error } = await supabase.auth.signUp({
          email, password,
          options: { data: { full_name: fullName.trim(), group: group.trim() }, emailRedirectTo: window.location.origin + import.meta.env.BASE_URL },
        });
        if (error) throw error;
        if (!data.session) setInfo("Мы отправили письмо для подтверждения. Перейдите по ссылке из письма и войдите.");
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <form className="panel login" onSubmit={submit}>
        <div className="brand dark">AI-<span>CodeAssess</span></div>
        <h2>{mode === "signin" ? "Вход" : "Регистрация студента"}</h2>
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
        <label className="field">Пароль
          <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "signin" ? "current-password" : "new-password"} />
        </label>
        {error && <div className="notice error small">{error}</div>}
        {info && <div className="notice info small">{info}</div>}
        <button className="btn primary" disabled={busy}>{busy ? "Подождите…" : mode === "signin" ? "Войти" : "Зарегистрироваться"}</button>
        <button type="button" className="btn ghost small" onClick={() => setMode(mode === "signin" ? "signup" : "signin")}>
          {mode === "signin" ? "Нет аккаунта? Регистрация" : "Уже есть аккаунт? Войти"}
        </button>
        <div className="muted small">Преподавательский доступ выдаётся по email администратором платформы.</div>
      </form>
    </div>
  );
}

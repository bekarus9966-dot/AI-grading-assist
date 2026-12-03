import { useEffect, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { api, type AnalysisQuery, type Health, type Me } from "./api";
import { pyRunner } from "./pyRunner";
import { supabase } from "./supabase";
import Practicum from "./pages/Practicum";
import DataSources from "./pages/DataSources";
import AnalyticsPage from "./pages/Analytics";
import Login from "./pages/Login";

type Page = "practicum" | "data" | "analytics";
const PAGES: { id: Page; label: string; short: string; teacher: boolean }[] = [
  { id: "practicum", label: "Практикум · Python и AI-проверка", short: "Практикум", teacher: false },
  { id: "data", label: "Результаты и датасеты", short: "Результаты", teacher: true },
  { id: "analytics", label: "Аналитический модуль", short: "Аналитика", teacher: true },
];

const pageFromHash = (): Page => {
  const h = window.location.hash.replace("#", "") as Page;
  return PAGES.some((p) => p.id === h) ? h : "practicum";
};

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!supabase);

  useEffect(() => {
    if (!supabase) return;
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setAuthReady(true);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, s) => setSession(s));
    return () => data.subscription.unsubscribe();
  }, []);

  if (!authReady) return <div className="login-wrap muted">Загрузка…</div>;
  if (supabase && !session) return <Login />;
  return <Shell key={session?.user.id ?? "local"} />;
}

function Shell() {
  const [page, setPage] = useState<Page>(pageFromHash);
  const [health, setHealth] = useState<Health | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [meError, setMeError] = useState("");
  const [py, setPy] = useState<{ status: string; info?: string }>({ status: "idle" });
  const [query, setQuery] = useState<AnalysisQuery>({ source: "platform" });

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
    api.me().then(setMe).catch((e) => setMeError(e.message));
    const off = pyRunner.onStatus((status, info) => setPy({ status, info }));
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => {
      off();
      window.removeEventListener("hashchange", onHash);
    };
  }, []);

  const isTeacher = me?.role === "teacher";
  const visible = PAGES.filter((p) => !p.teacher || isTeacher);
  const current = visible.some((p) => p.id === page) ? page : "practicum";

  const go = (p: Page) => {
    window.location.hash = p;
    setPage(p);
  };
  const analyze = (q: AnalysisQuery) => {
    setQuery(q);
    go("analytics");
  };

  return (
    <>
      <header className="topbar">
        <div className="brand">AI-<span>CodeAssess</span></div>
        <nav className="nav">
          {visible.map((p) => (
            <button key={p.id} className={current === p.id ? "active" : ""} onClick={() => go(p.id)}>
              <span className="long">{p.label}</span>
              <span className="short">{p.short}</span>
            </button>
          ))}
        </nav>
        <div className="status">
          <span className={`badge ${py.status === "ready" ? "ok" : py.status === "loading" ? "warn" : ""}`}
            title={py.status === "idle" ? "Python загрузится при первом запуске кода" : py.info}>
            <span className="dot" />
            <span className="long">{{ ready: "Python готов", error: "Python: ошибка загрузки", loading: "Загрузка Python…" }[py.status] ?? "Python: по запросу"}</span>
            <span className="short">Python</span>
          </span>
          {health ? (
            <span className={`badge ${health.llm.available ? "ok" : "warn"}`} title={health.llm.reason ?? health.llm.model ?? ""}>
              <span className="dot" />
              <span className="long">{health.llm.available ? `ИИ: ${health.llm.model}` : "ИИ: эвристический режим"}</span>
              <span className="short">ИИ</span>
            </span>
          ) : (
            <span className="badge"><span className="dot" />API недоступен</span>
          )}
          {me && me.auth_enabled && (
            <span className="badge user" title={me.email}>
              <span className="name">{me.name}</span>
              <span className="long"> · {isTeacher ? "преподаватель" : "студент"}</span>
              <button className="link-btn" onClick={() => supabase?.auth.signOut()}>Выйти</button>
            </span>
          )}
        </div>
      </header>
      <main>
        {meError && (
          <div className="notice error" style={{ marginBottom: 16 }}>
            Не удалось получить профиль: {meError}{" "}
            {supabase && <button className="btn small" onClick={() => supabase?.auth.signOut()}>Войти заново</button>}
          </div>
        )}
        {me && current === "practicum" && <Practicum me={me} llmAvailable={!!health?.llm.available} />}
        {me && isTeacher && current === "data" && <DataSources onAnalyze={analyze} />}
        {me && isTeacher && current === "analytics" && (
          <AnalyticsPage query={query} onQueryChange={setQuery} llmAvailable={!!health?.llm.available} />
        )}
      </main>
    </>
  );
}

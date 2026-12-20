import { lazy, Suspense, useEffect, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { api, type AnalysisQuery, type Health, type Me } from "./api";
import { pyRunner } from "./pyRunner";
import { openedFromRecovery, supabase } from "./supabase";
import Login, { SetPassword } from "./pages/Login";
import Account from "./components/Account";

/**
 * After a new release the old chunk files are gone from Netlify. A tab opened before the release still asks for them,
 * so the first failed chunk load reloads the page once to pick up the new version instead of showing a blank screen.
 */
const RELOAD_FLAG = "reloaded-for-new-version";
function lazyPage<T extends React.ComponentType<any>>(load: () => Promise<{ default: T }>) { // eslint-disable-line @typescript-eslint/no-explicit-any
  return lazy(() => load().then((m) => {
    sessionStorage.removeItem(RELOAD_FLAG);
    return m;
  }, (err) => {
    if (!sessionStorage.getItem(RELOAD_FLAG)) {
      sessionStorage.setItem(RELOAD_FLAG, "1");
      location.reload();
      return new Promise<{ default: T }>(() => {}); // the page is reloading
    }
    throw err;
  }));
}

// Each section is its own chunk: a student never downloads the charts and editors of the teacher pages.
const Practicum = lazyPage(() => import("./pages/Practicum"));
const TasksPage = lazyPage(() => import("./pages/Tasks"));
const GradebookPage = lazyPage(() => import("./pages/Gradebook"));
const ProgressView = lazyPage(() => import("./pages/Progress"));
const DataSources = lazyPage(() => import("./pages/DataSources"));
const AnalyticsPage = lazyPage(() => import("./pages/Analytics"));
const GradeAnalyticsPage = lazyPage(() => import("./pages/GradeAnalytics"));
const OverviewPage = lazyPage(() => import("./pages/Overview"));

type Page = "overview" | "practicum" | "progress" | "tasks" | "gradebook" | "data" | "analytics" | "grades";
type Audience = "all" | "teacher" | "student";
const PAGES: { id: Page; label: string; short: string; who: Audience }[] = [
  { id: "overview", label: "Требует внимания", short: "Внимание", who: "teacher" },
  { id: "practicum", label: "Практикум · Python и AI-проверка", short: "Практикум", who: "all" },
  { id: "progress", label: "Мой прогресс", short: "Прогресс", who: "student" },
  { id: "tasks", label: "Задания", short: "Задания", who: "teacher" },
  { id: "gradebook", label: "Журнал", short: "Журнал", who: "teacher" },
  { id: "data", label: "Результаты и датасеты", short: "Результаты", who: "teacher" },
  { id: "analytics", label: "Аналитический модуль", short: "Аналитика", who: "teacher" },
  { id: "grades", label: "AI-GradeAnalytics · результаты по критериям", short: "GradeAnalytics", who: "teacher" },
];

/** Free Render sleeps after 15 min idle; the first request then takes up to a minute. */
const WAKE_TIMEOUT_MS = 120_000;
async function waitForServer(onAttempt: (n: number) => void): Promise<Health> {
  const started = Date.now();
  for (let n = 1; ; n++) {
    onAttempt(n);
    try {
      return await api.health();
    } catch (e) {
      if (Date.now() - started > WAKE_TIMEOUT_MS) throw e;
      await new Promise((r) => setTimeout(r, 4000));
    }
  }
}

/** null = no page in the address: each role gets its own start page. */
const pageFromHash = (): Page | null => {
  const h = window.location.hash.replace("#", "") as Page;
  return PAGES.some((p) => p.id === h) ? h : null;
};

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!supabase);
  const [recovery, setRecovery] = useState(openedFromRecovery);

  useEffect(() => {
    if (!supabase) return;
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setAuthReady(true);
    });
    const { data } = supabase.auth.onAuthStateChange((event, s) => {
      if (event === "PASSWORD_RECOVERY") setRecovery(true);
      if (event === "SIGNED_OUT") setRecovery(false);
      setSession(s);
    });
    return () => data.subscription.unsubscribe();
  }, []);

  if (!authReady) return <div className="login-wrap muted">Загрузка…</div>;
  if (supabase && !session) return <Login />;
  if (supabase && recovery) return <SetPassword onDone={() => setRecovery(false)} />;
  return <Shell key={session?.user.id ?? "local"} />;
}

function Shell() {
  const [page, setPage] = useState<Page | null>(pageFromHash);
  const [account, setAccount] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [meError, setMeError] = useState("");
  const [py, setPy] = useState<{ status: string; info?: string }>({ status: "idle" });
  const [query, setQuery] = useState<AnalysisQuery>({ source: "platform" });
  const [waking, setWaking] = useState<{ attempt: number; since: number } | null>(null);
  const [serverDown, setServerDown] = useState(false);

  useEffect(() => {
    const since = Date.now();
    // Show the wake-up screen only if the server does not answer quickly.
    const slow = window.setTimeout(() => setWaking((w) => w ?? { attempt: 1, since }), 2500);
    waitForServer((attempt) => setWaking((w) => (w ? { ...w, attempt } : w)))
      .then((h) => {
        setHealth(h);
        return api.me().then(setMe).catch((e) => setMeError(e.message));
      })
      .catch(() => setServerDown(true))
      .finally(() => {
        window.clearTimeout(slow);
        setWaking(null);
      });
    const off = pyRunner.onStatus((status, info) => setPy({ status, info }));
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => {
      off();
      window.removeEventListener("hashchange", onHash);
    };
  }, []);

  const isTeacher = me?.role === "teacher";
  const visible = PAGES.filter((p) => p.who === "all" || (p.who === "teacher") === isTeacher);
  const current: Page = visible.some((p) => p.id === page) ? page! : isTeacher ? "overview" : "practicum";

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
            <span className={`badge ${serverDown ? "" : "warn"}`}><span className="dot" />{serverDown ? "API недоступен" : "Подключение…"}</span>
          )}
          {me && me.auth_enabled && (
            <span className="badge user" title={me.email}>
              <button className="link-btn name" onClick={() => setAccount(true)} title="Профиль и пароль">{me.name}</button>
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
        {waking && <WakeUp attempt={waking.attempt} since={waking.since} />}
        {serverDown && (
          <div className="notice error">
            Сервер не ответил за 2 минуты. Проверьте подключение к интернету и{" "}
            <button className="btn small" onClick={() => window.location.reload()}>обновите страницу</button>
          </div>
        )}
        <Suspense fallback={<div className="panel muted">Загрузка раздела…</div>}>
          {me && isTeacher && current === "overview" && <OverviewPage onOpen={go} />}
          {me && current === "practicum" && <Practicum me={me} llmAvailable={!!health?.llm.available} />}
          {me && !isTeacher && current === "progress" && <ProgressView />}
          {me && isTeacher && current === "tasks" && <TasksPage />}
          {me && isTeacher && current === "gradebook" && <GradebookPage />}
          {me && isTeacher && current === "data" && <DataSources onAnalyze={analyze} />}
          {me && isTeacher && current === "analytics" && (
            <AnalyticsPage query={query} onQueryChange={setQuery} llmAvailable={!!health?.llm.available} />
          )}
          {me && isTeacher && current === "grades" && <GradeAnalyticsPage llmAvailable={!!health?.llm.available} />}
        </Suspense>
      </main>
      {account && me && <Account me={me} onClose={() => setAccount(false)} onChange={setMe} />}
    </>
  );
}

function WakeUp({ attempt, since }: { attempt: number; since: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(t);
  }, []);
  const seconds = Math.round((now - since) / 1000);
  return (
    <div className="panel wake">
      <div className="spinner" aria-hidden />
      <div>
        <h3>Сервер просыпается…</h3>
        <p className="muted">
          Бесплатный сервер засыпает, когда им никто не пользуется, и запускается заново примерно за минуту.
          Страница откроется сама — ничего нажимать не нужно.
        </p>
        <div className="progress-track"><div className="progress-fill" style={{ width: `${Math.min(95, (seconds / 60) * 100)}%` }} /></div>
        <div className="muted small">Прошло {seconds} с · попытка {attempt}</div>
      </div>
    </div>
  );
}

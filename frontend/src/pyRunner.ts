import type { TaskTest, TestResult } from "./api";

export interface RunResult {
  stdout: string;
  stderr: string;
  error: string | null;
  tests: TestResult[];
  durationMs: number;
  timedOut?: boolean;
}

type Status = "idle" | "loading" | "ready" | "error";
type Listener = (s: Status, info?: string) => void;

/** Phones (touch-first or narrow screens) have little memory per tab: there Pyodide loads on first run only. */
export const isLowMemoryDevice = () =>
  window.matchMedia("(pointer: coarse)").matches || window.matchMedia("(max-width: 720px)").matches;

/**
 * Owns one Pyodide worker, started lazily: Pyodide is ~10 MB of WebAssembly, and starting it on page load
 * crashed iOS Safari tabs before the user even signed in. A run that exceeds the timeout kills and respawns it.
 */
class PyRunner {
  private worker: Worker | null = null;
  private ready: Promise<void> | null = null;
  private seq = 0;
  private pending = new Map<number, (r: RunResult) => void>();
  private listeners = new Set<Listener>();
  status: Status = "idle";
  info = "";

  /** Start loading Python now (idempotent). */
  warmup() {
    if (!this.worker) this.spawn();
    return this.ready!;
  }

  onStatus(fn: Listener) {
    this.listeners.add(fn);
    fn(this.status, this.info);
    return () => this.listeners.delete(fn);
  }

  private setStatus(s: Status, info = "") {
    this.status = s;
    this.info = info;
    this.listeners.forEach((l) => l(s, info));
  }

  private spawn() {
    this.setStatus("loading");
    this.worker = new Worker(`${import.meta.env.BASE_URL}pyodide-worker.js`); // the site may live under a subpath (GitHub Pages)
    const worker = this.worker;
    this.ready = new Promise<void>((resolve, reject) => {
      worker.onmessage = (ev) => {
        const m = ev.data;
        if (m.type === "ready") {
          this.setStatus("ready", `Python (Pyodide ${m.version})`);
          resolve();
        } else if (m.type === "load-error") {
          this.setStatus("error", m.error);
          reject(new Error(m.error));
        } else if (m.type === "result") {
          this.pending.get(m.id)?.(m as RunResult);
          this.pending.delete(m.id);
        }
      };
      worker.onerror = (e) => {
        this.setStatus("error", e.message || "Не удалось запустить Python в этом браузере");
        reject(new Error(e.message));
      };
    });
    // A failed load is reported through the status badge; callers awaiting `ready` get the rejection.
    this.ready.catch(() => {
      if (this.worker === worker) this.worker = null;
    });
  }

  async run(code: string, opts: { functionName?: string; tests?: TaskTest[]; timeoutMs?: number } = {}): Promise<RunResult> {
    await this.warmup();
    const worker = this.worker!;
    const id = ++this.seq;
    const timeoutMs = opts.timeoutMs ?? 5000;
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        worker.terminate();
        this.spawn();
        resolve({
          stdout: "", stderr: "", durationMs: timeoutMs, timedOut: true,
          // No test finished: all of them count as failed.
          tests: (opts.tests ?? []).map((t) => ({ ...t, actual: null, passed: false, error: "TimeoutError: превышено время выполнения" })),
          error: `TimeoutError: превышено время выполнения (${timeoutMs / 1000} с) — возможен бесконечный цикл`,
        });
      }, timeoutMs);
      this.pending.set(id, (r) => {
        clearTimeout(timer);
        resolve(r);
      });
      worker.postMessage({ id, code, functionName: opts.functionName, tests: opts.tests });
    });
  }
}

export const pyRunner = new PyRunner();

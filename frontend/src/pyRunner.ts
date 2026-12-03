import type { TaskTest, TestResult } from "./api";

export interface RunResult {
  stdout: string;
  stderr: string;
  error: string | null;
  tests: TestResult[];
  durationMs: number;
  timedOut?: boolean;
}

type Status = "loading" | "ready" | "error";
type Listener = (s: Status, info?: string) => void;

/** Owns one Pyodide worker. A run that exceeds the timeout kills and respawns the worker. */
class PyRunner {
  private worker!: Worker;
  private ready!: Promise<void>;
  private seq = 0;
  private pending = new Map<number, (r: RunResult) => void>();
  private listeners = new Set<Listener>();
  status: Status = "loading";
  info = "";

  constructor() {
    this.spawn();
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
    this.worker = new Worker("/pyodide-worker.js");
    this.ready = new Promise((resolve, reject) => {
      this.worker.onmessage = (ev) => {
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
      this.worker.onerror = (e) => {
        this.setStatus("error", e.message);
        reject(new Error(e.message));
      };
    });
  }

  async run(code: string, opts: { functionName?: string; tests?: TaskTest[]; timeoutMs?: number } = {}): Promise<RunResult> {
    await this.ready;
    const id = ++this.seq;
    const timeoutMs = opts.timeoutMs ?? 5000;
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        this.worker.terminate();
        this.spawn();
        resolve({
          stdout: "", stderr: "", tests: [], durationMs: timeoutMs, timedOut: true,
          error: `TimeoutError: превышено время выполнения (${timeoutMs / 1000} с) — возможен бесконечный цикл`,
        });
      }, timeoutMs);
      this.pending.set(id, (r) => {
        clearTimeout(timer);
        resolve(r);
      });
      this.worker.postMessage({ id, code, functionName: opts.functionName, tests: opts.tests });
    });
  }
}

export const pyRunner = new PyRunner();

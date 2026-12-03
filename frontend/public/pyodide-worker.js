/* Classic Web Worker running CPython (Pyodide/WebAssembly). Student code never touches the server. */
const PYODIDE_VERSION = "0.27.2";
importScripts(`https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/pyodide.js`);

const HARNESS = `
import io, json, copy, traceback, contextlib

def _safe(v):
    try:
        json.dumps(v)
        return v
    except Exception:
        return repr(v)

def __codeassess_run(code, fname, tests_json):
    out, err = io.StringIO(), io.StringIO()
    ns = {"__name__": "__main__"}
    error = None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            exec(compile(code, "solution.py", "exec"), ns)
        except BaseException as e:
            error = "".join(traceback.format_exception(type(e), e, e.__traceback__.tb_next))
    results = []
    if tests_json:
        fn = ns.get(fname)
        for t in json.loads(tests_json):
            r = {"args": t["args"], "expected": t["expected"], "kind": t.get("kind", "basic")}
            if not callable(fn):
                r.update(passed=False, actual=None, error=f"NameError: функция {fname} не определена")
            else:
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        actual = fn(*copy.deepcopy(t["args"]))
                    r["actual"] = _safe(actual)
                    r["passed"] = actual == t["expected"]
                    r["error"] = None
                except BaseException as e:
                    r.update(passed=False, actual=None, error=f"{type(e).__name__}: {e}")
            results.append(r)
    return json.dumps({"stdout": out.getvalue(), "stderr": err.getvalue(), "error": error, "tests": results},
                      ensure_ascii=False, default=repr)
`;

let pyReady = (async () => {
  const py = await loadPyodide({ stdin: () => { throw new Error("input() не поддерживается в песочнице: передайте данные через аргументы"); } });
  await py.runPythonAsync(HARNESS);
  self.postMessage({ type: "ready", version: py.version });
  return py;
})().catch((e) => {
  self.postMessage({ type: "load-error", error: String(e) });
  throw e;
});

self.onmessage = async (ev) => {
  const { id, code, functionName, tests } = ev.data;
  const started = performance.now();
  try {
    const py = await pyReady;
    const run = py.globals.get("__codeassess_run");
    const raw = run(code, functionName || "", tests ? JSON.stringify(tests) : "");
    run.destroy();
    self.postMessage({ type: "result", id, ...JSON.parse(raw), durationMs: Math.round(performance.now() - started) });
  } catch (e) {
    self.postMessage({ type: "result", id, stdout: "", stderr: "", error: String(e), tests: [], durationMs: 0 });
  }
};

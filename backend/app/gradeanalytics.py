"""AI-GradeAnalytics: results by criteria (obtained / maximum points) across several works.

CriterionRecord = {student_key, student_name, work_key, work_name, work_order, criterion, score (float | None), max}

* An individual result for a work is 100 × Σ obtained / Σ maximum over the criteria that have a score.
  An empty cell (no score) is not a zero: it is left out of both sums and counted separately. A work where every
  criterion is empty has no result and is not counted in the group statistics.
* Levels (Kazakhstan credit grading scale): below 50 — low (F); 50–74 — medium (D…C+); 75 and above — high (B− and up).
* Support rules:
  R1 — one skill (criterion) below the pass threshold in two consecutive works;
  R2 — the result fell by at least 10 percentage points from the first to the last work.
"""
from __future__ import annotations

import csv
import io
import re
import statistics as st
from collections import defaultdict

DEFAULT_THRESHOLDS = {"pass": 50.0, "high": 75.0, "drop": 10.0}
THRESHOLDS_NOTE = (
    "Пороги взяты из балльно-рейтинговой буквенной системы РК: 50 — минимальная положительная оценка (D), ниже — F; "
    "75 — нижняя граница «хорошо» (B−). Поэтому уровни: низкий < 50, средний 50–74, высокий ≥ 75. "
    "Падение на 10 п.п. — это две ступени буквенной шкалы (шаг 5 баллов): меньшее изменение может быть шумом "
    "одного критерия, большее — устойчивое ухудшение."
)
MIN_STUDENTS, MIN_WORKS, MIN_CRITERIA = 15, 3, 3
LEVELS = ("high", "medium", "low")
EMPTY_MARKS = {"", "-", "—", "–", "н/д", "нет", "n/a", "na"}


class GAError(ValueError):
    pass


KK_ALPHABET = "аәбвгғдеёжзийкқлмнңоөпрстуұүфхһцчшщъыіьэюя"


def name_key(name: str) -> list[int]:
    """Alphabetical order of the Kazakh (and Russian) alphabet; plain code points put «І», «Ә»… out of place."""
    return [KK_ALPHABET.index(ch) if ch in KK_ALPHABET else 100 + ord(ch) for ch in name.casefold()]


# ----------------------------------------------------------------------------- reading files
STUDENT_RX = re.compile(r"(студент|білім алушы|обучающ|фио|student|name|аты)", re.I)
WORK_RX = re.compile(r"(работ|жұмыс|задан|тапсырма|work|task|assessment)", re.I)
CRIT_RX = re.compile(r"(критери|criteri|дағды|навык|skill)", re.I)
MAX_RX = re.compile(r"(макс|max|ең жоғары|наибольш|из скольки)", re.I)
SCORE_RX = re.compile(r"(балл|score|алынған|получ|оценк|mark|points)", re.I)
WIDE_RX = re.compile(r"^(.+?)\s*[|/]\s*(.+?)\s*[|/]\s*(\d+(?:[.,]\d+)?)\s*$")  # «Работа 1 | Корректность | 10»


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", ".").replace("\u00a0", "").strip())
    except ValueError:
        return None


def read_rows(content: bytes, filename: str) -> list[list[str]]:
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise GAError(f"Не удалось открыть XLSX: {exc}") from exc
        rows = [["" if v is None else str(v).strip() for v in r] for r in wb.worksheets[0].iter_rows(values_only=True)]
    elif name.endswith(".csv"):
        for enc in ("utf-8-sig", "cp1251"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise GAError("Не удалось определить кодировку CSV (ожидается UTF-8 или Windows-1251)")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    else:
        raise GAError("Поддерживаются файлы .csv и .xlsx")
    rows = [r for r in rows if any(c for c in r)]
    if len(rows) < 2:
        raise GAError("Файл пуст или содержит только заголовок")
    width = max(len(r) for r in rows)
    return [r + [""] * (width - len(r)) for r in rows]


def parse(rows: list[list[str]]) -> dict:
    """Records plus row-level problems. Layouts:
    long — columns Студент, Работа, Критерий, Балл, Макс (one row per student × work × criterion);
    wide — first column the student, other headers «Работа | Критерий | макс»."""
    header, body = rows[0], rows[1:]
    errors: list[str] = []   # rows that were rejected (invalid score, missing fields, duplicates)
    warnings: list[str] = []
    raw: list[tuple[int, str, str, str, str, float | None]] = []  # (row, student, work, criterion, score cell, max)

    def col(rx, taken):
        return next((j for j, h in enumerate(header) if j not in taken and rx.search(h)), None)

    wide = [(j, m) for j, h in enumerate(header) if (m := WIDE_RX.match(h))]
    if wide:
        s_j = col(STUDENT_RX, {j for j, _ in wide})
        s_j = 0 if s_j is None else s_j
        layout = "wide"
        for i, r in enumerate(body, start=2):
            for j, m in wide:
                raw.append((i, r[s_j], m.group(1).strip(), m.group(2).strip(), r[j], _num(m.group(3))))
    else:
        layout = "long"
        taken: set[int] = set()
        cols = {}
        for key, rx in (("student", STUDENT_RX), ("work", WORK_RX), ("criterion", CRIT_RX), ("max", MAX_RX),
                        ("score", SCORE_RX)):
            cols[key] = col(rx, taken)
            if cols[key] is not None:
                taken.add(cols[key])
        missing = [k for k, v in cols.items() if v is None]
        if missing:
            names = {"student": "Студент", "work": "Работа", "criterion": "Критерий", "score": "Балл", "max": "Макс"}
            raise GAError("Не найдены колонки: " + ", ".join(names[k] for k in missing) +
                          ". Ожидается: Студент, Работа, Критерий, Балл, Макс — или заголовки вида «Работа 1 | Критерий | 10»")
        for i, r in enumerate(body, start=2):
            raw.append((i, r[cols["student"]], r[cols["work"]], r[cols["criterion"]], r[cols["score"]], _num(r[cols["max"]])))

    records: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    work_order: dict[str, int] = {}
    max_of: dict[tuple[str, str], float] = {}
    for i, student, work, crit, cell, mx in raw:
        student, work, crit = student.strip(), work.strip(), crit.strip()
        where = f"Строка {i}" + (f" ({student} · {work} · {crit})" if student else "")
        if not student or not work or not crit:
            errors.append(f"{where}: не заполнены студент, работа или критерий")
            continue
        if mx is None or mx <= 0:
            errors.append(f"{where}: максимальный балл должен быть положительным числом")
            continue
        cell_s = str(cell).strip()
        if cell_s.lower() in EMPTY_MARKS:
            score = None
        else:
            score = _num(cell_s)
            if score is None:
                errors.append(f"{where}: «{cell_s}» — не число")
                continue
            if score < 0 or score > mx:
                errors.append(f"{where}: балл {cell_s} вне диапазона 0–{mx:g}")
                continue
        key = (student.lower(), work.lower(), crit.lower())
        if key in seen:
            errors.append(f"{where}: повтор — этот критерий уже есть для этой работы и студента")
            continue
        seen.add(key)
        if (work, crit) in max_of and max_of[(work, crit)] != mx:
            warnings.append(f"{where}: максимум {mx:g} отличается от {max_of[(work, crit)]:g} у других студентов")
        max_of.setdefault((work, crit), mx)
        work_order.setdefault(work, len(work_order))
        records.append({"student_key": student, "student_name": student, "work_key": work, "work_name": work,
                        "work_order": float(work_order[work]), "criterion": crit, "score": score, "max": mx})
    return {"layout": layout, "records": records, "errors": errors, "warnings": warnings}


def check_requirements(records: list[dict]) -> list[dict]:
    """The module's minimum data requirements, each with its actual value."""
    students = {r["student_key"] for r in records}
    works = {r["work_key"] for r in records}
    by_work: dict[str, set[str]] = defaultdict(set)
    for r in records:
        by_work[r["work_key"]].add(r["criterion"])
    common = set.intersection(*by_work.values()) if by_work else set()
    return [
        {"name": f"Не меньше {MIN_STUDENTS} обучающихся", "value": len(students), "ok": len(students) >= MIN_STUDENTS},
        {"name": f"Не меньше {MIN_WORKS} работ", "value": len(works), "ok": len(works) >= MIN_WORKS},
        {"name": f"Не меньше {MIN_CRITERIA} общих критериев в каждой работе", "value": len(common),
         "ok": len(common) >= MIN_CRITERIA},
    ]


def preview(content: bytes, filename: str) -> dict:
    p = parse(read_rows(content, filename))
    recs = p["records"]
    return {
        "filename": filename, "layout": p["layout"], "errors": p["errors"][:50], "error_count": len(p["errors"]),
        "warnings": p["warnings"][:30],
        "stats": {"records": len(recs), "empty": sum(1 for r in recs if r["score"] is None),
                  "zero": sum(1 for r in recs if r["score"] == 0),
                  "students": len({r["student_key"] for r in recs}), "works": len({r["work_key"] for r in recs}),
                  "criteria": len({r["criterion"] for r in recs})},
        "requirements": check_requirements(recs),
    }


# ----------------------------------------------------------------------------- computing
def level_of(v: float, th: dict) -> str:
    return "high" if v >= th["high"] else "medium" if v >= th["pass"] else "low"


def pct(obtained: float, maximum: float) -> float:
    return round(100 * obtained / maximum, 1)


def _mean(xs: list[float]) -> float | None:
    return round(st.fmean(xs), 1) if xs else None


def forecast(values: list[float | None], horizon: int, th: dict) -> dict | None:
    """Linear trend over the work results (position 1..n, empty works skipped), extended to work number `horizon`.
    Least squares; with a single result the forecast is that result. Clamped to 0–100."""
    pts = [(i + 1, v) for i, v in enumerate(values) if v is not None]
    if not pts:
        return None
    if len(pts) == 1:
        slope, value = None, pts[0][1]
    else:
        mx = st.fmean(x for x, _ in pts)
        my = st.fmean(y for _, y in pts)
        slope = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
        value = my + slope * (horizon - mx)
    value = round(min(100.0, max(0.0, value)), 1)
    return {"value": value, "slope": round(slope, 1) if slope is not None else None, "points": len(pts),
            "horizon": horizon, "level": level_of(value, th), "risk": value < th["pass"]}


def compute(records: list[dict], thresholds: dict | None = None, works: list[str] | None = None,
            students: list[str] | None = None, horizon: int | None = None) -> dict:
    """Group and individual results. `works` narrows everything to those works (first/last are taken among them);
    `students` narrows the individual panel and the support list, while group statistics stay over the whole group."""
    th = {**DEFAULT_THRESHOLDS, **{k: float(v) for k, v in (thresholds or {}).items() if v is not None}}
    all_works = sorted({(r["work_order"], r["work_name"], r["work_key"]) for r in records})
    all_students = sorted({(r["student_name"], r["student_key"]) for r in records}, key=lambda x: name_key(x[0]))
    requirements = check_requirements(records)  # of the whole data set, not of the filtered view
    if works:
        wanted = set(works)
        records = [r for r in records if r["work_key"] in wanted]
    work_list = sorted({(r["work_order"], r["work_name"], r["work_key"]) for r in records})
    wkeys = [k for *_, k in work_list]
    criteria = list(dict.fromkeys(r["criterion"] for r in records))
    horizon = max(len(wkeys), int(horizon)) if horizon else len(wkeys) + 1  # default: the next work
    per_work_crit: dict[str, set[str]] = defaultdict(set)
    for r in records:
        per_work_crit[r["work_key"]].add(r["criterion"])
    common = [c for c in criteria if all(c in per_work_crit[w] for w in wkeys)]

    # raw[student][work][criterion] = (score | None, max)
    raw: dict[str, dict[str, dict[str, tuple[float | None, float]]]] = defaultdict(lambda: defaultdict(dict))
    names: dict[str, str] = {}
    for r in records:
        raw[r["student_key"]][r["work_key"]][r["criterion"]] = (r["score"], r["max"])
        names[r["student_key"]] = r["student_name"]

    def result(cells: dict[str, tuple[float | None, float]]) -> dict:
        counted = {c: v for c, v in cells.items() if v[0] is not None}
        empty = sorted(c for c, v in cells.items() if v[0] is None)
        if not counted:
            return {"obtained": None, "max": None, "pct": None, "level": None, "counted": 0, "total": len(cells),
                    "empty": empty}
        o, m = sum(v[0] for v in counted.values()), sum(v[1] for v in counted.values())
        p = pct(o, m)
        return {"obtained": round(o, 2), "max": round(m, 2), "pct": p, "level": level_of(p, th),
                "counted": len(counted), "total": len(cells), "empty": empty}

    def crit_pct(sk: str, wk: str, c: str) -> float | None:
        v = raw[sk].get(wk, {}).get(c)
        return pct(v[0], v[1]) if v and v[0] is not None else None

    # ---- individual results and the rules
    stu_out = []
    for sk in sorted(raw, key=lambda k: name_key(names[k])):
        res = {wk: result(raw[sk].get(wk, {})) for wk in wkeys}
        first, last = (res[wkeys[0]]["pct"], res[wkeys[-1]]["pct"]) if wkeys else (None, None)
        delta = round(last - first, 1) if first is not None and last is not None and len(wkeys) > 1 else None
        crit_delta = {}
        for c in criteria:
            a, b = (crit_pct(sk, wkeys[0], c), crit_pct(sk, wkeys[-1], c)) if wkeys else (None, None)
            crit_delta[c] = {"first": a, "last": b, "delta": round(b - a, 1) if a is not None and b is not None and len(wkeys) > 1 else None}
        hits = []
        for c in criteria:  # R1: one skill below the pass threshold in two consecutive works
            for w1, w2 in zip(wkeys, wkeys[1:]):
                a, b = crit_pct(sk, w1, c), crit_pct(sk, w2, c)
                if a is not None and b is not None and a < th["pass"] and b < th["pass"]:
                    hits.append({"rule": "R1", "criterion": c, "works": [w1, w2], "values": [a, b],
                                 "text": f"«{c}» ниже {th['pass']:g}% две работы подряд: {a:g}% → {b:g}%"})
                    break
        if delta is not None and delta <= -th["drop"]:  # R2: the result fell from the first to the last work
            hits.append({"rule": "R2", "criterion": None, "works": [wkeys[0], wkeys[-1]], "values": [first, last],
                         "text": f"Результат упал на {abs(delta):g} п.п.: {first:g}% → {last:g}%"})
        done = [res[w]["pct"] for w in wkeys if res[w]["pct"] is not None]
        stu_out.append({"key": sk, "name": names[sk], "results": res, "first": first, "last": last, "delta": delta,
                        "criteria_delta": crit_delta, "mean": _mean(done), "counted_works": len(done),
                        "support": hits, "forecast": forecast([res[w]["pct"] for w in wkeys], horizon, th)})

    # ---- group statistics (whole group, chosen works)
    work_out = []
    for order, wname, wk in work_list:
        rs = [s["results"][wk] for s in stu_out]
        vals = [r["pct"] for r in rs if r["pct"] is not None]
        crit_means = {}
        for c in criteria:
            cv = [p for s in stu_out if (p := crit_pct(s["key"], wk, c)) is not None]
            crit_means[c] = {"mean": _mean(cv), "counted": len(cv)}
        work_out.append({
            "key": wk, "name": wname, "order": order, "students": len(rs), "counted": len(vals),
            "empty": len(rs) - len(vals), "partial": sum(1 for r in rs if r["pct"] is not None and r["empty"]),
            "mean": _mean(vals), "median": round(st.median(vals), 1) if vals else None,
            "pass_rate": round(100 * sum(1 for v in vals if v >= th["pass"]) / len(vals), 1) if vals else None,
            "passed": sum(1 for v in vals if v >= th["pass"]),
            "levels": {lv: sum(1 for v in vals if level_of(v, th) == lv) for lv in LEVELS},
            "criteria": crit_means,
        })

    group_change = None
    if len(work_out) > 1:
        f, l = work_out[0], work_out[-1]
        group_change = {
            "first": f["key"], "last": l["key"],
            "mean": {"first": f["mean"], "last": l["mean"],
                     "delta": round(l["mean"] - f["mean"], 1) if f["mean"] is not None and l["mean"] is not None else None},
            "criteria": [{"criterion": c, "first": f["criteria"][c]["mean"], "last": l["criteria"][c]["mean"],
                          "delta": round(l["criteria"][c]["mean"] - f["criteria"][c]["mean"], 1)
                          if f["criteria"][c]["mean"] is not None and l["criteria"][c]["mean"] is not None else None}
                         for c in criteria],
        }

    risk = sorted((s for s in stu_out if s["forecast"] and s["forecast"]["risk"]),
                  key=lambda s: (s["forecast"]["value"], name_key(s["name"])))
    fvals = [s["forecast"]["value"] for s in stu_out if s["forecast"]]
    support = sorted((s for s in stu_out if s["support"]),
                     key=lambda s: (-len(s["support"]), s["last"] if s["last"] is not None else 101, name_key(s["name"])))
    visible = stu_out
    if students:
        wanted_s = set(students)
        visible = [s for s in stu_out if s["key"] in wanted_s]
        support = [s for s in support if s["key"] in wanted_s]
        risk = [s for s in risk if s["key"] in wanted_s]

    raw_out = {s["key"]: {wk: {c: {"score": v[0], "max": v[1]} for c, v in raw[s["key"]].get(wk, {}).items()}
                          for wk in wkeys} for s in visible}
    return {
        "empty": not records,
        "thresholds": th, "thresholds_note": THRESHOLDS_NOTE,
        "all_works": [{"key": k, "name": n, "order": o} for o, n, k in all_works],
        "all_students": [{"key": k, "name": n} for n, k in all_students],
        "works": work_out, "criteria": criteria, "common_criteria": common,
        "students": visible, "support": [{"key": s["key"], "name": s["name"], "last": s["last"], "delta": s["delta"],
                                          "rules": s["support"]} for s in support],
        "group_change": group_change, "raw": raw_out,
        "forecast": {"horizon": horizon, "mean": _mean(fvals),
                     "risk": [{"key": s["key"], "name": s["name"], "last": s["last"], **s["forecast"]} for s in risk],
                     "note": "Линейный тренд по результатам работ (метод наименьших квадратов), продолженный до работы "
                             f"№ {horizon}. Это ориентир для раннего вмешательства, а не оценка: чем меньше работ, тем он грубее."},
        "requirements": requirements,
        "rules": [
            {"id": "R1", "text": f"Один навык (критерий) ниже {th['pass']:g}% в двух работах подряд"},
            {"id": "R2", "text": f"Результат снизился на {th['drop']:g} п.п. и больше от первой работы к последней"},
        ],
    }


# ----------------------------------------------------------------------------- platform data
def platform_records(db, group: str | None = None) -> list[dict]:
    """Works = tasks with at least one reviewed attempt in the group; criteria = the four standard rubric criteria.
    Obtained points of a criterion = its 0–100 score × its weight / 100, maximum = its weight. A student with no
    attempt at a task gets empty cells, not zeros."""
    import json

    from .rubric import DEFAULT_WEIGHTS, LABELS, STANDARD

    where, params = "", {}
    if group:
        where, params = " AND st.group_name = :g", {"g": group}
    rows = db.all(
        "SELECT s.student_id, st.name AS student_name, s.task_id, t.title, r.correctness, r.edge_cases, r.quality, "
        "r.style, r.weights_json FROM submissions s JOIN students st ON st.id = s.student_id "
        "JOIN tasks t ON t.id = s.task_id JOIN reviews r ON r.id = (SELECT MAX(id) FROM reviews WHERE submission_id = s.id) "
        "WHERE s.id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id)" + where, **params)
    tasks = {r["task_id"]: r["title"] for r in rows}
    studs = {r["student_id"]: r["student_name"] for r in rows}
    got = {(r["student_id"], r["task_id"]): r for r in rows}
    out = []
    for tid in sorted(tasks):
        for sid in studs:
            r = got.get((sid, tid))
            w = {**DEFAULT_WEIGHTS}
            if r:
                stored = json.loads(r["weights_json"] or "{}")
                w = {k: float(stored.get(k, DEFAULT_WEIGHTS[k])) for k in STANDARD} if stored else w
            for k in STANDARD:
                mx = float(w[k])
                if mx <= 0:  # the task's rubric does not grade this criterion
                    continue
                score = round(float(r[k]) * mx / 100, 2) if r else None
                out.append({"student_key": str(sid), "student_name": studs[sid], "work_key": str(tid),
                            "work_name": tasks[tid], "work_order": float(tid), "criterion": LABELS[k],
                            "score": score, "max": mx})
    return out

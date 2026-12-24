"""Demo data: made-up attempts that fill the empty gradebook cells of students the teacher picked.

Each demo attempt has test results, rubric scores, remarks and a date, so every page (gradebook, attention, analytics,
AI-GradeAnalytics, task statistics, progress) has something to show. Markers that tell demo data apart and let it be
removed: submissions.code_hash starts with "demo:", reviews.mode and hints.mode = "demo", grades.teacher = "demo" (the
first version wrote plain grades; they are replaced on the next fill).

A cell with a real result is never touched, a later real submission takes over by itself, and demo attempts do not
count towards the attempt limit. No emails are sent and the AI is not called.
"""
from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone

from . import grading, rubric
from .db import DB
from .tags import label

DEMO = "demo"
MARK = "demo:%"       # LIKE pattern for submissions.code_hash
DAYS = 56             # attempts are spread over the last eight weeks
CHUNK = 200           # rows per INSERT: the database is a network round trip away
CODE = "# Демо-решение: создано кнопкой «Демо-данные», студент его не писал\n"

# Level at the first and at the last task: strong, steady, clearly growing, clearly falling, weak students. The order
# makes even a small group varied. Analytics calls it a trend from 2 points per task, hence the wide ranges.
PROFILES = [(88, 95), (74, 84), (28, 99), (99, 28), (70, 78), (32, 40), (80, 91), (60, 72)]
CORRECTNESS_TAGS = ["no_edge_case_empty", "wrong_condition", "off_by_one", "wrong_answer"]
QUALITY_TAGS = ["inefficient", "deep_nesting", "long_function"]
STYLE_TAGS = ["missing_docstring", "naming", "long_lines"]


def overview(db: DB, group: str | None = None) -> list[dict]:
    """Students with the number of cells to fill and of demo results; linked = has an email or an account, probably real."""
    data = grading.load(db, group=group)
    empty: dict[int, int] = {}
    for (sid, _), c in data["cells"].items():
        if c["attempts"] == 0 and (c["final"] is None or c["demo"]):
            empty[sid] = empty.get(sid, 0) + 1
    demo: dict[int, set[int]] = {}
    for r in db.all("SELECT student_id, task_id FROM submissions WHERE code_hash LIKE :m "
                    "UNION SELECT student_id, task_id FROM grades WHERE teacher = :d", m=MARK, d=DEMO):
        demo.setdefault(r["student_id"], set()).add(r["task_id"])
    accounts = {r["student_id"] for r in db.all("SELECT student_id FROM users WHERE student_id IS NOT NULL")}
    return [{"id": s["id"], "name": s["name"], "group_name": s["group_name"], "empty": empty.get(s["id"], 0),
             "demo": len(demo.get(s["id"], ())), "linked": bool(s.get("email")) or s["id"] in accounts}
            for s in data["students"]]


def _insert(db: DB, table: str, rows: list[dict]) -> None:
    """Multi-row INSERT; ids follow the order of rows."""
    if not rows:
        return
    cols = list(rows[0])
    for start in range(0, len(rows), CHUNK):
        part = rows[start:start + CHUNK]
        values = ", ".join("(" + ", ".join(f":{c}_{i}" for c in cols) + ")" for i in range(len(part)))
        db.run(f"INSERT INTO {table}({', '.join(cols)}) VALUES {values}",
               {f"{c}_{i}": r[c] for i, r in enumerate(part) for c in cols})


def _clamp(x: float) -> float:
    return round(max(0.0, min(100.0, x)), 1)


def _attempt(task: dict, level: float, weak: str, rng: random.Random) -> tuple[list[dict], dict]:
    """Test results and a review that agree with each other: correctness is the share of passed tests."""
    tests = task["tests"]
    n_pass = round(len(tests) * min(1.0, max(0.0, level) / 90))
    # Edge cases fail first.
    order = sorted(range(len(tests)), key=lambda i: (tests[i].get("kind") == "edge", rng.random()))
    passed = set(order[:n_pass])
    results = [{"args": t["args"], "expected": t.get("expected"), "actual": t.get("expected") if i in passed else None,
                "passed": i in passed, "error": None, "kind": t.get("kind", "basic")} for i, t in enumerate(tests)]
    scores = {k: _clamp(level + rng.gauss(2, 4) - (13 if k == weak else 0)) for k in ("edge_cases", "quality", "style")}
    scores["correctness"] = round(100 * n_pass / len(tests), 1) if tests else _clamp(level)
    total, weights = rubric.final_score(scores, {}, rubric.normalize(task.get("rubric")))

    tags = []
    if n_pass < len(tests):
        tags.append(rng.choice(CORRECTNESS_TAGS))
    if scores["quality"] < 72:
        tags.append(rng.choice(QUALITY_TAGS))
    if scores["style"] < 78:
        tags.append(rng.choice(STYLE_TAGS))
    issues = [{"severity": "error" if t in CORRECTNESS_TAGS else "info", "line": None, "tag": t,
               "message": f"{label(t)} (демо-замечание)"} for t in tags]
    return results, {**scores, "score": total, "weights_json": json.dumps(weights), "error_tags_json": json.dumps(tags),
                     "issues_json": json.dumps(issues, ensure_ascii=False),
                     "summary": f"Демо-данные. Пройдено тестов: {n_pass}/{len(tests)}."}


def fill(db: DB, student_ids: list[int], rng: random.Random | None = None, now: datetime | None = None) -> int:
    """Attempts for every empty cell of the picked students. Returns the number of cells filled."""
    rng = rng or random.Random()
    now = now or datetime.now(timezone.utc)
    picked = set(student_ids)
    data = grading.load(db)
    tasks = {t["id"]: t for t in data["tasks"]}
    old = [(sid, tid) for (sid, tid), c in data["cells"].items() if sid in picked and c["demo"]]
    if old:
        db.run("DELETE FROM grades WHERE teacher = :d AND student_id = :s",
               [{"d": DEMO, "s": sid} for sid in sorted({sid for sid, _ in old})])
    run = uuid.uuid4().hex[:12]
    subs, reviews, hints, cells = [], [], [], 0
    # Some tasks are harder for everyone; the same on every fill.
    ease = {tid: max(-14.0, min(8.0, random.Random(tid).gauss(0, 7))) for tid in tasks}

    for n, sid in enumerate(sorted(s["id"] for s in data["students"] if s["id"] in picked)):
        mine = sorted(tid for (s, tid) in data["cells"] if s == sid)
        start, end = PROFILES[n % len(PROFILES)]
        weak = rng.choice(["edge_cases", "quality", "style"])
        # Continue after the student's real work, so that the history stays in order.
        since = now - timedelta(days=DAYS)
        real = [d for tid in mine if (d := grading.parse_utc(data["cells"][(sid, tid)]["submitted_at"]))]
        if real and max(real) < now - timedelta(days=7):
            since = max(since, max(real) + timedelta(days=1))
        step = (now - since) / (len(mine) + 1)
        for k, tid in enumerate(mine):
            c, task = data["cells"][(sid, tid)], tasks[tid]
            if c["attempts"] or (c["final"] is not None and not c["demo"]):
                continue
            cells += 1
            share = k / max(1, len(mine) - 1)
            edge_of_course = k in (0, len(mine) - 1)  # little noise where the change over the course is measured
            level = start + (end - start) * share - 2 * ((task.get("difficulty") or 1) - 1) \
                + (rng.gauss(0, 1.5) if edge_of_course else ease[tid] + rng.gauss(0, 5))
            tries = 1 if level >= 88 else rng.choice([1, 2, 2, 3] if level >= 65 else [2, 3, 3])
            tries = min(tries, task.get("max_attempts") or tries)
            when = since + step * (k + 1) - timedelta(minutes=rng.randint(0, 600))
            for a in range(tries):
                results, review = _attempt(task, level - 14 * (tries - 1 - a), weak, rng)
                at = (when + timedelta(minutes=25 * a)).strftime("%Y-%m-%d %H:%M:%S")
                key = f"{DEMO}:{run}:{len(subs)}"
                subs.append({"task_id": tid, "student_id": sid, "code": CODE, "tests_passed": sum(r["passed"] for r in results),
                             "tests_total": len(results), "code_hash": key, "created_at": at,
                             "test_results_json": json.dumps(results, ensure_ascii=False, default=str)})
                reviews.append({"submission_id": key, "mode": DEMO, "created_at": at, **review})
            if level < 75 and rng.random() < 0.3 and not c["hints"]:
                hints.append({"student_id": sid, "task_id": tid, "text": "Демо-подсказка", "mode": DEMO})

    _insert(db, "submissions", subs)
    ids = {r["code_hash"]: r["id"] for r in db.all("SELECT id, code_hash FROM submissions WHERE code_hash LIKE :m",
                                                    m=f"{DEMO}:{run}:%")}
    for r in reviews:
        r["submission_id"] = ids[r["submission_id"]]
    _insert(db, "reviews", reviews)
    _insert(db, "hints", hints)
    return cells


def clear(db: DB, group: str | None = None) -> int:
    """Removes demo data only. Returns the number of cells that had it."""
    n = sum(s["demo"] for s in overview(db, group))
    params: dict = {"d": DEMO, "m": MARK}
    of_group = ""
    if group:
        of_group = " AND student_id IN (SELECT id FROM students WHERE group_name = :g)"
        params["g"] = group
    p = {k: v for k, v in params.items() if k != "d"}
    q = {k: v for k, v in params.items() if k != "m"}
    db.run(f"DELETE FROM reviews WHERE submission_id IN (SELECT id FROM submissions WHERE code_hash LIKE :m{of_group})", p)
    db.run(f"DELETE FROM submissions WHERE code_hash LIKE :m{of_group}", p)
    db.run(f"DELETE FROM hints WHERE mode = :d{of_group}", q)
    db.run(f"DELETE FROM grades WHERE teacher = :d{of_group}", q)
    return n

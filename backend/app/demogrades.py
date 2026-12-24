"""Demo grades: made-up scores that fill the empty gradebook cells of students the teacher picked.

They live in the grades table with teacher = DEMO, so they can be told apart and removed. A demo grade never replaces
an existing result, is ignored once the student submits (see grading.load) and stops being demo when edited by hand.
No emails are sent.
"""
from __future__ import annotations

import random

from . import grading
from .db import DB

DEMO = "demo"
COMMENT = "Демо-данные"


def overview(db: DB, group: str | None = None) -> list[dict]:
    """Students with the number of empty cells and demo grades; linked = has an email or an account, probably a real person."""
    data = grading.load(db, group=group)
    empty: dict[int, int] = {}
    for (sid, _), c in data["cells"].items():
        if c["final"] is None:
            empty[sid] = empty.get(sid, 0) + 1
    demo = {r["student_id"]: r["n"] for r in db.all(
        "SELECT student_id, COUNT(*) AS n FROM grades WHERE teacher = :d GROUP BY student_id", d=DEMO)}
    accounts = {r["student_id"] for r in db.all("SELECT student_id FROM users WHERE student_id IS NOT NULL")}
    return [{"id": s["id"], "name": s["name"], "group_name": s["group_name"], "empty": empty.get(s["id"], 0),
             "demo": demo.get(s["id"], 0), "linked": bool(s.get("email")) or s["id"] in accounts}
            for s in data["students"]]


def fill(db: DB, student_ids: list[int], rng: random.Random | None = None) -> int:
    """Each student gets a steady ability; harder tasks score lower. Returns the number of grades written."""
    rng = rng or random.Random()
    data = grading.load(db)
    tasks = {t["id"]: t for t in data["tasks"]}
    ability = {sid: rng.uniform(55, 95) for sid in set(student_ids)}
    rows = []
    for (sid, tid), c in data["cells"].items():
        if sid not in ability or c["final"] is not None:
            continue
        score = ability[sid] - 6 * ((tasks[tid].get("difficulty") or 1) - 1) + rng.gauss(0, 7)
        rows.append({"s": sid, "t": tid, "score": round(max(0, min(100, score))), "c": COMMENT, "who": DEMO})
    if rows:
        db.run("INSERT INTO grades(student_id, task_id, score, comment, teacher, updated_at) "
               "VALUES (:s, :t, :score, :c, :who, CURRENT_TIMESTAMP) ON CONFLICT (student_id, task_id) DO NOTHING", rows)
    return len(rows)


def clear(db: DB, group: str | None = None) -> int:
    where, params = "teacher = :d", {"d": DEMO}
    if group:
        where += " AND student_id IN (SELECT id FROM students WHERE group_name = :g)"
        params["g"] = group
    n = db.scalar(f"SELECT COUNT(*) FROM grades WHERE {where}", **params)
    db.run(f"DELETE FROM grades WHERE {where}", params)
    return n

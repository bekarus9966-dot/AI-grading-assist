"""Final grades: latest AI-reviewed attempt − hint penalty, unless the teacher set the grade by hand.

Shared by the gradebook (teacher), its export and the student's own progress page.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .db import DB, row_to_dict

HINT_PENALTY = 5   # points off the automatic score per hint taken
MAX_HINTS = 3      # hints a student may take per task


def parse_utc(value) -> datetime | None:
    """Timestamps from the DB are naive UTC; deadlines are ISO strings with Z."""
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def is_past(deadline) -> bool:
    d = parse_utc(deadline)
    return bool(d and datetime.now(timezone.utc) > d)


def applies_to(task: dict, group: str | None) -> bool:
    """A task assigned to a group is visible only to that group; NULL means everyone."""
    return not task.get("group_name") or task["group_name"] == group


def load(db: DB, group: str | None = None, student_id: int | None = None) -> dict:
    """Students, published tasks and one grade cell per (student, task)."""
    where, params = [], {}
    if group:
        where.append("group_name = :g")
        params["g"] = group
    if student_id:
        where.append("id = :sid")
        params["sid"] = student_id
    students = db.all("SELECT * FROM students" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY name", **params)
    tasks = [row_to_dict(t) for t in db.all("SELECT * FROM tasks WHERE published = 1 ORDER BY id")]
    if not students or not tasks:
        return {"students": students, "tasks": tasks, "cells": {}}

    ids = {s["id"] for s in students}
    latest = {}
    for r in db.all(
        "SELECT s.id, s.student_id, s.task_id, s.created_at, s.tests_passed, s.tests_total, r.score, r.mode "
        "FROM submissions s JOIN reviews r ON r.id = (SELECT MAX(id) FROM reviews WHERE submission_id = s.id) "
        "WHERE s.id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id)"
    ):
        if r["student_id"] in ids:
            latest[(r["student_id"], r["task_id"])] = r
    attempts = {(r["student_id"], r["task_id"]): r["n"] for r in db.all(
        "SELECT student_id, task_id, COUNT(*) AS n FROM submissions GROUP BY student_id, task_id")}
    hints = {(r["student_id"], r["task_id"]): r["n"] for r in db.all(
        "SELECT student_id, task_id, COUNT(*) AS n FROM hints GROUP BY student_id, task_id")}
    # A demo grade (demogrades.py) must not hide the result of a real submission.
    overrides = {(r["student_id"], r["task_id"]): r for r in db.all("SELECT * FROM grades")
                 if r["teacher"] != "demo" or (r["student_id"], r["task_id"]) not in latest}

    tasks_by_id = {t["id"]: t for t in tasks}
    cells = {}
    for st in students:
        for t in tasks:
            if not applies_to(t, st["group_name"]):
                continue
            key = (st["id"], t["id"])
            cells[key] = cell(tasks_by_id[t["id"]], latest.get(key), attempts.get(key, 0), hints.get(key, 0), overrides.get(key))
    return {"students": students, "tasks": tasks, "cells": cells}


def cell(task: dict, last: dict | None, attempts: int, hints: int, override: dict | None) -> dict:
    auto = round(float(last["score"]), 1) if last else None
    penalty = min(hints, MAX_HINTS) * HINT_PENALTY if auto is not None else 0
    submitted = parse_utc(last["created_at"]) if last else None
    deadline = parse_utc(task.get("deadline"))
    final = float(override["score"]) if override else (max(0.0, auto - penalty) if auto is not None else None)
    return {
        "auto": auto,
        "hints": hints,
        "penalty": penalty,
        "override": float(override["score"]) if override else None,
        "demo": bool(override and override["teacher"] == "demo"),
        "comment": override["comment"] if override else "",
        "final": round(final, 1) if final is not None else None,
        "attempts": attempts,
        "max_attempts": task.get("max_attempts"),
        "late": bool(submitted and deadline and submitted > deadline),
        "missing": last is None and bool(deadline) and is_past(task.get("deadline")),
        "submitted_at": submitted.strftime("%Y-%m-%dT%H:%M:%SZ") if submitted else None,
        "submission_id": last["id"] if last else None,
        "tests": f"{last['tests_passed']}/{last['tests_total']}" if last else None,
    }


def student_summary(cells: list[dict]) -> dict:
    graded = [c["final"] for c in cells if c["final"] is not None]
    return {
        "assigned": len(cells),
        "done": len(graded),
        "mean": round(sum(graded) / len(graded), 1) if graded else None,
        "late": sum(1 for c in cells if c["late"]),
        "missing": sum(1 for c in cells if c["missing"]),
    }


def gradebook(db: DB, group: str | None = None) -> dict:
    from .adaptive import assess  # adaptive builds on this module

    data = load(db, group=group)
    tasks_by_id = {t["id"]: t for t in data["tasks"]}
    rows = []
    for st in data["students"]:
        cells = {t["id"]: data["cells"][(st["id"], t["id"])] for t in data["tasks"] if (st["id"], t["id"]) in data["cells"]}
        lvl = assess([(tasks_by_id[k], c) for k, c in cells.items()])
        rows.append({"student": st, "cells": {str(k): v for k, v in cells.items()}, "summary": student_summary(list(cells.values())),
                     "level": {k: lvl[k] for k in ("level", "label", "reason")}})
    # Every task assigned to someone in the view; "activity" (students who submitted or were graded by hand)
    # lets the page narrow the columns without hiding tasks the teacher wants to grade.
    activity: dict[int, int] = {}
    for (_, tid), c in data["cells"].items():
        if c["attempts"] or c["override"] is not None:
            activity[tid] = activity.get(tid, 0) + 1
    shown = [t for t in data["tasks"] if any((st["id"], t["id"]) in data["cells"] for st in data["students"])]
    tasks = [{**{k: t[k] for k in ("id", "title", "topic", "deadline", "max_attempts", "group_name", "difficulty")},
              "activity": activity.get(t["id"], 0)} for t in shown]
    return {"tasks": tasks, "rows": rows, "hint_penalty": HINT_PENALTY}

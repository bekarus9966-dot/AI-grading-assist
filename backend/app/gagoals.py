"""Goals from AI-GradeAnalytics recommendations: a task assigned to a student with a target for one criterion.

A goal is checked automatically when the student's attempt at the task is reviewed: the criterion's 0–100 score in
the latest review is the result (for the platform that is exactly the criterion's percentage, since obtained points =
score × weight / 100 out of weight). Students from an uploaded file are linked to platform students by name; an
unlinked goal is closed by the teacher by hand.

Statuses: open → met (result ≥ target) or missed (result < target). A missed goal is checked again on a later
attempt; a met goal stays met.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .db import row_to_dict
from .rubric import LABELS, STANDARD

STATUS_LABEL = {"open": "в работе", "met": "достигнута", "missed": "не достигнута"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def criterion_key(criterion: str) -> str | None:
    """Rubric field for a criterion label (case and spaces ignored); None if it is not a rubric criterion."""
    norm = " ".join(criterion.lower().split())
    for k in STANDARD:
        if " ".join(LABELS[k].lower().split()) == norm or k == norm:
            return k
    return None


def link_student(db, source: str, student_key: str, student_name: str) -> int | None:
    if source == "platform":
        try:
            sid = int(student_key)
        except ValueError:
            return None
        return sid if db.one("SELECT id FROM students WHERE id = :id", id=sid) else None
    norm = " ".join(student_name.lower().split())
    for r in db.all("SELECT id, name FROM students"):
        if " ".join(r["name"].lower().split()) == norm:
            return r["id"]
    return None


def status_of(result: float, target: float) -> str:
    return "met" if result >= target else "missed"


def create(db, g: dict) -> dict:
    sid = link_student(db, g["source"], g["student_key"], g["student_name"])
    gid = db.insert(
        "INSERT INTO ga_goals(source, dataset_id, student_key, student_name, student_id, task_id, criterion, "
        "baseline_pct, target_pct, note) VALUES (:source, :dataset_id, :student_key, :student_name, :sid, :task_id, "
        ":criterion, :baseline_pct, :target_pct, :note)", **{**g, "sid": sid})
    return get(db, gid)


def get(db, gid: int) -> dict | None:
    rows = _select(db, "g.id = :id", id=gid)
    return rows[0] if rows else None


def _select(db, where: str, **params) -> list[dict]:
    rows = db.all(
        "SELECT g.*, t.title AS task_title, t.published AS task_published, st.name AS linked_name, st.group_name "
        "FROM ga_goals g LEFT JOIN tasks t ON t.id = g.task_id LEFT JOIN students st ON st.id = g.student_id "
        f"WHERE {where} ORDER BY g.id DESC", **params)
    out = []
    for r in rows:
        d = row_to_dict(r)
        d["status_label"] = STATUS_LABEL.get(d["status"], d["status"])
        d["auto"] = d["student_id"] is not None and criterion_key(d["criterion"]) is not None
        for k in ("created_at", "checked_at"):
            if d.get(k) is not None:
                d[k] = str(d[k])
        out.append(d)
    return out


def listing(db, source: str | None = None, dataset_id: int | None = None, student_id: int | None = None) -> list[dict]:
    where, params = ["1 = 1"], {}
    if source:
        where.append("g.source = :src")
        params["src"] = source
    if dataset_id:
        where.append("g.dataset_id = :ds")
        params["ds"] = dataset_id
    if student_id is not None:
        where.append("g.student_id = :sid")
        params["sid"] = student_id
    return _select(db, " AND ".join(where), **params)


def set_result(db, gid: int, result: float) -> dict | None:
    g = db.one("SELECT target_pct FROM ga_goals WHERE id = :id", id=gid)
    if g is None:
        return None
    db.run("UPDATE ga_goals SET result_pct = :r, status = :s, checked_at = :t WHERE id = :id",
           {"r": result, "s": status_of(result, float(g["target_pct"])), "t": _now(), "id": gid})
    return get(db, gid)


def check_submission(db, submission_id: int) -> int:
    """Called after a review is saved. Returns how many goals were updated."""
    sub = db.one("SELECT student_id, task_id FROM submissions WHERE id = :id", id=submission_id)
    if sub is None:
        return 0
    goals = db.all("SELECT id, criterion, target_pct FROM ga_goals WHERE student_id = :s AND task_id = :t "
                   "AND status != 'met'", s=sub["student_id"], t=sub["task_id"])
    if not goals:
        return 0
    rv = db.one("SELECT correctness, edge_cases, quality, style, score FROM reviews WHERE submission_id = :id "
                "ORDER BY id DESC LIMIT 1", id=submission_id)
    if rv is None:
        return 0
    n = 0
    for g in goals:
        k = criterion_key(g["criterion"])
        if k is None:
            continue
        result = round(float(rv[k]), 1)
        db.run("UPDATE ga_goals SET result_pct = :r, status = :s, submission_id = :sub, checked_at = :t WHERE id = :id",
               {"r": result, "s": status_of(result, float(g["target_pct"])), "sub": submission_id, "t": _now(),
                "id": g["id"]})
        n += 1
    return n

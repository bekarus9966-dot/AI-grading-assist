"""Per-task analytics for the teacher: how hard a task really is and where students stumble.

- Real difficulty is estimated from the class's results (mean final grade and attempts per student) once at least
  MIN_GRADED students are graded, and compared with the difficulty the teacher set.
- Failing tests: the tests that the latest attempts fail most often (share of attempts), basic and edge alike.
- Heatmap: mean final grade per group and topic.
"""
from __future__ import annotations

import json

from . import grading

MIN_GRADED = 3
PASS = 60
TOP_TESTS = 3
MIN_FAIL_SHARE = 0.2


def estimate(mean: float, attempts: float) -> int:
    if mean >= 80 and attempts <= 2:
        return 1
    if mean < 55 or attempts >= 4:
        return 3
    return 2


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def compute(db, group: str | None = None) -> dict:
    data = grading.load(db, group=group)
    students = {s["id"]: s for s in data["students"]}
    by_task: dict[int, list[tuple[int, dict]]] = {}
    for (sid, tid), c in data["cells"].items():
        by_task.setdefault(tid, []).append((sid, c))

    # Test outcomes of the latest attempt per (student, task).
    fails: dict[int, dict[str, dict]] = {}
    for r in db.all("SELECT student_id, task_id, test_results_json FROM submissions "
                    "WHERE id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id)"):
        if r["student_id"] not in students:
            continue
        try:
            results = json.loads(r["test_results_json"] or "[]")
        except ValueError:
            continue
        per = fails.setdefault(r["task_id"], {})
        for t in results:
            key = json.dumps([t.get("args"), t.get("kind")], ensure_ascii=False, default=str)
            slot = per.setdefault(key, {"args": t.get("args"), "expected": t.get("expected"), "kind": t.get("kind", "basic"),
                                        "fails": 0, "total": 0, "errors": {}})
            slot["total"] += 1
            if not t.get("passed"):
                slot["fails"] += 1
                if t.get("error"):
                    name = str(t["error"]).split(":", 1)[0][:40]
                    slot["errors"][name] = slot["errors"].get(name, 0) + 1

    tasks = []
    for t in data["tasks"]:
        cells = by_task.get(t["id"], [])
        if not cells:
            continue
        cs = [c for _, c in cells]
        finals = [c["final"] for c in cs if c["final"] is not None]
        tried = [c for c in cs if c["attempts"]]
        attempts = _mean([float(c["attempts"]) for c in tried])
        mean = _mean(finals)
        est = estimate(mean, attempts or 1) if mean is not None and len(finals) >= MIN_GRADED else None
        top = sorted((s for s in fails.get(t["id"], {}).values() if s["total"] and s["fails"] / s["total"] >= MIN_FAIL_SHARE),
                     key=lambda s: (-s["fails"] / s["total"], -s["fails"]))[:TOP_TESTS]
        tasks.append({
            "task": {k: t.get(k) for k in ("id", "title", "topic", "difficulty", "deadline", "group_name")},
            "assigned": len(cs),
            "submitted": len(tried),
            "graded": len(finals),
            "mean": mean,
            "pass_rate": round(100 * sum(1 for f in finals if f >= PASS) / len(finals)) if finals else None,
            "attempts": attempts,
            "hints": sum(c["hints"] for c in cs),
            "late": sum(1 for c in cs if c["late"]),
            "missing": sum(1 for c in cs if c["missing"]),
            "estimated_difficulty": est,
            "mismatch": est is not None and est != t.get("difficulty"),
            "failing_tests": [{"args": s["args"], "expected": s["expected"], "kind": s["kind"],
                               "share": round(100 * s["fails"] / s["total"]), "fails": s["fails"], "total": s["total"],
                               "error": max(s["errors"], key=s["errors"].get) if s["errors"] else None} for s in top],
        })

    # Group × topic heatmap.
    acc: dict[str, dict[str, list[float]]] = {}
    tasks_by_id = {t["id"]: t for t in data["tasks"]}
    for (sid, tid), c in data["cells"].items():
        if c["final"] is None:
            continue
        g = students[sid]["group_name"]
        acc.setdefault(g, {}).setdefault(tasks_by_id[tid]["topic"], []).append(c["final"])
    groups = sorted(acc)
    topics = sorted({tp for g in acc.values() for tp in g}, key=lambda s: s.lower())
    heat = {g: {tp: {"mean": _mean(xs), "n": len(xs)} for tp, xs in acc[g].items()} for g in groups}
    return {"tasks": tasks, "heatmap": {"groups": groups, "topics": topics, "cells": heat},
            "thresholds": {"pass": PASS, "min_graded": MIN_GRADED}}

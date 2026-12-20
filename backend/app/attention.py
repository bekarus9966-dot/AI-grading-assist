"""Teacher overview: what needs a look now, gathered from every course table in one pass.

Kinds, most urgent first:
- question    — the last comment on a submission is the student's (waiting for an answer);
- no_ai       — the latest attempt was graded without the AI (it failed); the review can be re-run;
- low         — latest attempt in the last RECENT_DAYS scored below LOW_SCORE and has no manual grade;
- similar     — two recent latest attempts on a task are nearly identical;
- deadline    — a deadline within SOON_HOURS and students who have not submitted;
- missed      — a deadline passed within RECENT_DAYS and students who never submitted;
- support     — AI-GradeAnalytics on the platform's criterion scores: rule R1/R2 fired, or the trend forecast for
                the next task is below the pass threshold;
- goal        — a goal from a recommendation was checked within RECENT_DAYS (met or missed).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import grading, similarity

RECENT_DAYS = 14
LOW_SCORE = 50
SOON_HOURS = 72
SIMILAR = 0.9
MAX_SIMILARITY_SUBS = 80  # pairwise comparison is quadratic; large tasks are left to the similarity tab
NAMES_SHOWN = 8


def _recent(ts, now: datetime, days: int = RECENT_DAYS) -> bool:
    t = grading.parse_utc(ts)
    return bool(t and now - t <= timedelta(days=days))


def collect(db, group: str | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    data = grading.load(db, group=group)
    students = {s["id"]: s for s in data["students"]}
    tasks = {t["id"]: t for t in data["tasks"]}
    items: list[dict] = []

    def ref(sid: int, tid: int) -> dict:
        return {"student": {k: students[sid][k] for k in ("id", "name", "group_name")},
                "task": {k: tasks[tid][k] for k in ("id", "title")}}

    # Questions: the student wrote last.
    for r in db.all(
        "SELECT c.submission_id, c.text, c.line, c.created_at, s.student_id, s.task_id FROM comments c "
        "JOIN submissions s ON s.id = c.submission_id "
        "WHERE c.author_role = 'student' AND c.id = (SELECT MAX(id) FROM comments WHERE submission_id = c.submission_id) "
        "ORDER BY c.id DESC LIMIT 50"
    ):
        if r["student_id"] in students and r["task_id"] in tasks:
            items.append({"kind": "question", "submission_id": r["submission_id"], "at": str(r["created_at"]),
                          "text": r["text"][:300], "line": r["line"], **ref(r["student_id"], r["task_id"])})

    # Latest attempts that fell back to heuristics.
    for r in db.all(
        "SELECT s.id, s.student_id, s.task_id, s.created_at, rv.score FROM submissions s "
        "JOIN reviews rv ON rv.id = (SELECT MAX(id) FROM reviews WHERE submission_id = s.id) "
        "WHERE s.id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id) "
        "AND rv.mode = 'heuristic' AND rv.fallback_reason IS NOT NULL AND s.review_state = 'done'"
    ):
        if r["student_id"] in students and r["task_id"] in tasks and _recent(r["created_at"], now):
            items.append({"kind": "no_ai", "submission_id": r["id"], "at": str(r["created_at"]),
                          "score": round(float(r["score"]), 1), **ref(r["student_id"], r["task_id"])})

    # Low results without a manual grade.
    for (sid, tid), c in data["cells"].items():
        if c["override"] is None and c["auto"] is not None and c["final"] is not None and c["final"] < LOW_SCORE \
                and _recent(c["submitted_at"], now):
            items.append({"kind": "low", "submission_id": c["submission_id"], "at": c["submitted_at"],
                          "score": c["final"], "attempts": c["attempts"], "max_attempts": c["max_attempts"], **ref(sid, tid)})

    # Nearly identical recent solutions.
    latest_by_task: dict[int, list[dict]] = {}
    for r in db.all(
        "SELECT s.id, s.student_id, s.task_id, s.code, s.created_at FROM submissions s "
        "WHERE s.id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id)"
    ):
        if r["student_id"] in students and r["task_id"] in tasks:
            latest_by_task.setdefault(r["task_id"], []).append(r)
    for tid, subs in latest_by_task.items():
        if len(subs) < 2 or len(subs) > MAX_SIMILARITY_SUBS or not any(_recent(s["created_at"], now) for s in subs):
            continue
        for p in similarity.similar_pairs(subs, tasks[tid].get("starter_code", ""), threshold=SIMILAR)[:5]:
            a, b = p["a"], p["b"]
            if not (_recent(a["created_at"], now) or _recent(b["created_at"], now)):
                continue
            items.append({"kind": "similar", "similarity": p["similarity"], "at": str(max(str(a["created_at"]), str(b["created_at"]))),
                          "task": {"id": tid, "title": tasks[tid]["title"]},
                          "students": [{k: students[x["student_id"]][k] for k in ("id", "name", "group_name")} for x in (a, b)],
                          "submission_ids": [a["id"], b["id"]]})

    # Deadlines: soon (not submitted yet) and recently missed.
    for t in tasks.values():
        due = grading.parse_utc(t.get("deadline"))
        if not due:
            continue
        soon = now < due <= now + timedelta(hours=SOON_HOURS)
        missed = due <= now and now - due <= timedelta(days=RECENT_DAYS)
        if not (soon or missed):
            continue
        waiting = [students[sid] for (sid, tid), c in data["cells"].items() if tid == t["id"] and c["attempts"] == 0
                   and c["override"] is None]
        assigned = sum(1 for (_, tid) in data["cells"] if tid == t["id"])
        if waiting:
            items.append({"kind": "deadline" if soon else "missed", "task": {"id": t["id"], "title": t["title"]},
                          "deadline": t["deadline"], "at": t["deadline"], "count": len(waiting), "assigned": assigned,
                          "names": sorted(s["name"] for s in waiting)[:NAMES_SHOWN]})

    # AI-GradeAnalytics: support rules and the forecast over the four rubric criteria.
    from . import gagoals, gradeanalytics as ga
    a = ga.compute(ga.platform_records(db, group))
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for s in a["students"]:
        f = s["forecast"]
        sid = int(s["key"])
        if sid not in students or not (s["support"] or (f and f["risk"] and s["counted_works"] >= 2)):
            continue
        items.append({"kind": "support", "at": stamp, "student": {k: students[sid][k] for k in ("id", "name", "group_name")},
                      "rules": [{"rule": h["rule"], "text": h["text"]} for h in s["support"]],
                      "last": s["last"], "delta": s["delta"], "forecast": f})
    for g in gagoals.listing(db, "platform") + gagoals.listing(db, "upload"):
        if g["status"] == "open" or g["student_id"] not in students or not _recent(g["checked_at"], now):
            continue
        items.append({"kind": "goal", "at": g["checked_at"], "goal_id": g["id"], "status": g["status"],
                      "criterion": g["criterion"], "target": g["target_pct"], "result": g["result_pct"],
                      "baseline": g["baseline_pct"], "submission_id": g["submission_id"],
                      "student": {k: students[g["student_id"]][k] for k in ("id", "name", "group_name")},
                      "task": {"id": g["task_id"], "title": g["task_title"] or ""}})

    order = {"question": 0, "no_ai": 1, "low": 2, "support": 3, "goal": 4, "similar": 5, "deadline": 6, "missed": 7}
    items.sort(key=lambda i: (order[i["kind"]], -(grading.parse_utc(i.get("at")) or now).timestamp()))
    counts: dict[str, int] = {}
    for i in items:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    return {"items": items, "counts": counts, "thresholds": {"low": LOW_SCORE, "similar": round(SIMILAR * 100),
                                                                 "pass": a["thresholds"]["pass"]}}

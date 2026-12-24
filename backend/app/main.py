"""AI-CodeAssess API."""
from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import adaptive, analytics, demogrades, grading, insights, llm, notify, oulad, reviewer, uploads
from .auth import AUTH_ENABLED, CurrentUser, current_user, require_teacher
from .routes import router as course_router, student_group, task_for
from .ga_api import router as ga_router
from . import gagoals
from .db import IS_PG, init_db, row_to_dict, session
from .settings import csv_env
from .tags import label

logging.basicConfig(level=logging.INFO)
MAX_UPLOAD = 25 * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI-CodeAssess", version="0.2.0", lifespan=lifespan)
# Frontend on another origin (e.g. Netlify) → list it in CORS_ORIGINS.
app.add_middleware(
    CORSMiddleware,
    allow_origins=csv_env("CORS_ORIGINS") or ["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],  # file name of gradebook exports
)
app.include_router(course_router)
app.include_router(ga_router)


# ------------------------------------------------------------------ meta
@app.api_route("/api/health", methods=["GET", "HEAD"])
def health():
    # Touches the database too: the keepalive ping that wakes Render also keeps Supabase from pausing.
    try:
        with session() as db:
            db.scalar("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "llm": llm.status(), "oulad_mode": oulad.meta()["mode"],
            "database": "postgres" if IS_PG else "sqlite", "database_ok": db_ok, "auth_enabled": AUTH_ENABLED}


@app.get("/api/me")
def me(user: CurrentUser = Depends(current_user)):
    with session() as db:
        group = student_group(db, user.student_id)
        st = db.one("SELECT notify FROM students WHERE id = :id", id=user.student_id) if user.student_id else None
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role,
            "student_id": user.student_id, "group_name": group, "auth_enabled": AUTH_ENABLED,
            "notify": bool(st["notify"]) if st else None, "email_enabled": notify.enabled()}


class NotifyIn(BaseModel):
    notify: bool


@app.put("/api/me/notify")
def set_notify(body: NotifyIn, user: CurrentUser = Depends(current_user)):
    sid = _own_student_id(user)
    with session() as db:
        db.run("UPDATE students SET notify = :n WHERE id = :id", {"n": 1 if body.notify else 0, "id": sid})
    return {"notify": body.notify}


# ------------------------------------------------------------------ tasks & students
@app.get("/api/tasks")
def list_tasks(user: CurrentUser = Depends(current_user)):
    """Teachers see every task; students only published tasks assigned to their group (or to everyone)."""
    with session() as db:
        tasks = [row_to_dict(r) for r in db.all("SELECT * FROM tasks ORDER BY difficulty, id")]
        if user.is_teacher:
            # Usage at a glance for the task list: attempts, students who tried, mean of their latest score.
            stats = {r["task_id"]: r for r in db.all(
                "SELECT s.task_id, COUNT(*) AS attempts, COUNT(DISTINCT s.student_id) AS students FROM submissions s GROUP BY s.task_id")}
            means = {r["task_id"]: r["mean"] for r in db.all(
                "SELECT s.task_id, AVG(r.score) AS mean FROM submissions s "
                "JOIN reviews r ON r.id = (SELECT MAX(id) FROM reviews WHERE submission_id = s.id) "
                "WHERE s.id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id) GROUP BY s.task_id")}
            return [{**t, "stats": {"attempts": stats.get(t["id"], {}).get("attempts", 0),
                                    "students": stats.get(t["id"], {}).get("students", 0),
                                    "mean": round(float(means[t["id"]]), 1) if means.get(t["id"]) is not None else None}}
                    for t in tasks]
        group = student_group(db, user.student_id)
        # Adaptive: mark the tasks picked for this student's level (see adaptive.py).
        picks = {x["task_id"]: x["reason"] for x in adaptive.for_student(db, user.student_id)["next"]} if user.student_id else {}
    return [{**t, "recommended": picks.get(t["id"])} for t in tasks if t["published"] and grading.applies_to(t, group)]


@app.get("/api/students")
def list_students(_: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return db.all("SELECT * FROM students ORDER BY name")


class StudentIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    group_name: str = Field(default="ПИ-21", max_length=40)


@app.post("/api/students")
def create_student(body: StudentIn, _: CurrentUser = Depends(require_teacher)):
    name, group = body.name.strip(), body.group_name.strip()
    with session() as db:
        sid = db.insert("INSERT INTO students(name, group_name) VALUES (:n, :g)", n=name, g=group)
    return {"id": sid, "name": name, "group_name": group}


# ------------------------------------------------------------------ submissions + AI review
class TestResult(BaseModel):
    args: list | None = None
    expected: object = None
    actual: object = None
    passed: bool = False
    error: str | None = None
    kind: str = "basic"


class SubmissionIn(BaseModel):
    task_id: int
    student_id: int | None = None  # ignored for students: they always submit as themselves
    code: str = Field(max_length=50_000)
    stdout: str = ""
    stderr: str = ""
    test_results: list[TestResult] = []
    use_llm: bool = True


def _own_student_id(user: CurrentUser) -> int:
    if user.student_id is None:
        raise HTTPException(403, "Аккаунт не привязан к студенту")
    return user.student_id


# A review left "pending" longer than this is treated as finished with its preliminary (heuristic) result.
PENDING_TIMEOUT_S = 180


def _code_hash(task: dict, code: str, tests: list[dict]) -> str:
    """Same task, same code (trailing spaces aside), same test outcome and rubric → the same AI review applies."""
    norm = "\n".join(line.rstrip() for line in code.strip().splitlines())
    sig = {"task": task["id"], "code": norm, "passed": [bool(t.get("passed")) for t in tests], "rubric": task.get("rubric") or {}}
    return hashlib.sha256(json.dumps(sig, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _unfinished_tests(task: dict, stderr: str) -> list[dict]:
    """The run was stopped before any test finished (endless loop, crash): every test counts as failed."""
    error = "TimeoutError: превышено время выполнения" if "TimeoutError" in stderr else "Тест не выполнен"
    return [{"args": t["args"], "expected": t["expected"], "actual": None, "passed": False, "error": error,
             "kind": t.get("kind", "basic")} for t in task["tests"]]


def _save_review(db, sub_id: int, r: dict) -> None:
    db.run(
        "INSERT INTO reviews(submission_id, mode, score, correctness, quality, style, edge_cases, summary, issues_json, "
        "error_tags_json, model, fallback_reason, weights_json, criteria_json) "
        "VALUES (:sub, :mode, :score, :cor, :q, :st, :e, :sum, :iss, :tags, :model, :why, :w, :crit)",
        {"sub": sub_id, "mode": r["mode"], "score": r["score"], "cor": r["correctness"], "q": r["quality"],
         "st": r["style"], "e": r["edge_cases"], "sum": r["summary"],
         "iss": json.dumps(r["issues"], ensure_ascii=False), "tags": json.dumps(r["error_tags"]),
         "model": r.get("model"), "why": r.get("fallback_reason"), "w": json.dumps(r.get("weights") or {}),
         "crit": json.dumps(r.get("criteria") or [], ensure_ascii=False)})
    try:  # goals from AI-GradeAnalytics recommendations for this student and task
        gagoals.check_submission(db, sub_id)
    except Exception:
        logging.getLogger("codeassess.goals").exception("Goal check for submission %s failed", sub_id)


def public_review(r: dict | None, user: CurrentUser) -> dict | None:
    """Review for the client: issue labels, a friendly fallback kind; the raw LLM error only for teachers."""
    if r is None:
        return None
    out = {k: v for k, v in r.items() if k not in ("id", "submission_id", "created_at")}
    out["issues"] = [{**i, "label": label(i.get("tag", ""))} for i in r.get("issues", [])]
    out["fallback_kind"] = r.get("fallback_kind") or reviewer.fallback_kind(r.get("fallback_reason"))
    if not user.is_teacher:
        out.pop("fallback_reason", None)
    return out


def _review_state(sub: dict) -> str:
    if sub.get("review_state") != "pending":
        return "done"
    started = grading.parse_utc(sub.get("review_requested_at") or sub.get("created_at"))
    if started and (datetime.now(timezone.utc) - started).total_seconds() > PENDING_TIMEOUT_S:
        return "done"
    return "pending"


def _finish_review(sub_id: int, task: dict, code: str, tests: list[dict], stdout: str, stderr: str) -> None:
    """Background: the AI review replaces the preliminary one (reviews are append-only; the latest counts)."""
    try:
        result = reviewer.llm_review(task, code, tests, stdout, stderr)
    except Exception as exc:
        logging.getLogger("codeassess.reviewer").warning("LLM review failed, keeping heuristics: %s", exc)
        result = reviewer.heuristic_review(task, code, tests, stderr)
        result["fallback_reason"] = f"{type(exc).__name__}: {exc}"[:300]
    try:
        with session() as db:
            _save_review(db, sub_id, result)
            db.run("UPDATE submissions SET review_state = 'done' WHERE id = :id", {"id": sub_id})
    except Exception:
        logging.getLogger("codeassess.reviewer").exception("Saving the review of submission %s failed", sub_id)


@app.post("/api/submissions")
def create_submission(body: SubmissionIn, background: BackgroundTasks, user: CurrentUser = Depends(current_user)):
    """Saves the attempt with an instant preliminary review; the AI review, if any, finishes in the background.

    The client polls GET /api/submissions/{id}/review while review_state is "pending".
    """
    student_id = body.student_id if user.is_teacher else _own_student_id(user)
    if student_id is None:
        raise HTTPException(400, "Не выбран студент")
    with session() as db:
        task = task_for(db, body.task_id, user)
        if db.one("SELECT id FROM students WHERE id = :id", id=student_id) is None:
            raise HTTPException(404, "Студент не найден")
        used = db.scalar("SELECT COUNT(*) FROM submissions WHERE task_id = :t AND student_id = :s "
                         "AND (code_hash IS NULL OR code_hash NOT LIKE :demo)", t=body.task_id, s=student_id, demo=demogrades.MARK)
    if not user.is_teacher and task.get("max_attempts") and used >= task["max_attempts"]:
        raise HTTPException(409, f"Попытки по заданию закончились ({used} из {task['max_attempts']})")
    tests = [t.model_dump() for t in body.test_results] or _unfinished_tests(task, body.stderr)
    passed = sum(1 for t in tests if t["passed"])
    want_llm = body.use_llm and llm.available()
    code_hash = _code_hash(task, body.code, tests)

    cached = None
    if want_llm:
        with session() as db:
            row = db.one("SELECT r.* FROM reviews r JOIN submissions s ON s.id = r.submission_id "
                         "WHERE s.code_hash = :h AND s.task_id = :t AND r.mode = 'llm' ORDER BY r.id DESC LIMIT 1",
                         h=code_hash, t=body.task_id)
        if row:
            cached = row_to_dict(row)
    result = cached or reviewer.heuristic_review(task, body.code, tests, body.stderr)
    state = "pending" if want_llm and not cached else "done"
    with session() as db:
        sub_id = db.insert(
            "INSERT INTO submissions(task_id, student_id, code, stdout, stderr, tests_passed, tests_total, test_results_json, "
            "review_state, code_hash) VALUES (:t, :s, :code, :out, :err, :p, :n, :tr, :state, :h)",
            t=body.task_id, s=student_id, code=body.code, out=body.stdout[:20000], err=body.stderr[:20000],
            p=passed, n=len(tests), tr=json.dumps(tests, ensure_ascii=False, default=str), state=state, h=code_hash,
        )
        _save_review(db, sub_id, result)
    if state == "pending":
        background.add_task(_finish_review, sub_id, task, body.code, tests, body.stdout, body.stderr)
    return {"submission_id": sub_id, "tests_passed": passed, "tests_total": len(tests),
            "review": public_review(result, user), "review_state": state, "cached": cached is not None,
            "attempts_used": used + 1, "late": grading.is_past(task.get("deadline"))}


def _own_submission(db, sub_id: int, user: CurrentUser) -> dict:
    sub = db.one("SELECT * FROM submissions WHERE id = :id", id=sub_id)
    if sub is None or (not user.is_teacher and sub["student_id"] != user.student_id):
        raise HTTPException(404, "Попытка не найдена")
    return sub


@app.get("/api/submissions/{sub_id}/review")
def submission_review(sub_id: int, user: CurrentUser = Depends(current_user)):
    """Polled by the client while the AI review runs."""
    with session() as db:
        sub = _own_submission(db, sub_id, user)
        rev = db.one("SELECT * FROM reviews WHERE submission_id = :id ORDER BY id DESC LIMIT 1", id=sub_id)
    return {"review_state": _review_state(sub), "review": public_review(row_to_dict(rev) if rev else None, user)}


@app.post("/api/submissions/{sub_id}/retry-review")
def retry_review(sub_id: int, background: BackgroundTasks, user: CurrentUser = Depends(current_user)):
    """Ask the AI again when the review fell back to heuristics. Does not use up an attempt."""
    if not llm.available():
        raise HTTPException(409, "ИИ сейчас не настроен на сервере")
    with session() as db:
        sub = _own_submission(db, sub_id, user)
        if _review_state(sub) == "pending":
            return {"review_state": "pending"}
        rev = db.one("SELECT mode FROM reviews WHERE submission_id = :id ORDER BY id DESC LIMIT 1", id=sub_id)
        if rev and rev["mode"] == "llm":
            raise HTTPException(409, "Это решение уже проверено ИИ")
        task = task_for(db, sub["task_id"], user)
        db.run("UPDATE submissions SET review_state = 'pending', review_requested_at = CURRENT_TIMESTAMP WHERE id = :id",
               {"id": sub_id})
    tests = json.loads(sub["test_results_json"])
    background.add_task(_finish_review, sub_id, task, sub["code"], tests, sub["stdout"], sub["stderr"])
    return {"review_state": "pending"}


SUBMISSIONS_SQL = """
SELECT s.id, s.task_id, t.title AS task_title, t.topic, s.student_id, st.name AS student_name, st.group_name,
       s.tests_passed, s.tests_total, s.created_at, s.review_state, r.mode, r.model, r.score, r.correctness, r.quality,
       r.style, r.edge_cases, r.summary, r.error_tags_json,
       (SELECT COUNT(*) FROM comments c WHERE c.submission_id = s.id) AS comments
FROM submissions s
JOIN tasks t ON t.id = s.task_id
JOIN students st ON st.id = s.student_id
JOIN reviews r ON r.id = (SELECT MAX(id) FROM reviews WHERE submission_id = s.id)
"""


@app.get("/api/submissions")
def list_submissions(task_id: int | None = None, student_id: int | None = None, limit: int = 500,
                     user: CurrentUser = Depends(current_user)):
    if not user.is_teacher:
        student_id = _own_student_id(user)
    where, params = [], {"lim": min(limit, 5000)}
    if task_id:
        where.append("s.task_id = :task_id")
        params["task_id"] = task_id
    if student_id:
        where.append("s.student_id = :student_id")
        params["student_id"] = student_id
    sql = SUBMISSIONS_SQL + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY s.id DESC LIMIT :lim"
    with session() as db:
        return [row_to_dict(r) for r in db.all(sql, **params)]


@app.get("/api/submissions/{sub_id}")
def get_submission(sub_id: int, user: CurrentUser = Depends(current_user)):
    """One attempt with its code and review, the previous attempt (for the diff) and the task basics."""
    with session() as db:
        sub = _own_submission(db, sub_id, user)
        rev = db.one("SELECT * FROM reviews WHERE submission_id = :id ORDER BY id DESC LIMIT 1", id=sub_id)
        prev = db.one(
            "SELECT s.id, s.code, s.created_at, s.tests_passed, s.tests_total, "
            "(SELECT r.score FROM reviews r WHERE r.submission_id = s.id ORDER BY r.id DESC LIMIT 1) AS score "
            "FROM submissions s WHERE s.student_id = :st AND s.task_id = :t AND s.id < :id ORDER BY s.id DESC LIMIT 1",
            st=sub["student_id"], t=sub["task_id"], id=sub_id)
        task = db.one("SELECT id, title, function_name FROM tasks WHERE id = :id", id=sub["task_id"])
        student = db.one("SELECT id, name, group_name FROM students WHERE id = :id", id=sub["student_id"])
        number = db.scalar("SELECT COUNT(*) FROM submissions WHERE student_id = :st AND task_id = :t AND id <= :id",
                           st=sub["student_id"], t=sub["task_id"], id=sub_id)
    s = row_to_dict(sub)
    s.pop("code_hash", None)
    s["review_state"] = _review_state(sub)
    return {"submission": s, "review": public_review(row_to_dict(rev) if rev else None, user),
            "previous": row_to_dict(prev) if prev else None, "task": task, "student": student, "number": number}


# ------------------------------------------------------------------ data sources (teacher only)
@app.get("/api/oulad/meta")
def oulad_meta(_: CurrentUser = Depends(require_teacher)):
    return oulad.meta()


async def _read_upload(file: UploadFile) -> bytes:
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Файл больше 25 МБ")
    return content


@app.post("/api/upload/preview")
async def upload_preview(file: UploadFile = File(...), _: CurrentUser = Depends(require_teacher)):
    try:
        return uploads.preview(await _read_upload(file), file.filename or "")
    except uploads.UploadError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/upload/commit")
async def upload_commit(file: UploadFile = File(...), mapping: str = Form(...), name: str = Form(""),
                        _: CurrentUser = Depends(require_teacher)):
    try:
        mp = json.loads(mapping)
        rows = uploads.read_table(await _read_upload(file), file.filename or "")
        records, errors, warnings = uploads.build_records(rows, mp)
    except (uploads.UploadError, json.JSONDecodeError) as exc:
        raise HTTPException(400, str(exc))
    if errors:
        raise HTTPException(400, "; ".join(errors))
    with session() as db:
        ds_id = db.insert(
            "INSERT INTO datasets(name, format, meta_json) VALUES (:n, :f, :m)",
            n=name.strip() or file.filename, f=mp.get("format", "wide"),
            m=json.dumps({"filename": file.filename, "mapping": mp, "warnings": warnings}, ensure_ascii=False),
        )
        db.run(
            "INSERT INTO score_records(dataset_id, student_key, student_name, assessment_key, assessment_name, assessment_order, score) "
            "VALUES (:ds, :student_key, :student_name, :assessment_key, :assessment_name, :assessment_order, :score)",
            [{"ds": ds_id, **r} for r in records],
        )
    return {"dataset_id": ds_id, "records": len(records), "warnings": warnings}


@app.get("/api/datasets")
def list_datasets(_: CurrentUser = Depends(require_teacher)):
    with session() as db:
        rows = db.all(
            "SELECT d.id, d.name, d.source, d.format, d.meta_json, d.created_at, COUNT(r.id) AS records, "
            "COUNT(DISTINCT r.student_key) AS students, COUNT(DISTINCT r.assessment_key) AS assessments "
            "FROM datasets d LEFT JOIN score_records r ON r.dataset_id = d.id "
            "GROUP BY d.id, d.name, d.source, d.format, d.meta_json, d.created_at ORDER BY d.id DESC"
        )
    return [row_to_dict(r) for r in rows]


@app.delete("/api/datasets/{ds_id}")
def delete_dataset(ds_id: int, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        db.run("DELETE FROM score_records WHERE dataset_id = :id", {"id": ds_id})
        db.run("DELETE FROM datasets WHERE id = :id", {"id": ds_id})
    return {"ok": True}


# ------------------------------------------------------------------ analytics (teacher only)
class OuladFilter(BaseModel):
    code_module: str | None = None
    code_presentation: str | None = None
    final_result: list[str] | None = None
    assessment_types: list[str] | None = None


class PlatformFilter(BaseModel):
    group_name: str | None = None


class AnalyticsIn(BaseModel):
    source: Literal["platform", "oulad", "upload"] = "platform"
    dataset_id: int | None = None
    oulad: OuladFilter = OuladFilter()
    platform: PlatformFilter = PlatformFilter()
    thresholds: dict[str, float] = {}
    use_llm: bool = True


def _platform_records(f: PlatformFilter):
    """Latest review per (student, task) becomes one ScoreRecord."""
    sql = SUBMISSIONS_SQL + " WHERE s.id IN (SELECT MAX(id) FROM submissions GROUP BY student_id, task_id)"
    params = {}
    if f.group_name:
        sql += " AND st.group_name = :g"
        params["g"] = f.group_name
    with session() as db:
        rows = [row_to_dict(r) for r in db.all(sql, **params)]
    records = [{"student_key": str(r["student_id"]), "student_name": r["student_name"], "assessment_key": str(r["task_id"]),
                "assessment_name": r["task_title"], "assessment_order": float(r["task_id"]), "score": r["score"]} for r in rows]
    counts, topics = Counter(), defaultdict(set)
    for r in rows:
        for t in r["error_tags"]:
            counts[t] += 1
            topics[t].add(r["topic"])
    tags = [{"tag": t, "label": label(t), "count": n, "topics": sorted(topics[t])} for t, n in counts.most_common()]
    meta = {str(r["student_id"]): {"group": r["group_name"]} for r in rows}
    return records, meta, tags


def _compute(body: AnalyticsIn) -> tuple[dict, str]:
    if body.source == "platform":
        records, meta, tags = _platform_records(body.platform)
        return analytics.compute(records, body.thresholds, meta, tags), "Задания по Python на платформе (AI-проверка кода)"
    if body.source == "oulad":
        f = body.oulad
        records, meta = oulad.records(f.code_module, f.code_presentation, f.final_result, f.assessment_types)
        desc = f"OULAD ({oulad.meta()['mode']}), модуль {f.code_module or 'все'}, презентация {f.code_presentation or 'все'}"
        return analytics.compute(records, body.thresholds, meta), desc
    if not body.dataset_id:
        raise HTTPException(400, "Не выбран загруженный датасет")
    with session() as db:
        ds = db.one("SELECT name FROM datasets WHERE id = :id", id=body.dataset_id)
        if ds is None:
            raise HTTPException(404, "Датасет не найден")
        records = db.all(
            "SELECT student_key, student_name, assessment_key, assessment_name, assessment_order, score "
            "FROM score_records WHERE dataset_id = :id", id=body.dataset_id)
    return analytics.compute(records, body.thresholds), f"Загруженный датасет «{ds['name']}»"


@app.post("/api/analytics")
def run_analytics(body: AnalyticsIn, _: CurrentUser = Depends(require_teacher)):
    result, desc = _compute(body)
    result["source_description"] = desc
    return result


@app.post("/api/insights")
def run_insights(body: AnalyticsIn, _: CurrentUser = Depends(require_teacher)):
    result, desc = _compute(body)
    return insights.generate(result, desc, prefer_llm=body.use_llm)


# ------------------------------------------------------------------ built frontend (single-server mode)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        candidate = (DIST / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(DIST.resolve()):
            return FileResponse(candidate)  # files from frontend/public, e.g. pyodide-worker.js
        return FileResponse(DIST / "index.html")

"""AI-CodeAssess API."""
from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import adaptive, analytics, grading, insights, llm, oulad, reviewer, uploads
from .auth import AUTH_ENABLED, CurrentUser, current_user, require_teacher
from .routes import router as course_router, student_group, task_for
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
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role,
            "student_id": user.student_id, "group_name": group, "auth_enabled": AUTH_ENABLED}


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


@app.post("/api/submissions")
def create_submission(body: SubmissionIn, user: CurrentUser = Depends(current_user)):
    student_id = body.student_id if user.is_teacher else _own_student_id(user)
    if student_id is None:
        raise HTTPException(400, "Не выбран студент")
    with session() as db:
        task = task_for(db, body.task_id, user)
        if db.one("SELECT id FROM students WHERE id = :id", id=student_id) is None:
            raise HTTPException(404, "Студент не найден")
        used = db.scalar("SELECT COUNT(*) FROM submissions WHERE task_id = :t AND student_id = :s", t=body.task_id, s=student_id)
    if not user.is_teacher and task.get("max_attempts") and used >= task["max_attempts"]:
        raise HTTPException(409, f"Попытки по заданию закончились ({used} из {task['max_attempts']})")
    tests = [t.model_dump() for t in body.test_results]
    result = reviewer.review(task, body.code, tests, body.stdout, body.stderr, prefer_llm=body.use_llm)
    passed = sum(1 for t in tests if t["passed"])
    with session() as db:
        sub_id = db.insert(
            "INSERT INTO submissions(task_id, student_id, code, stdout, stderr, tests_passed, tests_total, test_results_json) "
            "VALUES (:t, :s, :code, :out, :err, :p, :n, :tr)",
            t=body.task_id, s=student_id, code=body.code, out=body.stdout[:20000], err=body.stderr[:20000],
            p=passed, n=len(tests), tr=json.dumps(tests, ensure_ascii=False, default=str),
        )
        db.run(
            "INSERT INTO reviews(submission_id, mode, score, correctness, quality, style, edge_cases, summary, issues_json, error_tags_json) "
            "VALUES (:sub, :mode, :score, :cor, :q, :st, :e, :sum, :iss, :tags)",
            {"sub": sub_id, "mode": result["mode"], "score": result["score"], "cor": result["correctness"],
             "q": result["quality"], "st": result["style"], "e": result["edge_cases"], "sum": result["summary"],
             "iss": json.dumps(result["issues"], ensure_ascii=False), "tags": json.dumps(result["error_tags"])},
        )
    result["issues"] = [{**i, "label": label(i.get("tag", ""))} for i in result["issues"]]
    return {"submission_id": sub_id, "tests_passed": passed, "tests_total": len(tests), "review": result,
            "attempts_used": used + 1, "late": grading.is_past(task.get("deadline"))}


SUBMISSIONS_SQL = """
SELECT s.id, s.task_id, t.title AS task_title, t.topic, s.student_id, st.name AS student_name, st.group_name,
       s.tests_passed, s.tests_total, s.created_at, r.mode, r.score, r.correctness, r.quality, r.style,
       r.edge_cases, r.summary, r.error_tags_json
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
    with session() as db:
        sub = db.one("SELECT * FROM submissions WHERE id = :id", id=sub_id)
        if sub is None or (not user.is_teacher and sub["student_id"] != user.student_id):
            raise HTTPException(404, "Попытка не найдена")
        rev = db.one("SELECT * FROM reviews WHERE submission_id = :id ORDER BY id DESC", id=sub_id)
    return {"submission": row_to_dict(sub), "review": row_to_dict(rev) if rev else None}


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

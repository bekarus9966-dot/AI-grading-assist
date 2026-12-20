"""HTTP API of the AI-GradeAnalytics module (teacher only)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import gagoals, gareport, gradeadvice, gradeanalytics as ga
from .auth import CurrentUser, require_teacher
from .db import row_to_dict, session

router = APIRouter(prefix="/api/grade-analytics", tags=["AI-GradeAnalytics"])
SAMPLE = Path(__file__).resolve().parents[1] / "data" / "gradeanalytics_sample.csv"
MAX_UPLOAD = 10 * 1024 * 1024
TEMPLATE = (
    "Студент;Работа;Критерий;Балл;Макс\n"
    "Иванов Иван;Работа 1;Корректность;8;10\n"
    "Иванов Иван;Работа 1;Граничные случаи;3;5\n"
    "Иванов Иван;Работа 1;Качество кода;;3\n"
    "Иванов Иван;Работа 1;Стиль / PEP 8;0;2\n"
)


async def _read(file: UploadFile) -> bytes:
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Файл больше 10 МБ")
    return content


def _store(name: str, meta: dict, records: list[dict]) -> int:
    with session() as db:
        ds_id = db.insert("INSERT INTO ga_datasets(name, meta_json) VALUES (:n, :m)", n=name,
                          m=json.dumps(meta, ensure_ascii=False))
        db.run(
            "INSERT INTO ga_records(dataset_id, student_key, student_name, work_key, work_name, work_order, criterion, "
            "score, max_score) VALUES (:ds, :student_key, :student_name, :work_key, :work_name, :work_order, "
            ":criterion, :score, :max)", [{"ds": ds_id, **r} for r in records])
    return ds_id


@router.get("/template")
def template(_: CurrentUser = Depends(require_teacher)):
    return Response(("\ufeff" + TEMPLATE).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=\"gradeanalytics-template.csv\""})


@router.get("/datasets")
def datasets(_: CurrentUser = Depends(require_teacher)):
    with session() as db:
        rows = db.all(
            "SELECT d.id, d.name, d.meta_json, d.created_at, COUNT(r.id) AS records, "
            "COUNT(DISTINCT r.student_key) AS students, COUNT(DISTINCT r.work_key) AS works "
            "FROM ga_datasets d LEFT JOIN ga_records r ON r.dataset_id = d.id "
            "GROUP BY d.id, d.name, d.meta_json, d.created_at ORDER BY d.id DESC")
    return [row_to_dict(r) for r in rows]


@router.post("/preview")
async def preview(file: UploadFile = File(...), _: CurrentUser = Depends(require_teacher)):
    try:
        return ga.preview(await _read(file), file.filename or "")
    except ga.GAError as exc:
        raise HTTPException(400, str(exc))


@router.post("/commit")
async def commit(file: UploadFile = File(...), name: str = Form(""), _: CurrentUser = Depends(require_teacher)):
    """Saves the file only when every row is valid: an invalid score is never stored or counted."""
    try:
        p = ga.parse(ga.read_rows(await _read(file), file.filename or ""))
    except ga.GAError as exc:
        raise HTTPException(400, str(exc))
    if p["errors"]:
        raise HTTPException(400, f"Исправьте {len(p['errors'])} строк(и): " + "; ".join(p["errors"][:5]))
    if not p["records"]:
        raise HTTPException(400, "В файле нет ни одной оценки")
    ds_id = _store(name.strip() or file.filename or "Файл", {"filename": file.filename, "warnings": p["warnings"]},
                   p["records"])
    return {"dataset_id": ds_id, "records": len(p["records"]), "warnings": p["warnings"]}


@router.post("/sample")
def load_sample(_: CurrentUser = Depends(require_teacher)):
    p = ga.parse(ga.read_rows(SAMPLE.read_bytes(), SAMPLE.name))
    ds_id = _store("Демо: 18 студентов × 3 работы", {"filename": SAMPLE.name, "warnings": p["warnings"]}, p["records"])
    return {"dataset_id": ds_id, "records": len(p["records"])}


@router.delete("/datasets/{ds_id}")
def delete(ds_id: int, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        db.run("DELETE FROM ga_records WHERE dataset_id = :id", {"id": ds_id})
        db.run("DELETE FROM ga_goals WHERE dataset_id = :id", {"id": ds_id})
        db.run("DELETE FROM ga_datasets WHERE id = :id", {"id": ds_id})
    return {"ok": True}


class Query(BaseModel):
    source: Literal["platform", "upload"] = "platform"
    dataset_id: int | None = None
    group: str | None = None
    works: list[str] | None = None
    students: list[str] | None = None
    thresholds: dict[str, float] = {}
    horizon: int | None = Field(default=None, ge=1, le=50, description="Номер работы, до которой строится прогноз")


class AdviceIn(Query):
    student_keys: list[str] | None = Field(default=None, description="По умолчанию — двое первых из списка поддержки")
    use_llm: bool = True


def _records(q: Query) -> list[dict]:
    with session() as db:
        if q.source == "platform":
            return ga.platform_records(db, q.group)
        if not q.dataset_id:
            raise HTTPException(400, "Не выбран набор данных")
        if db.one("SELECT id FROM ga_datasets WHERE id = :id", id=q.dataset_id) is None:
            raise HTTPException(404, "Набор данных не найден")
        return db.all(
            "SELECT student_key, student_name, work_key, work_name, work_order, criterion, score, max_score AS max "
            "FROM ga_records WHERE dataset_id = :id ORDER BY id", id=q.dataset_id)


def _validate_thresholds(th: dict) -> None:
    t = {**ga.DEFAULT_THRESHOLDS, **th}
    if not (0 < t["pass"] < t["high"] <= 100) or not (0 < t["drop"] <= 100):
        raise HTTPException(400, "Пороги: 0 < порог сдачи < порог высокого уровня ≤ 100, падение — от 0 до 100 п.п.")


@router.post("")
def analyse(q: Query, _: CurrentUser = Depends(require_teacher)):
    _validate_thresholds(q.thresholds)
    return ga.compute(_records(q), q.thresholds, q.works, q.students, q.horizon)


@router.post("/recommendations")
def recommendations(body: AdviceIn, _: CurrentUser = Depends(require_teacher)):
    _validate_thresholds(body.thresholds)
    a = ga.compute(_records(body), body.thresholds, body.works)
    by_key = {s["key"]: s for s in a["students"]}
    keys = body.student_keys or [s["key"] for s in a["support"][:2]]
    chosen = [by_key[k] for k in keys if k in by_key]
    if not chosen:
        raise HTTPException(400, "Нет студентов, которым по правилам нужна поддержка — выберите студентов вручную")
    with session() as db:
        tasks = db.all("SELECT id, title, topic, difficulty FROM tasks WHERE published = 1 ORDER BY id")
        done: dict[str, set[int]] = {}
        if body.source == "platform":
            for r in db.all("SELECT DISTINCT student_id, task_id FROM submissions"):
                done.setdefault(str(r["student_id"]), set()).add(r["task_id"])
    return gradeadvice.generate(a, chosen, tasks, done, prefer_llm=body.use_llm)


# ------------------------------------------------------------------ report
@router.post("/export")
def export(q: Query, _: CurrentUser = Depends(require_teacher)):
    _validate_thresholds(q.thresholds)
    a = ga.compute(_records(q), q.thresholds, q.works, q.students, q.horizon)
    with session() as db:
        title = "Все группы системы"
        if q.source == "platform" and q.group:
            title = f"Группа {q.group}"
        elif q.source == "upload":
            title = (db.one("SELECT name FROM ga_datasets WHERE id = :id", id=q.dataset_id) or {}).get("name", "Файл")
        goals = gagoals.listing(db, q.source, q.dataset_id if q.source == "upload" else None)
    content = gareport.workbook(a, title, goals)
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=\"gradeanalytics-report.xlsx\""})


# ------------------------------------------------------------------ goals from recommendations
class GoalIn(BaseModel):
    source: Literal["platform", "upload"]
    dataset_id: int | None = None
    student_key: str = Field(min_length=1)
    student_name: str = Field(min_length=1)
    task_id: int
    criterion: str = Field(min_length=1)
    baseline_pct: float | None = Field(default=None, ge=0, le=100)
    target_pct: float = Field(gt=0, le=100)
    note: str = ""


class GoalResult(BaseModel):
    result_pct: float = Field(ge=0, le=100)


@router.get("/goals")
def goals(source: str | None = None, dataset_id: int | None = None, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return gagoals.listing(db, source, dataset_id)


@router.post("/goals")
def create_goal(body: GoalIn, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        if db.one("SELECT id FROM tasks WHERE id = :id", id=body.task_id) is None:
            raise HTTPException(404, "Задание не найдено")
        dup = db.one("SELECT id FROM ga_goals WHERE source = :s AND COALESCE(dataset_id, 0) = :d AND student_key = :k "
                     "AND task_id = :t AND status = 'open'", s=body.source, d=body.dataset_id or 0, k=body.student_key,
                     t=body.task_id)
        if dup:
            raise HTTPException(409, "Это задание уже назначено студенту и ещё не выполнено")
        return gagoals.create(db, {**body.model_dump(), "dataset_id": body.dataset_id if body.source == "upload" else None})


@router.patch("/goals/{gid}")
def goal_result(gid: int, body: GoalResult, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        g = gagoals.set_result(db, gid, body.result_pct)
    if g is None:
        raise HTTPException(404, "Цель не найдена")
    return g


@router.delete("/goals/{gid}")
def delete_goal(gid: int, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        db.run("DELETE FROM ga_goals WHERE id = :id", {"id": gid})
    return {"ok": True}

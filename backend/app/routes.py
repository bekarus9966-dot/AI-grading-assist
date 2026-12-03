"""Course management: tasks editor, groups, gradebook and export, similarity check, hints, drafts, progress."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from . import adaptive, grading, hints, roster, similarity
from .auth import CurrentUser, current_user, require_teacher
from .db import row_to_dict, session
from .tags import label

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------ helpers
def student_group(db, student_id: int | None) -> str | None:
    if not student_id:
        return None
    st = db.one("SELECT group_name FROM students WHERE id = :id", id=student_id)
    return st["group_name"] if st else None


def task_for(db, task_id: int, user: CurrentUser) -> dict:
    """The task, if this user may see it (students: published and assigned to their group)."""
    t = db.one("SELECT * FROM tasks WHERE id = :id", id=task_id)
    if t is None:
        raise HTTPException(404, "Задание не найдено")
    t = row_to_dict(t)
    if not user.is_teacher and (not t["published"] or not grading.applies_to(t, student_group(db, user.student_id))):
        raise HTTPException(404, "Задание не найдено")
    return t


def resolve_student(user: CurrentUser, student_id: int | None) -> int:
    """Students always act as themselves; a teacher acts for the student they picked."""
    if not user.is_teacher:
        if user.student_id is None:
            raise HTTPException(403, "Аккаунт не привязан к студенту")
        return user.student_id
    if not student_id:
        raise HTTPException(400, "Не выбран студент")
    return student_id


# ------------------------------------------------------------------ tasks editor (teacher)
class TestIn(BaseModel):
    args: list
    expected: object = None
    kind: str = Field(default="basic", pattern="^(basic|edge)$")


class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    topic: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=5, max_length=10_000)
    function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=60)
    starter_code: str = Field(default="", max_length=20_000)
    tests: list[TestIn] = Field(min_length=1, max_length=60)
    deadline: str | None = None          # ISO 8601 with timezone; stored as UTC
    max_attempts: int | None = Field(default=None, ge=1, le=1000)
    group_name: str | None = Field(default=None, max_length=40)
    published: bool = True
    difficulty: int = Field(default=1, ge=1, le=3)

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, v: str | None) -> str | None:
        if not v:
            return None
        dt = grading.parse_utc(v)
        if dt is None:
            raise ValueError("Неверный формат срока сдачи")
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @field_validator("group_name")
    @classmethod
    def _group(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


def _task_params(body: TaskIn) -> dict:
    return {
        "title": body.title.strip(), "topic": body.topic.strip(), "description": body.description.strip(),
        "fn": body.function_name, "starter": body.starter_code or f"def {body.function_name}():\n    pass\n",
        "tests": json.dumps([t.model_dump() for t in body.tests], ensure_ascii=False),
        "deadline": body.deadline, "max_attempts": body.max_attempts, "group_name": body.group_name,
        "published": 1 if body.published else 0, "difficulty": body.difficulty,
    }


@router.post("/tasks")
def create_task(body: TaskIn, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        tid = db.insert(
            "INSERT INTO tasks(title, topic, description, function_name, starter_code, tests_json, deadline, max_attempts, group_name, published, difficulty) "
            "VALUES (:title, :topic, :description, :fn, :starter, :tests, :deadline, :max_attempts, :group_name, :published, :difficulty)",
            **_task_params(body))
        return row_to_dict(db.one("SELECT * FROM tasks WHERE id = :id", id=tid))


@router.put("/tasks/{task_id}")
def update_task(task_id: int, body: TaskIn, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        if db.one("SELECT id FROM tasks WHERE id = :id", id=task_id) is None:
            raise HTTPException(404, "Задание не найдено")
        db.run(
            "UPDATE tasks SET title = :title, topic = :topic, description = :description, function_name = :fn, "
            "starter_code = :starter, tests_json = :tests, deadline = :deadline, max_attempts = :max_attempts, "
            "group_name = :group_name, published = :published, difficulty = :difficulty WHERE id = :id",
            {**_task_params(body), "id": task_id})
        return row_to_dict(db.one("SELECT * FROM tasks WHERE id = :id", id=task_id))


class TaskBulk(BaseModel):
    """Only the fields that are sent are changed; deadline/group/max_attempts may be sent as null to clear them."""
    ids: list[int] = Field(min_length=1, max_length=500)
    published: bool | None = None
    difficulty: int | None = Field(default=None, ge=1, le=3)
    group_name: str | None = Field(default=None, max_length=40)
    deadline: str | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=1000)

    _deadline = field_validator("deadline")(TaskIn._deadline.__func__)
    _group = field_validator("group_name")(TaskIn._group.__func__)


@router.patch("/tasks/bulk")
def bulk_update_tasks(body: TaskBulk, _: CurrentUser = Depends(require_teacher)):
    sent = body.model_fields_set - {"ids"}
    if not sent:
        raise HTTPException(400, "Не выбрано, что изменить")
    if "published" in sent and body.published is None or "difficulty" in sent and body.difficulty is None:
        raise HTTPException(400, "Публикацию и сложность нельзя сбросить")
    values = {k: getattr(body, k) for k in sent}
    if "published" in values:
        values["published"] = 1 if values["published"] else 0
    sets = ", ".join(f"{k} = :{k}" for k in values)  # keys come from the model, not from the client
    with session() as db:
        for tid in body.ids:
            db.run(f"UPDATE tasks SET {sets} WHERE id = :id", {**values, "id": tid})
    return {"updated": len(body.ids), "fields": sorted(values)}


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        if db.scalar("SELECT COUNT(*) FROM submissions WHERE task_id = :id", id=task_id):
            raise HTTPException(409, "По заданию уже есть попытки студентов — снимите его с публикации вместо удаления")
        for table in ("grades", "hints", "drafts"):
            db.run(f"DELETE FROM {table} WHERE task_id = :id", {"id": task_id})
        db.run("DELETE FROM tasks WHERE id = :id", {"id": task_id})
    return {"ok": True}


# ------------------------------------------------------------------ groups (teacher)
@router.get("/groups")
def list_groups(_: CurrentUser = Depends(require_teacher)):
    with session() as db:
        rows = db.all("SELECT group_name, COUNT(*) AS students FROM students GROUP BY group_name ORDER BY group_name")
    return rows


class StudentPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    group_name: str | None = Field(default=None, min_length=1, max_length=40)


@router.patch("/students/{student_id}")
def update_student(student_id: int, body: StudentPatch, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        st = db.one("SELECT * FROM students WHERE id = :id", id=student_id)
        if st is None:
            raise HTTPException(404, "Студент не найден")
        name = body.name.strip() if body.name else st["name"]
        group = body.group_name.strip() if body.group_name else st["group_name"]
        db.run("UPDATE students SET name = :n, group_name = :g WHERE id = :id", {"n": name, "g": group, "id": student_id})
    return {"id": student_id, "name": name, "group_name": group}


@router.post("/students/import")
async def import_students(file: UploadFile = File(...), group: str = Form(""), commit: bool = Form(False),
                          _: CurrentUser = Depends(require_teacher)):
    """Preview (commit=false) or apply an imported class list: name, optional email and group per row."""
    content = await file.read(roster.MAX_BYTES + 1)
    if len(content) > roster.MAX_BYTES:
        raise HTTPException(413, "Файл больше 2 МБ")
    try:
        rows = roster.parse(content, file.filename or "", group.strip() or None)
    except roster.RosterError as exc:
        raise HTTPException(400, str(exc))
    with session() as db:
        plan = roster.plan(db, rows)
        if commit:
            roster.apply(db, plan)
    return {"committed": commit, **roster.summary(plan)}


# ------------------------------------------------------------------ gradebook (teacher)
@router.get("/gradebook")
def get_gradebook(group: str | None = None, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return grading.gradebook(db, group or None)


class GradeIn(BaseModel):
    student_id: int
    task_id: int
    score: float | None = Field(default=None, ge=0, le=100)  # None removes the manual grade
    comment: str = Field(default="", max_length=2000)


@router.put("/grades")
def set_grade(body: GradeIn, user: CurrentUser = Depends(require_teacher)):
    with session() as db:
        if body.score is None:
            db.run("DELETE FROM grades WHERE student_id = :s AND task_id = :t", {"s": body.student_id, "t": body.task_id})
        else:
            db.run(
                "INSERT INTO grades(student_id, task_id, score, comment, teacher, updated_at) "
                "VALUES (:s, :t, :score, :c, :who, CURRENT_TIMESTAMP) "
                "ON CONFLICT (student_id, task_id) DO UPDATE SET score = excluded.score, comment = excluded.comment, "
                "teacher = excluded.teacher, updated_at = CURRENT_TIMESTAMP",
                {"s": body.student_id, "t": body.task_id, "score": body.score, "c": body.comment.strip(), "who": user.email})
    return {"ok": True}


def _export_rows(book: dict) -> list[list]:
    header = ["Студент", "Группа"] + [t["title"] for t in book["tasks"]] + ["Сдано", "Средний балл", "Просрочено", "Не сдано в срок", "Уровень"]
    rows = [header]
    for r in book["rows"]:
        line = [r["student"]["name"], r["student"]["group_name"]]
        for t in book["tasks"]:
            c = r["cells"].get(str(t["id"]))
            if c is None:
                line.append("—")
            elif c["final"] is None:
                line.append("не сдано" if c["missing"] else "")
            else:
                line.append(c["final"])
        s = r["summary"]
        line += [f"{s['done']}/{s['assigned']}", s["mean"] if s["mean"] is not None else "", s["late"], s["missing"], r["level"]["label"]]
        rows.append(line)
    return rows


@router.get("/gradebook/export")
def export_gradebook(format: str = "xlsx", group: str | None = None, tasks: str | None = None,
                     _: CurrentUser = Depends(require_teacher)):
    """tasks: optional comma-separated ids — export exactly the columns shown on the page."""
    with session() as db:
        book = grading.gradebook(db, group or None)
    if tasks:
        wanted = {int(x) for x in tasks.split(",") if x.strip().isdigit()}
        book["tasks"] = [t for t in book["tasks"] if t["id"] in wanted]
    rows = _export_rows(book)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    name = f"vedomost-{group or 'all'}-{stamp}"

    def disposition(ext: str) -> dict:
        # Group names are often Cyrillic: ASCII fallback + RFC 5987 UTF-8 name.
        return {"Content-Disposition": f"attachment; filename=\"gradebook-{stamp}.{ext}\"; filename*=UTF-8''{quote(name)}.{ext}"}

    if format == "csv":
        buf = io.StringIO()
        csv.writer(buf, delimiter=";").writerows(rows)
        data = ("﻿" + buf.getvalue()).encode("utf-8")  # BOM: Excel opens Cyrillic correctly
        return Response(data, media_type="text/csv; charset=utf-8",
                        headers=disposition("csv"))

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Ведомость"
    for row in rows:
        ws.append(row)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8EEFE")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2"
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 12
    for i in range(3, len(rows[0]) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 14
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers=disposition("xlsx"))


# ------------------------------------------------------------------ similarity check (teacher)
@router.get("/similarity")
def similarity_check(task_id: int, group: str | None = None, threshold: float = 85,
                     _: CurrentUser = Depends(require_teacher)):
    sql = ("SELECT s.id, s.student_id, st.name AS student_name, st.group_name, s.code, s.created_at "
           "FROM submissions s JOIN students st ON st.id = s.student_id "
           "WHERE s.task_id = :t AND s.id IN (SELECT MAX(id) FROM submissions WHERE task_id = :t GROUP BY student_id)")
    params: dict = {"t": task_id}
    if group:
        sql += " AND st.group_name = :g"
        params["g"] = group
    with session() as db:
        task = db.one("SELECT starter_code FROM tasks WHERE id = :id", id=task_id)
        if task is None:
            raise HTTPException(404, "Задание не найдено")
        subs = [row_to_dict(r) for r in db.all(sql, **params)]
    pairs = similarity.similar_pairs(subs, task["starter_code"], threshold=max(50.0, min(threshold, 100.0)) / 100)
    slim = lambda s: {k: s[k] for k in ("id", "student_id", "student_name", "group_name", "code", "created_at")}  # noqa: E731
    return {"compared": len(subs), "pairs": [{**p, "a": slim(p["a"]), "b": slim(p["b"])} for p in pairs[:100]]}


# ------------------------------------------------------------------ hints (students; teachers can try them)
class HintIn(BaseModel):
    task_id: int
    student_id: int | None = None
    code: str = Field(max_length=50_000)
    test_results: list[dict] = []


@router.get("/hints")
def list_hints(task_id: int, student_id: int | None = None, user: CurrentUser = Depends(current_user)):
    sid = resolve_student(user, student_id)
    with session() as db:
        rows = db.all("SELECT id, text, mode, created_at FROM hints WHERE student_id = :s AND task_id = :t ORDER BY id",
                      s=sid, t=task_id)
    return {"hints": [row_to_dict(r) for r in rows], "max": grading.MAX_HINTS, "penalty": grading.HINT_PENALTY}


@router.post("/hints")
def request_hint(body: HintIn, user: CurrentUser = Depends(current_user)):
    sid = resolve_student(user, body.student_id)
    with session() as db:
        task = task_for(db, body.task_id, user)
        previous = [r["text"] for r in db.all("SELECT text FROM hints WHERE student_id = :s AND task_id = :t ORDER BY id",
                                              s=sid, t=body.task_id)]
    if len(previous) >= grading.MAX_HINTS:
        raise HTTPException(409, f"Подсказки по этому заданию закончились ({grading.MAX_HINTS} из {grading.MAX_HINTS})")
    with session() as db:
        level = adaptive.for_student(db, sid)["level"]
    text, mode = hints.generate(task, body.code, body.test_results, previous, level)
    with session() as db:
        db.insert("INSERT INTO hints(student_id, task_id, text, mode) VALUES (:s, :t, :x, :m)",
                  s=sid, t=body.task_id, x=text, m=mode)
    return {"text": text, "mode": mode, "used": len(previous) + 1, "max": grading.MAX_HINTS,
            "penalty": grading.HINT_PENALTY}


# ------------------------------------------------------------------ drafts (server-side autosave)
class DraftIn(BaseModel):
    code: str = Field(max_length=50_000)
    student_id: int | None = None


@router.get("/drafts/{task_id}")
def get_draft(task_id: int, student_id: int | None = None, user: CurrentUser = Depends(current_user)):
    sid = resolve_student(user, student_id)
    with session() as db:
        row = db.one("SELECT code, updated_at FROM drafts WHERE student_id = :s AND task_id = :t", s=sid, t=task_id)
    return row_to_dict(row) if row else {"code": None, "updated_at": None}


@router.put("/drafts/{task_id}")
def save_draft(task_id: int, body: DraftIn, user: CurrentUser = Depends(current_user)):
    sid = resolve_student(user, body.student_id)
    with session() as db:
        task_for(db, task_id, user)
        db.run(
            "INSERT INTO drafts(student_id, task_id, code, updated_at) VALUES (:s, :t, :c, CURRENT_TIMESTAMP) "
            "ON CONFLICT (student_id, task_id) DO UPDATE SET code = excluded.code, updated_at = CURRENT_TIMESTAMP",
            {"s": sid, "t": task_id, "c": body.code})
    return {"ok": True, "saved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


# ------------------------------------------------------------------ student progress (own; teacher may view any)
@router.get("/progress")
def progress(student_id: int | None = None, user: CurrentUser = Depends(current_user)):
    sid = resolve_student(user, student_id)
    with session() as db:
        data = grading.load(db, student_id=sid)
        if not data["students"]:
            raise HTTPException(404, "Студент не найден")
        st = data["students"][0]
        history = [row_to_dict(r) for r in db.all(
            "SELECT s.id, s.task_id, t.title AS task_title, t.topic, s.created_at, s.tests_passed, s.tests_total, "
            "r.score, r.mode, r.error_tags_json FROM submissions s JOIN tasks t ON t.id = s.task_id "
            "JOIN reviews r ON r.id = (SELECT MAX(id) FROM reviews WHERE submission_id = s.id) "
            "WHERE s.student_id = :s ORDER BY s.id", s=sid)]
    tasks, items = [], []
    for t in data["tasks"]:
        c = data["cells"].get((sid, t["id"]))
        if c is None:
            continue
        items.append((t, c))
        attempts = [h for h in history if h["task_id"] == t["id"]]
        tasks.append({
            "task": {k: t[k] for k in ("id", "title", "topic", "deadline", "max_attempts", "difficulty")},
            "grade": c,
            "best": max((h["score"] for h in attempts), default=None),
            "scores": [round(h["score"], 1) for h in attempts],
        })

    # Typical mistakes: tags from the latest attempt per task.
    latest = {}
    for h in history:
        latest[h["task_id"]] = h
    tag_counts, tag_topics = Counter(), defaultdict(set)
    for h in latest.values():
        for tag in h["error_tags"]:
            tag_counts[tag] += 1
            tag_topics[tag].add(h["topic"])
    errors = [{"tag": t, "label": label(t), "count": n, "topics": sorted(tag_topics[t])} for t, n in tag_counts.most_common(8)]

    return {
        "student": st,
        "summary": grading.student_summary([x["grade"] for x in tasks]),
        "tasks": tasks,
        "timeline": [{"id": h["id"], "task_title": h["task_title"], "created_at": h["created_at"],
                      "score": round(h["score"], 1), "tests": f"{h['tests_passed']}/{h['tests_total']}"} for h in history],
        "errors": errors,
        "recommendations": _recommendations(tasks, errors),
        "level": adaptive.assess(items),
        "hint_penalty": grading.HINT_PENALTY,
    }


def _recommendations(tasks: list[dict], errors: list[dict]) -> list[dict]:
    recs = []
    now = datetime.now(timezone.utc)
    for x in tasks:
        g, t = x["grade"], x["task"]
        deadline = grading.parse_utc(t["deadline"])
        if g["final"] is None and deadline and deadline > now:
            days = (deadline - now).total_seconds() / 86400
            if days <= 3:
                recs.append({"kind": "deadline", "text": f"Срок сдачи «{t['title']}» истекает через {max(1, round(days * 24))} ч."})
        elif g["missing"]:
            recs.append({"kind": "missing", "text": f"Задание «{t['title']}» не сдано в срок — уточните у преподавателя, можно ли сдать позже."})
    weak = sorted((x for x in tasks if x["grade"]["final"] is not None and x["grade"]["final"] < 70),
                  key=lambda x: x["grade"]["final"])
    for x in weak[:3]:
        recs.append({"kind": "topic", "text": f"Тема «{x['task']['topic']}»: балл {x['grade']['final']:.0f}. "
                                               f"Разберите замечания ревью по «{x['task']['title']}» и отправьте исправленное решение."})
    for e in errors[:2]:
        recs.append({"kind": "error", "text": f"Частая ошибка — «{e['label']}» ({e['count']} задан.). Проверяйте это перед отправкой."})
    if not recs:
        recs.append({"kind": "ok", "text": "Все задания в порядке. Попробуйте улучшить стиль и обработку граничных случаев."})
    return recs

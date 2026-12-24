"""Course management: tasks editor, groups, gradebook and export, similarity check, hints, drafts, progress."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

import os
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from . import adaptive, attention, demogrades, grading, hints, notify, roster, rubric, similarity, taskstats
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
    rubric: dict | None = None             # see rubric.py; None or {} = default weights

    @field_validator("rubric")
    @classmethod
    def _rubric(cls, v: dict | None) -> dict:
        try:
            return rubric.stored(rubric.validate(v))
        except (rubric.RubricError, TypeError, ValueError) as exc:
            raise ValueError(str(exc))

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
        "rubric": json.dumps(body.rubric or {}, ensure_ascii=False),
    }


@router.post("/tasks")
def create_task(body: TaskIn, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        tid = db.insert(
            "INSERT INTO tasks(title, topic, description, function_name, starter_code, tests_json, deadline, max_attempts, "
            "group_name, published, difficulty, rubric_json) VALUES (:title, :topic, :description, :fn, :starter, :tests, "
            ":deadline, :max_attempts, :group_name, :published, :difficulty, :rubric)",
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
            "group_name = :group_name, published = :published, difficulty = :difficulty, rubric_json = :rubric WHERE id = :id",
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


# ------------------------------------------------------------------ tasks as JSON (share a bank between courses)
EXPORT_FORMAT = "codeassess-tasks"
EXPORT_FIELDS = ("title", "topic", "description", "function_name", "starter_code", "tests", "difficulty", "rubric")


@router.get("/tasks/export")
def export_tasks(ids: str | None = None, _: CurrentUser = Depends(require_teacher)):
    """Task content without course specifics (deadline, group, attempt limit, publication)."""
    wanted = {int(x) for x in (ids or "").split(",") if x.strip().isdigit()}
    with session() as db:
        tasks = [row_to_dict(t) for t in db.all("SELECT * FROM tasks ORDER BY difficulty, id")]
    if wanted:
        tasks = [t for t in tasks if t["id"] in wanted]
    data = {"format": EXPORT_FORMAT, "version": 1, "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tasks": [{k: t.get(k) for k in EXPORT_FIELDS} for t in tasks]}
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="codeassess-tasks-{stamp}.json"'})


class TasksImport(BaseModel):
    format: str = EXPORT_FORMAT
    tasks: list[dict] = Field(min_length=1, max_length=500)


@router.post("/tasks/import")
def import_tasks(body: TasksImport, _: CurrentUser = Depends(require_teacher)):
    """Creates the tasks as drafts. A task with the same title, function and tests as an existing one is skipped."""
    if body.format != EXPORT_FORMAT:
        raise HTTPException(400, "Это не файл заданий AI-CodeAssess")
    created, skipped, errors = [], [], []
    with session() as db:
        existing = {(t["title"], t["function_name"], t["tests_json"]) for t in db.all("SELECT title, function_name, tests_json FROM tasks")}
        for i, raw in enumerate(body.tasks, 1):
            try:
                t = TaskIn(**{k: raw.get(k) for k in EXPORT_FIELDS if raw.get(k) is not None}, published=False)
            except ValueError as exc:
                first = exc.errors()[0] if hasattr(exc, "errors") else {"msg": str(exc), "loc": ()}
                errors.append(f"Задание {i} «{raw.get('title', '?')}»: {'.'.join(map(str, first.get('loc', ())))} — {first.get('msg')}")
                continue
            params = _task_params(t)
            if (params["title"], params["fn"], params["tests"]) in existing:
                skipped.append(params["title"])
                continue
            tid = db.insert(
                "INSERT INTO tasks(title, topic, description, function_name, starter_code, tests_json, deadline, max_attempts, "
                "group_name, published, difficulty, rubric_json) VALUES (:title, :topic, :description, :fn, :starter, :tests, "
                ":deadline, :max_attempts, :group_name, :published, :difficulty, :rubric)", **params)
            existing.add((params["title"], params["fn"], params["tests"]))
            created.append({"id": tid, "title": params["title"]})
    return {"created": created, "skipped": skipped, "errors": errors}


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
def set_grade(body: GradeIn, background: BackgroundTasks, user: CurrentUser = Depends(require_teacher)):
    with session() as db:
        if notify.enabled():
            to = notify.recipient(db, body.student_id)
            task = db.one("SELECT title FROM tasks WHERE id = :id", id=body.task_id)
            if to and task:
                background.add_task(notify.send, to, *notify.grade_message(task["title"], body.score, body.comment.strip()))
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


class DemoIn(BaseModel):
    student_ids: list[int] = Field(min_length=1, max_length=1000)


@router.get("/grades/demo")
def demo_overview(group: str | None = None, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return demogrades.overview(db, group or None)


@router.post("/grades/demo")
def demo_fill(body: DemoIn, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return {"filled": demogrades.fill(db, body.student_ids)}


@router.delete("/grades/demo")
def demo_clear(group: str | None = None, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return {"removed": demogrades.clear(db, group or None)}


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


# ------------------------------------------------------------------ comments on a submission's code
class CommentIn(BaseModel):
    line: int | None = Field(default=None, ge=1, le=5000)
    text: str = Field(min_length=1, max_length=4000)


def _submission_for(db, sub_id: int, user: CurrentUser) -> dict:
    sub = db.one("SELECT s.id, s.student_id, s.task_id, s.code, t.title FROM submissions s JOIN tasks t ON t.id = s.task_id "
                 "WHERE s.id = :id", id=sub_id)
    if sub is None or (not user.is_teacher and sub["student_id"] != user.student_id):
        raise HTTPException(404, "Попытка не найдена")
    return sub


@router.get("/submissions/{sub_id}/comments")
def list_comments(sub_id: int, user: CurrentUser = Depends(current_user)):
    with session() as db:
        _submission_for(db, sub_id, user)
        rows = db.all("SELECT id, line, author_role, author_name, text, created_at FROM comments "
                      "WHERE submission_id = :id ORDER BY id", id=sub_id)
    return [row_to_dict(r) for r in rows]


@router.post("/submissions/{sub_id}/comments")
def add_comment(sub_id: int, body: CommentIn, background: BackgroundTasks, user: CurrentUser = Depends(current_user)):
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Пустой комментарий")
    with session() as db:
        sub = _submission_for(db, sub_id, user)
        if body.line and body.line > len(sub["code"].splitlines()):
            raise HTTPException(400, "В решении нет такой строки")
        cid = db.insert("INSERT INTO comments(submission_id, line, author_role, author_name, text) VALUES (:s, :l, :r, :n, :x)",
                        s=sub_id, l=body.line, r=user.role, n=user.name, x=text)
        row = db.one("SELECT id, line, author_role, author_name, text, created_at FROM comments WHERE id = :id", id=cid)
        if user.is_teacher and notify.enabled() and (to := notify.recipient(db, sub["student_id"])):
            background.add_task(notify.send, to, *notify.comment_message(sub["title"], body.line, text))
    return row_to_dict(row)


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: int, user: CurrentUser = Depends(current_user)):
    with session() as db:
        c = db.one("SELECT c.id, c.author_role, c.author_name, s.student_id FROM comments c "
                   "JOIN submissions s ON s.id = c.submission_id WHERE c.id = :id", id=comment_id)
        mine = c and (user.is_teacher or (c["author_role"] == "student" and c["student_id"] == user.student_id))
        if not mine:
            raise HTTPException(404, "Комментарий не найден")
        db.run("DELETE FROM comments WHERE id = :id", {"id": comment_id})
    return {"ok": True}


# ------------------------------------------------------------------ teacher overview & task analytics
@router.get("/attention")
def get_attention(group: str | None = None, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return attention.collect(db, group or None)


@router.get("/analytics/tasks")
def get_task_stats(group: str | None = None, _: CurrentUser = Depends(require_teacher)):
    with session() as db:
        return taskstats.compute(db, group or None)


# ------------------------------------------------------------------ scheduled jobs (GitHub Actions)
@router.post("/cron/reminders")
def cron_reminders(x_cron_secret: str | None = Header(default=None)):
    """Deadline reminders by email; called hourly by .github/workflows/reminders.yml with the CRON_SECRET."""
    expected = os.environ.get("CRON_SECRET", "")
    if not expected or not x_cron_secret or not secrets.compare_digest(expected, x_cron_secret):
        raise HTTPException(403, "Неверный ключ планировщика")
    with session() as db:
        return notify.run_reminders(db)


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
        "skills": _skills(sid, st["group_name"]),
    }


def _skills(sid: int, group: str | None) -> dict | None:
    """AI-GradeAnalytics for one student: each rubric criterion per task, the trend forecast, the support rules,
    a rule-based next step and the teacher's goals. Tasks = the student's reviewed tasks."""
    from . import gagoals, gradeadvice, gradeanalytics as ga

    with session() as db:
        recs = [r for r in ga.platform_records(db, group) if r["student_key"] == str(sid)]
        goals = gagoals.listing(db, student_id=sid)
        bank = [row_to_dict(r) for r in db.all("SELECT * FROM tasks WHERE published = 1 ORDER BY id")]
        done = {r["task_id"] for r in db.all("SELECT DISTINCT task_id FROM submissions WHERE student_id = :s", s=sid)}
    recs = [r for r in recs if r["score"] is not None]  # only tasks the student actually did
    goals_out = [{k: g[k] for k in ("id", "task_id", "task_title", "criterion", "baseline_pct", "target_pct", "status",
                                    "status_label", "result_pct", "note", "created_at", "checked_at")} for g in goals]
    if not recs:
        return {"works": [], "criteria": [], "goals": goals_out} if goals_out else None
    a = ga.compute(recs)
    me = a["students"][0]
    wkeys = [w["key"] for w in a["works"]]
    raw = a["raw"][me["key"]]
    criteria = []
    for c in a["criteria"]:
        vals = [round(100 * v["score"] / v["max"], 1) if (v := raw.get(wk, {}).get(c)) and v["score"] is not None else None
                for wk in wkeys]
        known = [v for v in vals if v is not None]
        criteria.append({"name": c, "values": vals, "last": known[-1] if known else None,
                         "level": ga.level_of(known[-1], a["thresholds"]) if known else None,
                         "delta": me["criteria_delta"][c]["delta"]})
    group_tasks = [t for t in bank if grading.applies_to(t, group)]
    cands = gradeadvice.candidates(group_tasks, me["results"][wkeys[-1]]["level"], done)
    return {
        "thresholds": a["thresholds"],
        "works": [{"key": w["key"], "name": w["name"], "pct": me["results"][w["key"]]["pct"],
                   "level": me["results"][w["key"]]["level"]} for w in a["works"]],
        "criteria": criteria, "delta": me["delta"], "forecast": me["forecast"],
        "rules": [{"rule": h["rule"], "text": h["text"]} for h in me["support"]],
        "next": gradeadvice.rule_based(a, me, cands), "goals": goals_out,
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

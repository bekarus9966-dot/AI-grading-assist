"""Import of a class list (.csv / .xlsx): one student per row — name, optional email, optional group.

Header names are recognised loosely (ФИО / Фамилия + Имя + Отчество / name, email / почта, группа / group).
With an email the student's account is linked to this record on first sign-in (see auth._sync_user).
Existing students are matched by email, otherwise by the same name in the same group, and updated, not duplicated.
"""
from __future__ import annotations

import re

from .uploads import UploadError, read_table

MAX_BYTES = 2 * 1024 * 1024
MAX_STUDENTS = 2000
EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

COLS = {
    "name": re.compile(r"^(фио|ф\.и\.о\.?|студент|обучающийся|учащийся|name|full ?name|student)$", re.I),
    "last": re.compile(r"^(фамилия|last ?name|surname)$", re.I),
    "first": re.compile(r"^(имя|first ?name)$", re.I),
    "middle": re.compile(r"^(отчество|middle ?name|patronymic)$", re.I),
    "email": re.compile(r"(e-?mail|почта|адрес)", re.I),
    "group": re.compile(r"^(группа|group|класс|поток)$", re.I),
}


class RosterError(ValueError):
    pass


def _columns(header: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for j, h in enumerate(header):
        h = h.strip()
        for key, rx in COLS.items():
            if key not in found and rx.search(h):
                found[key] = j
                break
    return found


def parse(content: bytes, filename: str, default_group: str | None) -> list[dict]:
    try:
        table = read_table(content, filename)
    except UploadError as exc:
        raise RosterError(str(exc)) from exc
    cols = _columns(table[0])
    body = table[1:]
    if "name" not in cols and "last" not in cols:
        # No recognised header: the first row is data; columns are name, email, group in this order.
        cols = {"name": 0}
        if table[0] and len(table[0]) > 1 and EMAIL_RX.match(table[0][1].strip()):
            cols["email"] = 1
        if len(table[0]) > 2:
            cols["group"] = 2
        body = table
    if len(body) > MAX_STUDENTS:
        raise RosterError(f"Слишком много строк: {len(body)}, максимум {MAX_STUDENTS}")

    def cell(row, key):
        j = cols.get(key)
        return row[j].strip() if j is not None and j < len(row) else ""

    out = []
    for i, row in enumerate(body, start=2 if body is not table else 1):
        if "name" in cols:
            name = " ".join(cell(row, "name").split())
        else:
            name = " ".join(x for x in (cell(row, "last"), cell(row, "first"), cell(row, "middle")) if x)
        email = cell(row, "email").lower()
        group = cell(row, "group") or default_group or ""
        error = None
        if len(name) < 2:
            error = "нет имени"
        elif email and not EMAIL_RX.match(email):
            error = f"неверный email «{email}»"
        elif not group:
            error = "не указана группа (задайте группу по умолчанию)"
        elif len(name) > 120 or len(group) > 40:
            error = "слишком длинное имя или группа"
        out.append({"row": i, "name": name, "email": email or None, "group_name": group, "error": error})
    return out


def plan(db, rows: list[dict]) -> list[dict]:
    """Decide per row: create, update, unchanged, duplicate in file, or error."""
    # Students who signed up before the import have their email on the account, not on the record.
    students = db.all("SELECT s.id, s.name, s.group_name, COALESCE(s.email, u.email) AS email "
                      "FROM students s LEFT JOIN users u ON u.student_id = s.id")
    by_email = {s["email"].lower(): s for s in students if s.get("email")}
    by_name = {(s["name"].lower(), s["group_name"]): s for s in students}
    seen: set = set()
    out = []
    for r in rows:
        r = dict(r)
        if r["error"]:
            r["action"] = "error"
            out.append(r)
            continue
        key = r["email"] or (r["name"].lower(), r["group_name"])
        if key in seen:
            r["action"], r["error"] = "error", "повтор строки в файле"
            out.append(r)
            continue
        seen.add(key)
        match = by_email.get(r["email"]) if r["email"] else None
        match = match or by_name.get((r["name"].lower(), r["group_name"]))
        if match is None:
            r["action"] = "create"
        else:
            r["student_id"] = match["id"]
            same = (match["name"] == r["name"] and match["group_name"] == r["group_name"]
                    and (not r["email"] or (match.get("email") or "").lower() == r["email"]))
            r["action"] = "same" if same else "update"
        out.append(r)
    return out


def apply(db, planned: list[dict]) -> None:
    for r in planned:
        if r["action"] == "create":
            db.run("INSERT INTO students(name, group_name, email) VALUES (:n, :g, :e)",
                   {"n": r["name"], "g": r["group_name"], "e": r["email"]})
        elif r["action"] == "update":
            db.run("UPDATE students SET name = :n, group_name = :g, email = COALESCE(:e, email) WHERE id = :id",
                   {"n": r["name"], "g": r["group_name"], "e": r["email"], "id": r["student_id"]})


def summary(planned: list[dict]) -> dict:
    counts = {k: sum(1 for r in planned if r["action"] == k) for k in ("create", "update", "same", "error")}
    return {"counts": counts, "rows": planned[:500]}

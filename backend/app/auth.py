"""Supabase Auth: verify the user's access token (JWT) and map it to a platform user with a role.

* Auth is ON when SUPABASE_URL is set. Without it (local dev) every request acts as a teacher.
* Tokens are verified with the project's JWKS (asymmetric signing keys, the Supabase default) or,
  for projects on the legacy shared secret, with SUPABASE_JWT_SECRET (HS256).
* Role: emails listed in TEACHER_EMAILS are teachers; everyone else is a student and gets a linked
  row in `students`, so their submissions flow into analytics.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException

from .db import session
from .settings import csv_env

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
JWT_SECRET = os.environ.get("SUPABASE_JWT_SECRET", "")
AUTH_ENABLED = bool(SUPABASE_URL or JWT_SECRET)
TEACHER_EMAILS = {e.lower() for e in csv_env("TEACHER_EMAILS")}

_jwks = jwt.PyJWKClient(f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json", cache_keys=True) if SUPABASE_URL else None


@dataclass
class CurrentUser:
    id: str
    email: str
    role: str  # "teacher" | "student"
    student_id: int | None
    name: str

    @property
    def is_teacher(self) -> bool:
        return self.role == "teacher"


LOCAL_TEACHER = CurrentUser(id="local", email="local@dev", role="teacher", student_id=None, name="Локальный режим")


def verify_token(token: str) -> dict:
    try:
        alg = jwt.get_unverified_header(token).get("alg")
        if alg == "HS256":
            if not JWT_SECRET:
                raise HTTPException(401, "Токен подписан общим секретом, но SUPABASE_JWT_SECRET не задан")
            key = JWT_SECRET
        else:
            if _jwks is None:
                raise HTTPException(401, "SUPABASE_URL не задан — нельзя проверить токен")
            key = _jwks.get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["HS256", "RS256", "ES256"], audience="authenticated")
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Сессия истекла, войдите снова")
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"Недействительный токен: {exc}")


def _sync_user(claims: dict) -> CurrentUser:
    uid, email = claims["sub"], (claims.get("email") or "").lower()
    meta = claims.get("user_metadata") or {}
    name = (meta.get("full_name") or meta.get("name") or email.split("@")[0] or "Без имени").strip()[:120]
    role = "teacher" if email in TEACHER_EMAILS else "student"
    with session() as db:
        user = db.one("SELECT * FROM users WHERE id = :id", id=uid)
        if user is None:
            student_id = None
            if role == "student":
                # A teacher may have imported this student already: take over that record (name, group, history).
                pre = db.one("SELECT s.id FROM students s WHERE lower(s.email) = :e AND NOT EXISTS "
                             "(SELECT 1 FROM users u WHERE u.student_id = s.id) ORDER BY s.id", e=email) if email else None
                student_id = pre["id"] if pre else db.insert(
                    "INSERT INTO students(name, group_name, email) VALUES (:n, :g, :e)",
                    n=name, g=(meta.get("group") or "Без группы").strip()[:40], e=email or None)
            db.run("INSERT INTO users(id, email, role, student_id) VALUES (:id, :e, :r, :s) ON CONFLICT (id) DO NOTHING",
                   {"id": uid, "e": email, "r": role, "s": student_id})
            user = db.one("SELECT * FROM users WHERE id = :id", id=uid)
        elif role == "teacher" and user["role"] != "teacher":  # promoted via TEACHER_EMAILS
            db.run("UPDATE users SET role = 'teacher' WHERE id = :id", {"id": uid})
            user["role"] = "teacher"
        if user["student_id"]:
            st = db.one("SELECT name FROM students WHERE id = :id", id=user["student_id"])
            name = st["name"] if st else name
    return CurrentUser(id=uid, email=email, role=user["role"], student_id=user["student_id"], name=name)


def current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not AUTH_ENABLED:
        return LOCAL_TEACHER
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Требуется вход в систему")
    return _sync_user(verify_token(authorization.split(" ", 1)[1].strip()))


def require_teacher(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_teacher:
        raise HTTPException(403, "Доступно только преподавателю")
    return user

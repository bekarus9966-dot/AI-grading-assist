"""Email notifications to students: a grade or a comment from the teacher, a deadline in 24 hours.

Off unless SMTP is configured (SMTP_HOST and SMTP_FROM). Sending happens in a background task, so a slow mail
server never delays the teacher's request; failures are logged and dropped. A student can turn notifications off
in their profile (students.notify). Deadline reminders are sent once per student and task (table notifications),
triggered by POST /api/cron/reminders from the scheduled GitHub workflow.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from . import grading

log = logging.getLogger("codeassess.notify")

SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "").strip()
APP_URL = os.environ.get("APP_URL", "https://bekarus9966-dot.github.io/AI-grading-assist/").strip()
REMIND_HOURS = 24


def enabled() -> bool:
    return bool(SMTP_HOST and SMTP_FROM)


def send(to: str, subject: str, body: str) -> bool:
    if not enabled() or not to:
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = SMTP_FROM, to, subject
    msg.set_content(f"{body}\n\nОткрыть AI-CodeAssess: {APP_URL}\n\n"
                    "Уведомления можно отключить в профиле (нажмите на своё имя вверху страницы).")
    try:
        if SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20)
            server.starttls(context=ssl.create_default_context())
        with server:
            if SMTP_USER:
                server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:  # never break the request that triggered the email
        log.warning("Email to %s failed: %s", to, exc)
        return False


def recipient(db, student_id: int) -> str | None:
    """The student's email if they want notifications: from the class list, else from their account."""
    st = db.one("SELECT s.notify, s.email, (SELECT u.email FROM users u WHERE u.student_id = s.id ORDER BY u.created_at LIMIT 1) AS account "
                "FROM students s WHERE s.id = :id", id=student_id)
    if not st or not st["notify"]:
        return None
    return st["email"] or st["account"] or None


def grade_message(task_title: str, score: float | None, comment: str) -> tuple[str, str]:
    if score is None:
        return (f"Оценка по «{task_title}» пересчитана",
                f"Преподаватель вернул автоматическую оценку по заданию «{task_title}».")
    text = f"Преподаватель выставил оценку {score:g} по заданию «{task_title}»."
    if comment:
        text += f"\n\nКомментарий: {comment}"
    return f"Оценка по «{task_title}»: {score:g}", text


def comment_message(task_title: str, line: int | None, text: str) -> tuple[str, str]:
    where = f" к строке {line}" if line else ""
    return (f"Комментарий преподавателя: «{task_title}»",
            f"Преподаватель оставил комментарий{where} в вашем решении «{task_title}»:\n\n{text}")


def due_reminders(db, now: datetime | None = None) -> list[dict]:
    """Students to remind: a task due within REMIND_HOURS, nothing submitted, not reminded yet."""
    now = now or datetime.now(timezone.utc)
    soon = now + timedelta(hours=REMIND_HOURS)
    out = []
    tasks = [t for t in db.all("SELECT id, title, deadline, group_name FROM tasks WHERE published = 1 AND deadline IS NOT NULL")
             if (d := grading.parse_utc(t["deadline"])) and now < d <= soon]
    for t in tasks:
        students = db.all(
            "SELECT s.id, s.group_name FROM students s WHERE NOT EXISTS "
            "(SELECT 1 FROM submissions x WHERE x.student_id = s.id AND x.task_id = :t) AND NOT EXISTS "
            "(SELECT 1 FROM notifications n WHERE n.student_id = s.id AND n.kind = 'deadline' AND n.ref = :ref)",
            t=t["id"], ref=str(t["id"]))
        for s in students:
            if grading.applies_to(t, s["group_name"]):
                out.append({"student_id": s["id"], "task": t})
    return out


def run_reminders(db) -> dict:
    if not enabled():
        return {"sent": 0, "skipped": 0, "smtp": False}
    sent = skipped = 0
    for item in due_reminders(db):
        t = item["task"]
        to = recipient(db, item["student_id"])
        hours = max(1, round((grading.parse_utc(t["deadline"]) - datetime.now(timezone.utc)).total_seconds() / 3600))
        ok = to and send(to, f"Срок сдачи «{t['title']}» — через {hours} ч.",
                         f"Задание «{t['title']}» нужно сдать в течение {hours} ч. Решение ещё не отправлено.")
        # Remember the attempt either way: no address or notifications off should not be retried every hour.
        db.run("INSERT INTO notifications(student_id, kind, ref) VALUES (:s, 'deadline', :r) ON CONFLICT DO NOTHING",
               {"s": item["student_id"], "r": str(t["id"])})
        if ok:
            sent += 1
        else:
            skipped += 1
    return {"sent": sent, "skipped": skipped, "smtp": enabled()}

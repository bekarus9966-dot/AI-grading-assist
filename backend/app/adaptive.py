"""Adaptive difficulty: the student's level from their final grades, and which tasks to do next.

Level rules (transparent on purpose, so a student and a teacher can see why):
- everyone starts at level 1 (базовый);
- level L is passed when at least MIN_DONE tasks of difficulty L or harder have a final grade and their mean is
  ≥ LEVEL_UP (solving harder tasks well proves the easier level too);
- if the last 3 graded tasks average below LEVEL_DOWN, the level drops by one (to consolidate the basics).
Next tasks: unsolved or weak (final < RETRY_BELOW) tasks with attempts left, closest to the student's level first,
then tasks on weak topics, then near deadlines.
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import grading
from .bank import LEVELS

LEVEL_UP = 75
LEVEL_DOWN = 50
MIN_DONE = 2
RETRY_BELOW = 60


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def assess(items: list[tuple[dict, dict]]) -> dict:
    """items: (task, grade cell) for every task assigned to the student."""
    finals = {L: [c["final"] for t, c in items if c["final"] is not None and (t.get("difficulty") or 1) == L] for L in LEVELS}

    at_least = {L: [x for M in LEVELS if M >= L for x in finals[M]] for L in LEVELS}
    level = 1
    for L in (1, 2):
        if len(at_least[L]) >= MIN_DONE and _mean(at_least[L]) >= LEVEL_UP:
            level = L + 1
        else:
            break
    reason = {1: "Начальный уровень: решайте базовые задания.",
              2: f"Задания базового уровня и выше решены в среднем на {_mean(at_least[1])} — открыт средний уровень.",
              3: f"Задания среднего уровня и выше решены в среднем на {_mean(at_least[2])} — открыт продвинутый уровень."}[level]

    graded = sorted((c for _, c in items if c["final"] is not None), key=lambda c: c["submitted_at"] or "")
    recent = [c["final"] for c in graded[-3:]]
    lowered = level > 1 and len(recent) == 3 and _mean(recent) < LEVEL_DOWN
    if lowered:
        level -= 1
        reason = f"Последние 3 задания в среднем на {_mean(recent)} — закрепим материал на уровне «{LEVELS[level]}»."

    to_next = None
    if level < 3:
        have = at_least[level]
        if len(have) < MIN_DONE:
            to_next = (f"Решите ещё {MIN_DONE - len(have)} задан. уровня «{LEVELS[level]}» или сложнее "
                       f"со средним баллом от {LEVEL_UP}, чтобы перейти дальше.")
        else:
            to_next = (f"Поднимите средний балл по заданиям уровня «{LEVELS[level]}» и сложнее с {_mean(have)} "
                       f"до {LEVEL_UP} — исправьте слабые решения.")

    # Weak topics: mean final below 70 across the student's graded tasks.
    by_topic: dict[str, list[float]] = {}
    for t, c in items:
        if c["final"] is not None:
            by_topic.setdefault(t["topic"], []).append(c["final"])
    weak_topics = {tp for tp, xs in by_topic.items() if _mean(xs) < 70}

    now = datetime.now(timezone.utc)
    candidates = []
    for t, c in items:
        if c["max_attempts"] and c["attempts"] >= c["max_attempts"]:
            continue
        if c["missing"]:
            continue
        retry = c["final"] is not None
        if retry and c["final"] >= RETRY_BELOW:
            continue
        d = t.get("difficulty") or 1
        deadline = grading.parse_utc(t.get("deadline"))
        days_left = (deadline - now).total_seconds() / 86400 if deadline else None
        rank = abs(d - level) * 10 + (d > level) * 5
        if t["topic"] in weak_topics:
            rank -= 3
        if days_left is not None and days_left <= 7:
            rank -= 6
        if retry:
            why = f"Улучшите результат: сейчас {c['final']:.0f}"
        elif days_left is not None and days_left <= 7:
            why = "Скоро срок сдачи"
        elif t["topic"] in weak_topics:
            why = f"Подтянуть тему «{t['topic']}»"
        elif d == level:
            why = "Подходит под ваш уровень"
        elif d < level:
            why = "Для закрепления"
        else:
            why = "Попробуйте задание посложнее"
        candidates.append((rank, t["id"], {"task_id": t["id"], "title": t["title"], "topic": t["topic"],
                                           "difficulty": d, "reason": why}))
    candidates.sort(key=lambda x: (x[0], x[1]))
    return {
        "level": level, "label": LEVELS[level], "reason": reason, "to_next": to_next, "lowered": lowered,
        "by_level": {str(L): {"done": len(finals[L]), "mean": _mean(finals[L])} for L in LEVELS},
        "next": [x[2] for x in candidates[:3]],
    }


def for_student(db, student_id: int) -> dict:
    data = grading.load(db, student_id=student_id)
    items = [(t, data["cells"][(student_id, t["id"])]) for t in data["tasks"] if (student_id, t["id"]) in data["cells"]]
    return assess(items)

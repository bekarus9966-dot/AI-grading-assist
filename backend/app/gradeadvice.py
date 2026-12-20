"""Personal AI recommendations for students who need support (AI-GradeAnalytics).

Each recommendation names (1) a concrete indicator from the data, (2) the next programming task from the task bank
and (3) the criterion and target value that will show progress. The LLM gets only facts computed by
gradeanalytics.compute and a list of candidate tasks; its answer is then checked against those facts. A
recommendation whose number, work, criterion or task is not in the data is replaced by the rule-based one, so the
teacher never sees an invented figure.
"""
from __future__ import annotations

import json
import logging

from . import llm

log = logging.getLogger("codeassess.gradeadvice")
TOLERANCE = 0.5  # percentage points between the stated and the computed value

SCHEMA = {
    "type": "object",
    "properties": {
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "student_key": {"type": "string"},
                    "indicator": {
                        "type": "object",
                        "properties": {"criterion": {"type": "string"}, "work_key": {"type": "string"},
                                       "value_pct": {"type": "number"}, "text": {"type": "string"}},
                        "required": ["criterion", "work_key", "value_pct", "text"], "additionalProperties": False,
                    },
                    "next_task": {
                        "type": "object",
                        "properties": {"task_id": {"type": "integer"}, "why": {"type": "string"}},
                        "required": ["task_id", "why"], "additionalProperties": False,
                    },
                    "check": {
                        "type": "object",
                        "properties": {"criterion": {"type": "string"}, "target_pct": {"type": "number"},
                                       "text": {"type": "string"}},
                        "required": ["criterion", "target_pct", "text"], "additionalProperties": False,
                    },
                    "advice": {"type": "string"},
                },
                "required": ["student_key", "indicator", "next_task", "check", "advice"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["recommendations"],
    "additionalProperties": False,
}

SYSTEM = (
    "Ты — преподаватель программирования на Python. Для каждого студента из входа подготовь персональную рекомендацию: "
    "indicator — конкретный показатель из данных (критерий, ключ работы work_key и его процент value_pct ровно как во "
    "входе), next_task — одно следующее задание ТОЛЬКО из списка candidates (task_id оттуда) и почему оно подходит, "
    "check — критерий и целевой процент, по которому в следующей работе будет видно продвижение (цель выше текущего "
    "значения), advice — 2–3 предложения, что делать. Используй только числа из входа, ничего не выдумывай. Пиши на русском."
)


def _crit_pct(student: dict, raw: dict, wk: str, c: str) -> float | None:
    v = raw.get(student["key"], {}).get(wk, {}).get(c)
    return round(100 * v["score"] / v["max"], 1) if v and v["score"] is not None else None


def facts(a: dict, student: dict) -> dict:
    """What the model may use about one student: results per work, criterion percentages, rule hits."""
    works = [w["key"] for w in a["works"]]
    names = {w["key"]: w["name"] for w in a["works"]}
    return {
        "student_key": student["key"], "name": student["name"],
        "results": [{"work_key": wk, "work": names[wk], "pct": student["results"][wk]["pct"],
                     "criteria": {c: _crit_pct(student, a["raw"], wk, c) for c in a["criteria"]}} for wk in works],
        "change_pp": student["delta"],
        "support_rules": [h["text"] for h in student["support"]],
    }


def weakest(a: dict, student: dict) -> tuple[str, str, float] | None:
    """(criterion, work_key, pct) of the lowest criterion in the student's latest work with a result."""
    for wk in reversed([w["key"] for w in a["works"]]):
        vals = [(p, c) for c in a["criteria"] if (p := _crit_pct(student, a["raw"], wk, c)) is not None]
        if vals:
            p, c = min(vals)
            return c, wk, p
    return None


def candidates(tasks: list[dict], level: str | None, done: set[int] | None = None, limit: int = 6) -> list[dict]:
    """Published tasks of the difficulty that fits the student's level (low → 1, medium → 2, high → 3), not done yet."""
    want = {"low": 1, "medium": 2, "high": 3}.get(level or "low", 1)
    done = done or set()
    pool = [t for t in tasks if t["id"] not in done] or list(tasks)
    pool.sort(key=lambda t: (abs((t.get("difficulty") or 1) - want), t["id"]))
    return [{"id": t["id"], "title": t["title"], "topic": t["topic"], "difficulty": t.get("difficulty") or 1}
            for t in pool[:limit]]


def rule_based(a: dict, student: dict, cands: list[dict]) -> dict:
    th = a["thresholds"]
    w = weakest(a, student)
    work_names = {x["key"]: x["name"] for x in a["works"]}
    task = cands[0] if cands else None
    if w is None:
        return {"student_key": student["key"], "name": student["name"], "mode": "rules", "grounded": True,
                "indicator": None, "next_task": task and {"task_id": task["id"], "title": task["title"], "why": "Нет оценённых работ — начать с базового задания"},
                "check": None, "advice": "Нет ни одной оценённой работы: сначала выполнить задание, затем оценить прогресс."}
    c, wk, p = w
    target = min(100.0, max(th["pass"], round(p + 15)))
    return {
        "student_key": student["key"], "name": student["name"], "mode": "rules", "grounded": True,
        "indicator": {"criterion": c, "work_key": wk, "work": work_names[wk], "value_pct": p,
                      "text": f"«{c}» в работе «{work_names[wk]}» — {p:g}% (самый слабый критерий в последней работе)"},
        "next_task": task and {"task_id": task["id"], "title": task["title"],
                               "why": f"Задание уровня «{task['difficulty']}» по теме «{task['topic']}» — отработать «{c}»"},
        "check": {"criterion": c, "target_pct": target,
                  "text": f"В следующей работе «{c}» не ниже {target:g}% (сейчас {p:g}%)"},
        "advice": f"Разобрать с преподавателем ошибки по критерию «{c}», выполнить задание «{task['title'] if task else '—'}» "
                  f"и сверить результат с целевым значением.",
    }


def validate(rec: dict, a: dict, student: dict, cands: list[dict]) -> list[str]:
    """Reasons the recommendation is not grounded in the data; empty list = grounded."""
    problems = []
    ind, nxt, chk = rec.get("indicator") or {}, rec.get("next_task") or {}, rec.get("check") or {}
    works = {w["key"] for w in a["works"]}
    if ind.get("criterion") not in a["criteria"]:
        problems.append(f"критерия «{ind.get('criterion')}» нет в данных")
    if ind.get("work_key") not in works:
        problems.append(f"работы «{ind.get('work_key')}» нет в данных")
    if not problems:
        actual = _crit_pct(student, a["raw"], ind["work_key"], ind["criterion"])
        if actual is None or abs(actual - float(ind.get("value_pct", -999))) > TOLERANCE:
            problems.append(f"значение {ind.get('value_pct')}% не совпадает с данными ({actual}%)")
    if nxt.get("task_id") not in {t["id"] for t in cands}:
        problems.append(f"задания #{nxt.get('task_id')} нет среди предложенных")
    if chk.get("criterion") not in a["criteria"]:
        problems.append(f"критерия проверки «{chk.get('criterion')}» нет в данных")
    elif not problems:
        target, now = float(chk.get("target_pct", -1)), float(ind["value_pct"])
        if not (now < target <= 100) and not (now >= 100 and target == 100):
            problems.append(f"цель {chk.get('target_pct')}% должна быть выше текущих {now:g}% и не больше 100%")
    return problems


def generate(a: dict, students: list[dict], tasks: list[dict], done: dict[str, set[int]] | None = None,
             prefer_llm: bool = True) -> dict:
    done = done or {}
    work_names = {w["key"]: w["name"] for w in a["works"]}
    titles = {t["id"]: t["title"] for t in tasks}
    cands = {s["key"]: candidates(tasks, (s["results"].get(a["works"][-1]["key"]) or {}).get("level") if a["works"] else None,
                                  done.get(s["key"])) for s in students}
    rules = {s["key"]: rule_based(a, s, cands[s["key"]]) for s in students}
    if not (prefer_llm and llm.available()):
        return {"mode": "rules", "recommendations": list(rules.values())}
    payload = {"thresholds": a["thresholds"], "students": [facts(a, s) for s in students],
               "candidates": {k: v for k, v in cands.items()}}
    try:
        data, model = llm.complete_json(SYSTEM, "Данные (JSON):\n" + json.dumps(payload, ensure_ascii=False), SCHEMA,
                                        effort="medium")
    except Exception as exc:
        log.warning("LLM recommendations failed, using rules: %s", exc)
        return {"mode": "rules", "fallback_reason": f"{type(exc).__name__}: {exc}"[:300],
                "recommendations": list(rules.values())}
    by_key = {r.get("student_key"): r for r in data.get("recommendations", [])}
    out = []
    for s in students:
        rec = by_key.get(s["key"])
        problems = validate(rec, a, s, cands[s["key"]]) if rec else ["ЖИ не вернул рекомендацию для студента"]
        if problems:
            out.append({**rules[s["key"]], "ai_rejected": problems})
            continue
        ind = rec["indicator"]
        out.append({
            "student_key": s["key"], "name": s["name"], "mode": "llm", "model": model, "grounded": True,
            "indicator": {**ind, "work": work_names[ind["work_key"]]},
            "next_task": {**rec["next_task"], "title": titles.get(rec["next_task"]["task_id"], "")},
            "check": rec["check"], "advice": rec["advice"],
        })
    return {"mode": "llm", "model": model, "recommendations": out}

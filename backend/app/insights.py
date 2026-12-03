"""Teacher-facing conclusions and recommendations: LLM (Claude or Gemini), or transparent rules as fallback."""
from __future__ import annotations

import json
import logging

from . import llm

log = logging.getLogger("codeassess.insights")

SCHEMA = {
    "type": "object",
    "properties": {
        "conclusion": {"type": "string"},
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                    "title": {"type": "string"},
                    "details": {"type": "string"},
                },
                "required": ["priority", "title", "details"],
                "additionalProperties": False,
            },
        },
        "focus_topics": {"type": "array", "items": {"type": "string"}},
        "students_to_help": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "reason": {"type": "string"}, "action": {"type": "string"}},
                "required": ["name", "reason", "action"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["conclusion", "recommendations", "focus_topics", "students_to_help"],
    "additionalProperties": False,
}

SYSTEM = (
    "Ты — методист и аналитик учебных данных. По агрегированным метрикам успеваемости подготовь для преподавателя "
    "краткое аналитическое заключение (4–6 предложений, с конкретными числами) и практические рекомендации: "
    "на какие темы и задания сделать упор, какие типичные ошибки в Python-коде встречаются и как с ними работать, "
    "кому из студентов нужна адресная помощь и какая именно. Не выдумывай данные, которых нет во входе. Пиши на русском."
)


def _compact(a: dict, source: str) -> dict:
    return {
        "source": source,
        "thresholds": a["thresholds"],
        "summary": a["summary"],
        "levels": a["levels"],
        "assessments": [{k: x[k] for k in ("name", "mean", "pass_rate", "count")} for x in a["assessments"][:40]],
        "at_risk_total": a["at_risk_total"],
        "at_risk_top": [{k: x[k] for k in ("name", "mean", "trend", "reasons")} for x in a["at_risk"][:12]],
        "segments": a.get("segments"),
        "clicks_correlation": a.get("clicks_correlation"),
        "error_tags": (a.get("error_tags") or [])[:12],
    }


def rule_based(a: dict, source: str) -> dict:
    s, lv, th = a["summary"], a["levels"], a["thresholds"]
    n = s["students"]
    pct = lambda x: round(100 * x / n) if n else 0  # noqa: E731
    asc = sorted(a["assessments"], key=lambda x: x["mean"])
    hardest, easiest = asc[0], asc[-1]
    parts = [
        f"Проанализировано {n} обучающихся и {s['assessments']} оценочных работ ({s['records']} оценок). "
        f"Средний балл — {s['mean']} (медиана {s['median']}, σ = {s['std']}), успеваемость — {s['pass_rate']}% "
        f"при пороге {th['pass']:g}.",
        f"Высокий уровень у {lv['high']} ({pct(lv['high'])}%), средний — у {lv['medium']} ({pct(lv['medium'])}%), "
        f"низкий — у {lv['low']} ({pct(lv['low'])}%).",
    ]
    if len(asc) > 1:
        parts.append(f"Самая трудная работа — «{hardest['name']}» (средний {hardest['mean']}, сдали {hardest['pass_rate']}%), "
                     f"самая успешная — «{easiest['name']}» ({easiest['mean']}).")
    if s["declining"] or s["improving"]:
        parts.append(f"Положительная динамика у {s['improving']} студентов, отрицательная — у {s['declining']}.")
    if a.get("clicks_correlation") is not None:
        parts.append(f"Корреляция активности в VLE (клики) со средним баллом: r = {a['clicks_correlation']}.")

    recs = []
    if hardest["pass_rate"] < 75 and len(asc) > 1:
        recs.append({"priority": "high", "title": f"Разобрать «{hardest['name']}»",
                     "details": f"Только {hardest['pass_rate']}% сдали работу. Проведите разбор типовых решений и дайте "
                                f"2–3 тренировочные задачи того же типа перед следующей работой."})
    tags = a.get("error_tags") or []
    if tags:
        top = ", ".join(f"«{t['label']}» ({t['count']})" for t in tags[:3])
        recs.append({"priority": "high", "title": "Работа с типичными ошибками в коде",
                     "details": f"Чаще всего встречаются: {top}. Добавьте в задания тесты на эти случаи и короткий "
                                f"чек-лист перед сдачей (пустой ввод, return вместо print, границы циклов)."})
    if a["at_risk_total"]:
        recs.append({"priority": "high" if pct(lv["low"]) >= 20 else "medium", "title": "Адресная поддержка группы риска",
                     "details": f"{a['at_risk_total']} студентов в группе риска. Назначьте консультации и индивидуальные "
                                f"задания по слабым темам, отслеживайте следующую работу."})
    if lv["high"]:
        recs.append({"priority": "low", "title": "Задачи повышенной сложности",
                     "details": f"{lv['high']} студентов стабильно на высоком уровне — предложите им усложнённые задачи "
                                f"или роль наставников в парном программировании."})
    if s["declining"] > s["improving"]:
        recs.append({"priority": "medium", "title": "Отрицательная динамика",
                     "details": "Результаты снижаются у большего числа студентов, чем растут: проверьте нагрузку и "
                                "сложность последних заданий, добавьте промежуточные контрольные точки."})
    if a.get("segments"):
        wd = next((g for g in a["segments"] if g["final_result"] == "Withdrawn"), None)
        if wd:
            recs.append({"priority": "medium", "title": "Профилактика отчислений",
                         "details": f"{wd['students']} студентов покинули курс (Withdrawn). Отслеживайте снижение "
                                    f"активности в VLE и пропуски первых работ как ранние сигналы."})

    focus = [x["name"] for x in asc[:3] if x["mean"] < th["high"]]
    if tags:
        focus += [t["label"] for t in tags[:2]]
    help_list = [{"name": r["name"], "reason": "; ".join(r["reasons"]),
                  "action": "Индивидуальная консультация и повторная попытка по слабой работе"
                  if r["mean"] < th["pass"] else "Проверить причины снижения, дать задание на закрепление"}
                 for r in a["at_risk"][:8]]
    return {"mode": "rules", "conclusion": " ".join(parts), "recommendations": recs,
            "focus_topics": focus, "students_to_help": help_list}


def generate(a: dict, source: str, prefer_llm: bool = True) -> dict:
    if a.get("empty"):
        return {"mode": "rules", "conclusion": "Нет данных для анализа.", "recommendations": [],
                "focus_topics": [], "students_to_help": []}
    if prefer_llm and llm.available():
        try:
            payload = "Метрики (JSON):\n" + json.dumps(_compact(a, source), ensure_ascii=False)
            data, model = llm.complete_json(SYSTEM, payload, SCHEMA, effort="medium")
            return {"mode": "llm", "model": model, **data}
        except Exception as exc:
            log.warning("LLM insights failed, using rules: %s", exc)
            out = rule_based(a, source)
            out["fallback_reason"] = f"{type(exc).__name__}: {exc}"[:300]
            return out
    return rule_based(a, source)

"""Hints for students: point at the next thing to fix without giving away the solution."""
from __future__ import annotations

import json
import logging

from . import llm
from .reviewer import heuristic_review

log = logging.getLogger("codeassess.hints")

HINT_SCHEMA = {
    "type": "object",
    "properties": {"hint": {"type": "string"}},
    "required": ["hint"],
    "additionalProperties": False,
}

SYSTEM = (
    "Ты — наставник по Python. Студент просит подсказку к учебному заданию. "
    "Дай ОДНУ короткую подсказку (2–4 предложения на русском), которая направит к следующему шагу: "
    "на какую ошибку или граничный случай посмотреть, какую идею или встроенную функцию вспомнить. "
    "Запрещено: писать готовое решение, исправленный код или строки кода длиннее одного выражения. "
    "Учитывай предыдущие подсказки и не повторяй их — каждая следующая может быть чуть конкретнее."
)


def _rule_hint(task: dict, code: str, test_results: list[dict], previous: list[str]) -> str:
    review = heuristic_review(task, code, test_results)
    failed = [t for t in test_results if not t.get("passed")]
    candidates = []
    if failed:
        t = failed[0]
        call = f"{task['function_name']}({', '.join(json.dumps(a, ensure_ascii=False) for a in t.get('args', []))})"
        kind = "граничном случае" if t.get("kind") == "edge" else "тесте"
        if t.get("error"):
            candidates.append(f"На {kind} {call} код падает с ошибкой «{t['error']}». Подумайте, какие данные приходят в функцию в этом случае.")
        else:
            candidates.append(f"На {kind} {call} ожидается {json.dumps(t.get('expected'), ensure_ascii=False)}. "
                              "Пройдите по коду вручную с этими входными данными и сравните результат.")
    for issue in review["issues"]:
        if issue["severity"] in ("error", "warning"):
            candidates.append(issue["message"])
    candidates.append("Перечитайте условие: какие граничные случаи в нём названы явно (пустой ввод, регистр, отрицательные числа)?")
    for c in candidates:
        if c not in previous:
            return c
    return candidates[-1]


STYLE = {  # adaptive: how much to explain depends on the student's level (adaptive.py)
    1: "Студент начинающий: объясняй простыми словами, можно назвать нужную конструкцию языка (цикл, условие, метод строки).",
    2: "Студент среднего уровня: укажи направление и что проверить, без пошагового разбора.",
    3: "Студент продвинутый: дай краткий намёк одной-двумя фразами, можно про эффективность и сложность алгоритма.",
}


def generate(task: dict, code: str, test_results: list[dict], previous: list[str], level: int = 1) -> tuple[str, str]:
    """Return (hint text, mode)."""
    if llm.available():
        try:
            visible = [t for t in test_results if t.get("kind") != "edge" or not t.get("passed")]
            user = (
                f"## Задание: {task['title']}\n{task['description']}\n\n"
                f"## Код студента\n```python\n{code[:8000]}\n```\n\n"
                f"## Результаты тестов\n```json\n{json.dumps(visible, ensure_ascii=False)[:4000]}\n```\n\n"
                f"## Уже выданные подсказки\n" + ("\n".join(f"- {p}" for p in previous) or "нет")
            )
            data, _model = llm.complete_json(SYSTEM + " " + STYLE.get(level, STYLE[1]), user, HINT_SCHEMA, effort="low")
            text = str(data.get("hint", "")).strip()
            if text:
                return text[:1200], "llm"
        except Exception as exc:  # fall back to rules on any provider failure
            log.warning("LLM hint failed, using rules: %s", exc)
    return _rule_hint(task, code, test_results, previous), "rules"

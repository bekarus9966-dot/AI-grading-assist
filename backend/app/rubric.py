"""Grading rubric of a task: weights of the four standard criteria plus optional extra criteria.

Stored in tasks.rubric_json as {"weights": {...}, "criteria": [{"name", "description", "weight"}]}; an empty object
means the defaults (60/15/15/10). Weights are percentages and add up to 100 across standard and extra criteria.
Extra criteria ("использовать рекурсию", "без встроенных sort") are judged only by the LLM: in heuristic mode they
are left out and the standard weights are rescaled to 100, so a fallback review never invents a score for them.
"""
from __future__ import annotations

STANDARD = ("correctness", "edge_cases", "quality", "style")
LABELS = {"correctness": "Корректность", "edge_cases": "Граничные случаи", "quality": "Качество кода", "style": "Стиль / PEP 8"}
DEFAULT_WEIGHTS = {"correctness": 60, "edge_cases": 15, "quality": 15, "style": 10}
MAX_CRITERIA = 5


class RubricError(ValueError):
    pass


def normalize(raw: dict | None) -> dict:
    """A complete rubric from what is stored (missing parts filled with defaults)."""
    raw = raw or {}
    weights = {k: int(raw.get("weights", {}).get(k, DEFAULT_WEIGHTS[k])) for k in STANDARD}
    criteria = [{"name": str(c.get("name", "")).strip(), "description": str(c.get("description", "")).strip(),
                 "weight": int(c.get("weight", 0))} for c in raw.get("criteria", []) or []]
    return {"weights": weights, "criteria": criteria}


def validate(raw: dict | None) -> dict:
    """Normalized rubric, or RubricError with a message for the task editor."""
    r = normalize(raw)
    if any(w < 0 or w > 100 for w in r["weights"].values()):
        raise RubricError("Вес критерия — от 0 до 100")
    if len(r["criteria"]) > MAX_CRITERIA:
        raise RubricError(f"Не больше {MAX_CRITERIA} дополнительных критериев")
    names = set()
    for c in r["criteria"]:
        if not 2 <= len(c["name"]) <= 80:
            raise RubricError("Название дополнительного критерия — от 2 до 80 символов")
        if c["name"].lower() in names:
            raise RubricError(f"Критерий «{c['name']}» указан дважды")
        names.add(c["name"].lower())
        if not 1 <= c["weight"] <= 100:
            raise RubricError(f"Вес критерия «{c['name']}» — от 1 до 100")
        if len(c["description"]) > 500:
            raise RubricError(f"Описание критерия «{c['name']}» длиннее 500 символов")
    total = sum(r["weights"].values()) + sum(c["weight"] for c in r["criteria"])
    if total != 100:
        raise RubricError(f"Сумма весов должна быть 100, сейчас {total}")
    if r["weights"]["correctness"] == 0:
        raise RubricError("Корректность (прохождение тестов) должна иметь ненулевой вес")
    return r


def is_default(r: dict) -> bool:
    return r["weights"] == DEFAULT_WEIGHTS and not r["criteria"]


def stored(r: dict) -> dict:
    """What to keep in tasks.rubric_json: nothing for the default rubric."""
    return {} if is_default(r) else r


def effective_weights(r: dict, with_criteria: bool) -> dict[str, float]:
    """Weights (fractions summing to 1) actually applied. Without extra-criteria scores, standard weights are rescaled."""
    w: dict[str, float] = {k: float(v) for k, v in r["weights"].items()}
    if with_criteria:
        for c in r["criteria"]:
            w[f"criterion:{c['name']}"] = float(c["weight"])
    total = sum(w.values()) or 1.0
    return {k: v / total for k, v in w.items()}


def final_score(scores: dict[str, float], criteria_scores: dict[str, float], r: dict) -> tuple[float, dict[str, float]]:
    """(0–100 final score, weights in percent that were applied)."""
    with_criteria = bool(r["criteria"]) and all(c["name"] in criteria_scores for c in r["criteria"])
    weights = effective_weights(r, with_criteria)
    total = 0.0
    for key, w in weights.items():
        value = criteria_scores[key.split(":", 1)[1]] if key.startswith("criterion:") else scores[key]
        total += value * w
    return round(max(0.0, min(100.0, total)), 1), {k: round(v * 100, 1) for k, v in weights.items()}

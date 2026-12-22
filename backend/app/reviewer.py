"""AI code review: LLM (Claude or Gemini) with structured JSON output, deterministic AST heuristics as fallback."""
from __future__ import annotations

import ast
import json
import logging
import re

from . import llm, rubric
from .tags import TAG_LABELS

log = logging.getLogger("codeassess.reviewer")

# --------------------------------------------------------------------------- heuristics
SNAKE = re.compile(r"^_?[a-z][a-z0-9_]*$")


def _depth(node: ast.AST, level: int = 0) -> int:
    nested = (ast.For, ast.While, ast.If, ast.With, ast.Try)
    best = level
    for child in ast.iter_child_nodes(node):
        best = max(best, _depth(child, level + 1 if isinstance(child, nested) else level))
    return best


def _clamp(x: float) -> float:
    return round(max(0.0, min(100.0, x)), 1)


def _rubric(task: dict) -> dict:
    return rubric.normalize(task.get("rubric"))


def _final(task: dict, scores: dict, criteria: list[dict] | None = None) -> tuple[float, dict]:
    """Final score by the task's rubric and the weights applied (percent)."""
    return rubric.final_score(scores, {c["name"]: c["score"] for c in criteria or []}, _rubric(task))


def fallback_kind(reason: str | None) -> str | None:
    """What went wrong with the AI review, for a message a student understands (the raw reason is for teachers)."""
    if not reason:
        return None
    r = reason.lower()
    if "location is not supported" in r or "failed_precondition" in r:
        return "region"
    if "429" in r or "quota" in r or "resource_exhausted" in r or "rate" in r:
        return "quota"
    if "503" in r or "overloaded" in r or "unavailable" in r or "500" in r:
        return "busy"
    if "timeout" in r or "504" in r or "deadline" in r:
        return "timeout"
    return "other"


def heuristic_review(task: dict, code: str, test_results: list[dict], stderr: str = "") -> dict:
    issues: list[dict] = []
    tags: list[str] = []

    def add(tag: str, message: str, severity: str = "warning", line: int | None = None):
        if tag not in tags:
            tags.append(tag)
        issues.append({"severity": severity, "line": line, "message": message, "tag": tag})

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        add("syntax_error", f"Синтаксическая ошибка: {exc.msg}", "error", exc.lineno)
        zero = {"correctness": 0.0, "edge_cases": 0.0, "quality": 0.0, "style": 0.0}
        _, weights = _final(task, zero)
        return {"mode": "heuristic", "score": 0.0, **zero, "issues": issues, "error_tags": tags, "weights": weights,
                "criteria": [], "summary": f"Код не компилируется (строка {exc.lineno}): {exc.msg}. Исправьте синтаксис и запустите снова."}

    total = len(test_results)
    passed = sum(1 for r in test_results if r.get("passed"))
    correctness = 100.0 * passed / total if total else 50.0
    edge = [r for r in test_results if r.get("kind") == "edge"]
    edge_cases = 100.0 * sum(1 for r in edge if r.get("passed")) / len(edge) if edge else correctness

    timed_out = total > 0 and all(str(r.get("error") or "").startswith("TimeoutError") for r in test_results)
    if timed_out:  # one remark instead of the same one for every test
        add("infinite_loop_risk", "Выполнение остановлено по времени, ни один тест не завершился. Проверьте условие выхода из цикла", "error")
    for r in [] if timed_out else test_results:
        if r.get("error"):
            etype = str(r["error"]).split(":", 1)[0].strip() or "Error"
            add(f"runtime:{etype}", f"Тест {r.get('args')} упал с ошибкой: {r['error']}", "error")
        elif not r.get("passed"):
            if r.get("kind") == "edge":
                if r.get("args") in ([[]], [""], [[], 1]):
                    add("no_edge_case_empty", f"Пустой ввод {r.get('args')} обработан неверно: ожидалось {r.get('expected')!r}, получено {r.get('actual')!r}")
                else:
                    add("wrong_answer", f"Граничный случай {r.get('args')}: ожидалось {r.get('expected')!r}, получено {r.get('actual')!r}")
            else:
                add("wrong_answer", f"Тест {r.get('args')}: ожидалось {r.get('expected')!r}, получено {r.get('actual')!r}", "error")

    quality, style = 100.0, 100.0
    fname = task.get("function_name")
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    fn = funcs.get(fname)
    if fn is None:
        add("missing_function", f"Не найдена функция {fname}()", "error")
        quality -= 50
    else:
        body = [b for b in fn.body if not (isinstance(b, ast.Expr) and isinstance(getattr(b, "value", None), ast.Constant))]
        if len(body) == 1 and isinstance(body[0], ast.Pass):
            add("not_implemented", f"Функция {fname}() содержит только pass", "error", fn.lineno)
            quality -= 60
        has_return = any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(fn))
        has_print = any(isinstance(n, ast.Call) and getattr(n.func, "id", None) == "print" for n in ast.walk(fn))
        if has_print and not has_return:
            add("print_instead_of_return", "Функция печатает результат вместо return", "error", fn.lineno)
            quality -= 25
        if ast.get_docstring(fn) is None:
            add("missing_docstring", f"У функции {fname}() нет docstring", "info", fn.lineno)
            style -= 10
        length = (getattr(fn, "end_lineno", fn.lineno) or fn.lineno) - fn.lineno + 1
        if length > 30:
            add("long_function", f"Функция занимает {length} строк — разбейте на части", "info", fn.lineno)
            quality -= 10
        if _depth(fn) > 3:
            add("deep_nesting", "Вложенность блоков больше 3 уровней", "warning", fn.lineno)
            quality -= 15
        for call in ast.walk(fn):
            if (isinstance(call, ast.Call) and getattr(call.func, "id", None) == "range" and len(call.args) >= 2
                    and isinstance(call.args[0], ast.Constant) and call.args[0].value == 1
                    and isinstance(call.args[1], ast.Call) and getattr(call.args[1].func, "id", None) == "len"):
                add("off_by_one", "range(1, len(...)) пропускает первый элемент — индексы начинаются с 0", "error", call.lineno)
                quality -= 15
        if fname == "binary_search":
            loops = [n for n in ast.walk(fn) if isinstance(n, ast.For)]
            if loops and not any(isinstance(n, ast.While) for n in ast.walk(fn)):
                add("linear_search_instead", "Используется перебор for вместо деления отрезка пополам (O(n) вместо O(log n))", "warning")
                quality -= 25

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            add("bare_except", "Голый except: перехватывает всё, включая KeyboardInterrupt", "warning", node.lineno)
            quality -= 15
        if isinstance(node, ast.Global):
            add("global_state", "Использование global ухудшает тестируемость", "warning", node.lineno)
            quality -= 10
        if isinstance(node, ast.FunctionDef) and not SNAKE.match(node.name):
            add("naming", f"Имя функции {node.name} не в snake_case", "info", node.lineno)
            style -= 10
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and not SNAKE.match(node.id) and not node.id.isupper():
            add("naming", f"Имя переменной {node.id} не в snake_case", "info", node.lineno)
            style -= 5
    long_lines = [i for i, ln in enumerate(code.splitlines(), 1) if len(ln) > 100]
    if long_lines:
        add("long_lines", f"Строки длиннее 100 символов: {long_lines[:5]}", "info", long_lines[0])
        style -= min(20, 5 * len(long_lines))

    scores = {"correctness": _clamp(correctness), "edge_cases": _clamp(edge_cases), "quality": _clamp(quality), "style": _clamp(style)}
    score, weights = _final(task, scores)
    if total and passed == total and not [i for i in issues if i["severity"] != "info"]:
        summary = f"Все {total} тестов пройдены, существенных замечаний нет. Итоговый балл {score}."
    else:
        main = [TAG_LABELS.get(t, t) for t in tags[:3]]
        summary = (f"Пройдено тестов: {passed}/{total}. Итоговый балл {score}. "
                   + (f"Основные проблемы: {', '.join(main)}." if main else ""))
    return {"mode": "heuristic", "score": score, **scores, "issues": issues, "error_tags": tags, "summary": summary,
            "weights": weights, "criteria": []}


# --------------------------------------------------------------------------- LLM
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "correctness": {"type": "integer", "description": "0-100: логика и соответствие заданию"},
        "edge_cases": {"type": "integer", "description": "0-100: обработка граничных случаев"},
        "quality": {"type": "integer", "description": "0-100: структура, алгоритм, эффективность"},
        "style": {"type": "integer", "description": "0-100: читаемость, PEP 8, именование, docstring"},
        "summary": {"type": "string"},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["error", "warning", "info"]},
                    "line": {"type": "integer", "description": "номер строки или 0, если не относится к строке"},
                    "message": {"type": "string"},
                    "tag": {"type": "string"},
                },
                "required": ["severity", "line", "message", "tag"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["correctness", "edge_cases", "quality", "style", "summary", "issues"],
    "additionalProperties": False,
}

SYSTEM = (
    "Ты — преподаватель программирования на Python и проверяешь учебные решения студентов. "
    "Оцени решение по четырём критериям (0–100): correctness, edge_cases, quality, style. "
    "Опирайся на результаты автотестов: если тесты падают, correctness не может быть высоким. "
    "В issues перечисли конкретные проблемы с номером строки и понятным студенту объяснением, как исправить. "
    "Поле tag заполняй одним из словаря: " + ", ".join(TAG_LABELS) + " (или runtime:<ИмяИсключения>). "
    "summary — 2–4 предложения на русском: что хорошо, что исправить в первую очередь. Пиши на русском языке."
)


def _schema_and_prompt(r: dict) -> tuple[dict, str]:
    """Review schema and the rubric part of the prompt; extra criteria add a scored list to the answer."""
    if not r["criteria"]:
        return REVIEW_SCHEMA, ""
    schema = json.loads(json.dumps(REVIEW_SCHEMA))
    names = [c["name"] for c in r["criteria"]]
    schema["properties"]["criteria"] = {
        "type": "array",
        "description": "оценка по каждому дополнительному критерию преподавателя",
        "items": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "enum": names},
                "score": {"type": "integer", "description": "0-100"},
                "comment": {"type": "string", "description": "одно предложение: выполнен ли критерий и почему"},
            },
            "required": ["name", "score", "comment"],
            "additionalProperties": False,
        },
    }
    schema["required"] = [*schema["required"], "criteria"]
    lines = "\n".join(f"- {c['name']}" + (f": {c['description']}" if c["description"] else "") for c in r["criteria"])
    return schema, f"## Дополнительные критерии преподавателя (оцени каждый 0–100 в поле criteria)\n{lines}\n\n"


def llm_review(task: dict, code: str, test_results: list[dict], stdout: str, stderr: str) -> dict:
    r = _rubric(task)
    schema, extra = _schema_and_prompt(r)
    numbered = "\n".join(f"{i:>3}| {ln}" for i, ln in enumerate(code.splitlines(), 1))
    user = (
        f"## Задание: {task['title']} (тема: {task['topic']})\n{task['description']}\n\n{extra}"
        f"## Код студента\n```python\n{numbered}\n```\n\n"
        f"## Результаты автотестов\n```json\n{json.dumps(test_results, ensure_ascii=False)[:6000]}\n```\n\n"
        f"## stdout\n{stdout[:2000]}\n## stderr\n{stderr[:2000]}"
    )
    data, model = llm.complete_json(SYSTEM, user, schema, effort="low")

    # Correctness is anchored to the actual test run so the grade stays reproducible.
    total = len(test_results)
    if total:
        data["correctness"] = round(100.0 * sum(1 for r in test_results if r.get("passed")) / total, 1)
    scores = {k: _clamp(float(data[k])) for k in rubric.STANDARD}
    wanted = {c["name"] for c in r["criteria"]}
    criteria = list({c["name"]: {"name": c["name"], "score": _clamp(float(c["score"])), "comment": str(c.get("comment", ""))}
                     for c in data.get("criteria", []) or [] if c.get("name") in wanted}.values())
    issues = [{**i, "line": i.get("line") or None} for i in data.get("issues", [])]
    tags = list(dict.fromkeys(i["tag"] for i in issues if i.get("tag")))
    score, weights = _final(task, scores, criteria)
    return {"mode": "llm", "model": model, "score": score, **scores, "weights": weights, "criteria": criteria,
            "issues": issues, "error_tags": tags, "summary": data["summary"]}


def review(task: dict, code: str, test_results: list[dict], stdout: str = "", stderr: str = "", prefer_llm: bool = True) -> dict:
    if prefer_llm and llm.available():
        try:
            return llm_review(task, code, test_results, stdout, stderr)
        except Exception as exc:
            log.warning("LLM review failed, using heuristics: %s", exc)
            result = heuristic_review(task, code, test_results, stderr)
            result["fallback_reason"] = f"{type(exc).__name__}: {exc}"[:300]
            result["fallback_kind"] = fallback_kind(result["fallback_reason"])
            return result
    return heuristic_review(task, code, test_results, stderr)

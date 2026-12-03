"""Demo data: Python tasks with tests, students and synthetic reviewed submissions."""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

TASKS = [
    {
        "title": "Сумма чётных чисел",
        "topic": "Циклы и условия",
        "description": "Напишите функцию sum_even(nums), которая возвращает сумму всех чётных чисел списка. "
                       "Для пустого списка верните 0. Отрицательные числа тоже учитываются.",
        "function_name": "sum_even",
        "starter_code": "def sum_even(nums):\n    \"\"\"Вернуть сумму чётных чисел списка.\"\"\"\n    # ваш код\n    pass\n\n\nprint(sum_even([1, 2, 3, 4]))\n",
        "tests": [
            {"args": [[1, 2, 3, 4]], "expected": 6, "kind": "basic"},
            {"args": [[10, 15, 20]], "expected": 30, "kind": "basic"},
            {"args": [[]], "expected": 0, "kind": "edge"},
            {"args": [[-2, 3, -4]], "expected": -6, "kind": "edge"},
            {"args": [[1, 3, 5]], "expected": 0, "kind": "edge"},
        ],
    },
    {
        "title": "Палиндром",
        "topic": "Строки",
        "description": "Напишите функцию is_palindrome(s), которая возвращает True, если строка является палиндромом "
                       "без учёта регистра, пробелов и знаков препинания. Пустая строка — палиндром.",
        "function_name": "is_palindrome",
        "starter_code": "def is_palindrome(s):\n    \"\"\"Проверить, является ли строка палиндромом.\"\"\"\n    pass\n\n\nprint(is_palindrome('Казак'))\n",
        "tests": [
            {"args": ["Казак"], "expected": True, "kind": "basic"},
            {"args": ["python"], "expected": False, "kind": "basic"},
            {"args": ["А роза упала на лапу Азора"], "expected": True, "kind": "basic"},
            {"args": [""], "expected": True, "kind": "edge"},
            {"args": ["Was it a car, or a cat I saw?"], "expected": True, "kind": "edge"},
        ],
    },
    {
        "title": "Частота слов",
        "topic": "Словари",
        "description": "Напишите функцию word_freq(text), возвращающую словарь {слово: количество}. "
                       "Слова приводятся к нижнему регистру, разделитель — пробельные символы. Для пустой строки — {}.",
        "function_name": "word_freq",
        "starter_code": "def word_freq(text):\n    \"\"\"Подсчитать частоту слов.\"\"\"\n    pass\n\n\nprint(word_freq('a b A'))\n",
        "tests": [
            {"args": ["a b a"], "expected": {"a": 2, "b": 1}, "kind": "basic"},
            {"args": ["Мир мир МИР"], "expected": {"мир": 3}, "kind": "basic"},
            {"args": [""], "expected": {}, "kind": "edge"},
            {"args": ["  x   y  "], "expected": {"x": 1, "y": 1}, "kind": "edge"},
        ],
    },
    {
        "title": "Бинарный поиск",
        "topic": "Алгоритмы",
        "description": "Напишите функцию binary_search(arr, x) для отсортированного списка arr. "
                       "Верните индекс x или -1, если элемента нет. Сложность — O(log n).",
        "function_name": "binary_search",
        "starter_code": "def binary_search(arr, x):\n    \"\"\"Индекс x в отсортированном arr или -1.\"\"\"\n    pass\n\n\nprint(binary_search([1, 3, 5, 7], 5))\n",
        "tests": [
            {"args": [[1, 3, 5, 7], 5], "expected": 2, "kind": "basic"},
            {"args": [[1, 3, 5, 7], 1], "expected": 0, "kind": "basic"},
            {"args": [[1, 3, 5, 7], 4], "expected": -1, "kind": "basic"},
            {"args": [[], 1], "expected": -1, "kind": "edge"},
            {"args": [[2], 2], "expected": 0, "kind": "edge"},
            {"args": [[1, 3, 5, 7], 7], "expected": 3, "kind": "edge"},
        ],
    },
]

STUDENTS = [
    "Иванов Алексей", "Петрова Мария", "Сидоров Дмитрий", "Кузнецова Анна", "Смирнов Илья",
    "Попова Екатерина", "Волков Никита", "Соколова Дарья", "Лебедев Артём", "Козлова Софья",
    "Новиков Максим", "Морозова Полина",
]

# Error tags the heuristic/LLM reviewer can emit; weights reflect typical novice mistakes per topic.
TAG_POOL = {
    "Циклы и условия": ["no_edge_case_empty", "print_instead_of_return", "wrong_condition"],
    "Строки": ["no_normalization", "no_edge_case_empty", "naming"],
    "Словари": ["no_edge_case_empty", "manual_split", "missing_docstring"],
    "Алгоритмы": ["off_by_one", "linear_search_instead", "no_edge_case_empty", "infinite_loop_risk"],
}


def _ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def seed(db) -> None:
    rng = random.Random(42)
    for t in TASKS:
        db.run(
            "INSERT INTO tasks(title, topic, description, function_name, starter_code, tests_json) "
            "VALUES (:title, :topic, :description, :function_name, :starter_code, :tests_json)",
            {**{k: t[k] for k in ("title", "topic", "description", "function_name", "starter_code")},
             "tests_json": json.dumps(t["tests"], ensure_ascii=False)},
        )
    for i, name in enumerate(STUDENTS):
        db.run("INSERT INTO students(name, group_name) VALUES (:n, :g)", {"n": name, "g": "ПИ-21" if i % 2 == 0 else "ПИ-22"})

    task_rows = db.all("SELECT id, topic, tests_json FROM tasks ORDER BY id")
    student_ids = [r["id"] for r in db.all("SELECT id FROM students ORDER BY id")]
    for sid in student_ids:
        ability = rng.uniform(30, 95)
        trend = rng.uniform(-8, 8)
        for k, row in enumerate(task_rows):
            tid, topic, tests_json = row["id"], row["topic"], row["tests_json"]
            if rng.random() < 0.08:  # some students skip a task
                continue
            difficulty = [0, -5, -8, -15][k]
            score = max(0.0, min(100.0, ability + trend * k + difficulty + rng.gauss(0, 7)))
            total = len(json.loads(tests_json))
            passed = round(total * min(1.0, score / 90))
            n_tags = 0 if score >= 85 else 1 if score >= 60 else 2 if score >= 40 else 3
            tags = rng.sample(TAG_POOL[topic], k=min(n_tags, len(TAG_POOL[topic])))
            when = _ago((4 - k) * 7)
            sub_id = db.insert(
                "INSERT INTO submissions(task_id, student_id, code, tests_passed, tests_total, created_at) "
                "VALUES (:t, :s, :c, :p, :n, :w)",
                t=tid, s=sid, c="# демо-решение (сгенерировано seed)\n", p=passed, n=total, w=when,
            )
            issues = [{"severity": "warning", "line": None, "message": f"Демо-замечание: {t}", "tag": t} for t in tags]
            db.run(
                "INSERT INTO reviews(submission_id, mode, score, correctness, quality, style, edge_cases, summary, "
                "issues_json, error_tags_json, created_at) VALUES (:sub, 'seed', :score, :cor, :q, :st, :e, :sum, :iss, :tags, :w)",
                {"sub": sub_id, "score": round(score, 1), "cor": round(100 * passed / total, 1),
                 "q": round(min(100, score + rng.gauss(0, 8)), 1), "st": round(min(100, score + rng.gauss(5, 8)), 1),
                 "e": round(max(0, score - 10 * len(tags)), 1), "sum": "Демонстрационная оценка (seed-данные).",
                 "iss": json.dumps(issues, ensure_ascii=False), "tags": json.dumps(tags), "w": when},
            )

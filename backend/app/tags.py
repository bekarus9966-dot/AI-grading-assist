"""Vocabulary of error tags shared by reviewers, analytics and insights."""

TAG_LABELS: dict[str, str] = {
    "syntax_error": "Синтаксическая ошибка",
    "runtime_error": "Ошибка выполнения",
    "missing_function": "Нет требуемой функции",
    "not_implemented": "Функция не реализована (pass)",
    "wrong_answer": "Неверный результат на тестах",
    "wrong_condition": "Ошибка в условии",
    "no_edge_case_empty": "Не обработан пустой ввод",
    "print_instead_of_return": "print вместо return",
    "no_normalization": "Нет нормализации строки (регистр/пробелы)",
    "manual_split": "Ручной разбор строки вместо split()",
    "off_by_one": "Ошибка на единицу (границы)",
    "linear_search_instead": "Линейный поиск вместо бинарного",
    "infinite_loop_risk": "Риск бесконечного цикла",
    "bare_except": "Голый except",
    "deep_nesting": "Глубокая вложенность",
    "long_function": "Слишком длинная функция",
    "global_state": "Использование global",
    "naming": "Нарушение соглашений об именах (PEP 8)",
    "missing_docstring": "Нет docstring",
    "long_lines": "Строки длиннее 100 символов",
    "inefficient": "Неэффективный алгоритм",
}

WEIGHTS = {"correctness": 0.6, "edge_cases": 0.15, "quality": 0.15, "style": 0.10}


def label(tag: str) -> str:
    if tag.startswith("runtime:"):
        return f"Ошибка выполнения ({tag.split(':', 1)[1]})"
    return TAG_LABELS.get(tag, tag)

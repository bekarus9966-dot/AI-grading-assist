"""Task bank: a basic Python course in three difficulty levels.

difficulty: 1 — базовый, 2 — средний, 3 — продвинутый. Expected values are checked against
reference solutions in tests/test_bank.py (the solutions are kept out of the app on purpose).
Results are compared in Python with ==, so expected values are JSON: lists, not tuples.
"""
from __future__ import annotations

import json

LEVELS = {1: "Базовый", 2: "Средний", 3: "Продвинутый"}

# Difficulty of the original demo tasks (they predate the difficulty column).
DEMO_DIFFICULTY = {"Сумма чётных чисел": 1, "Палиндром": 2, "Частота слов": 2, "Бинарный поиск": 3}


def _starter(fn: str, params: str, doc: str, example: str) -> str:
    return f'def {fn}({params}):\n    """{doc}"""\n    # ваш код\n    pass\n\n\nprint({fn}({example}))\n'


def _t(args: list, expected, kind: str = "basic") -> dict:
    return {"args": args, "expected": expected, "kind": kind}


BANK: list[dict] = [
    # ---------- 1. Базовый ----------
    {
        "title": "Максимум из трёх", "topic": "Условия", "difficulty": 1, "function_name": "max3",
        "description": "Напишите функцию max3(a, b, c), которая возвращает наибольшее из трёх чисел. "
                       "Встроенную функцию max() не используйте — решите через условия.",
        "starter": ("a, b, c", "Вернуть наибольшее из трёх чисел.", "3, 7, 5"),
        "tests": [_t([3, 7, 5], 7), _t([10, 2, 3], 10), _t([1, 2, 9], 9),
                  _t([4, 4, 4], 4, "edge"), _t([-5, -2, -9], -2, "edge"), _t([2.5, 2.4, 1], 2.5, "edge")],
    },
    {
        "title": "Високосный год", "topic": "Условия", "difficulty": 1, "function_name": "is_leap",
        "description": "Напишите функцию is_leap(year): True, если год високосный. Год високосный, если делится на 4, "
                       "но не на 100, либо делится на 400.",
        "starter": ("year", "Проверить, является ли год високосным.", "2024"),
        "tests": [_t([2024], True), _t([2023], False), _t([2000], True),
                  _t([1900], False, "edge"), _t([2100], False, "edge"), _t([4], True, "edge")],
    },
    {
        "title": "FizzBuzz", "topic": "Циклы и условия", "difficulty": 1, "function_name": "fizzbuzz",
        "description": "Напишите функцию fizzbuzz(n), возвращающую список строк для чисел от 1 до n: "
                       "«Fizz» для кратных 3, «Buzz» для кратных 5, «FizzBuzz» для кратных 15, иначе само число строкой. "
                       "Для n < 1 верните пустой список.",
        "starter": ("n", "Список строк FizzBuzz от 1 до n.", "5"),
        "tests": [_t([5], ["1", "2", "Fizz", "4", "Buzz"]),
                  _t([15], ["1", "2", "Fizz", "4", "Buzz", "Fizz", "7", "8", "Fizz", "Buzz", "11", "Fizz", "13", "14", "FizzBuzz"]),
                  _t([1], ["1"], "edge"), _t([0], [], "edge"), _t([-3], [], "edge")],
    },
    {
        "title": "Сумма цифр", "topic": "Циклы", "difficulty": 1, "function_name": "digit_sum",
        "description": "Напишите функцию digit_sum(n), которая возвращает сумму цифр целого числа n. "
                       "Знак минус не учитывается: digit_sum(-123) == 6.",
        "starter": ("n", "Сумма цифр целого числа.", "123"),
        "tests": [_t([123], 6), _t([9999], 36), _t([505], 10),
                  _t([0], 0, "edge"), _t([-123], 6, "edge"), _t([1000000], 1, "edge")],
    },
    {
        "title": "Факториал", "topic": "Циклы", "difficulty": 1, "function_name": "factorial",
        "description": "Напишите функцию factorial(n) для целого n ≥ 0: произведение 1·2·…·n. По определению 0! = 1. "
                       "Используйте цикл, а не math.factorial.",
        "starter": ("n", "Вернуть n!.", "5"),
        "tests": [_t([5], 120), _t([3], 6), _t([10], 3628800),
                  _t([0], 1, "edge"), _t([1], 1, "edge"), _t([20], 2432902008176640000, "edge")],
    },
    {
        "title": "Подсчёт гласных", "topic": "Строки", "difficulty": 1, "function_name": "count_vowels",
        "description": "Напишите функцию count_vowels(s), возвращающую количество гласных в строке — русских "
                       "(а е ё и о у ы э ю я) и английских (a e i o u), без учёта регистра.",
        "starter": ("s", "Количество гласных в строке.", "'Привет, мир'"),
        "tests": [_t(["Привет, мир"], 3), _t(["Hello World"], 3), _t(["Ёжик в тумане"], 5),
                  _t([""], 0, "edge"), _t(["bcd 123"], 0, "edge"), _t(["AEIOU"], 5, "edge")],
    },
    {
        "title": "Слова в обратном порядке", "topic": "Строки", "difficulty": 1, "function_name": "reverse_words",
        "description": "Напишите функцию reverse_words(s), которая возвращает строку из тех же слов в обратном порядке, "
                       "разделённых одним пробелом. Лишние пробелы по краям и между словами убираются.",
        "starter": ("s", "Слова строки в обратном порядке.", "'один два три'"),
        "tests": [_t(["один два три"], "три два один"), _t(["hello world"], "world hello"),
                  _t(["  много   пробелов  тут "], "тут пробелов много", "edge"), _t([""], "", "edge"), _t(["слово"], "слово", "edge")],
    },
    {
        "title": "Среднее значение", "topic": "Списки", "difficulty": 1, "function_name": "average",
        "description": "Напишите функцию average(nums), возвращающую среднее арифметическое списка, округлённое "
                       "до 2 знаков (round). Для пустого списка верните None — делить на ноль нельзя.",
        "starter": ("nums", "Среднее арифметическое, округлённое до 2 знаков.", "[1, 2, 3, 4]"),
        "tests": [_t([[1, 2, 3, 4]], 2.5), _t([[10, 20, 30]], 20), _t([[1, 2]], 1.5),
                  _t([[]], None, "edge"), _t([[7]], 7, "edge"), _t([[1, 1, 2]], 1.33, "edge"), _t([[-4, 4]], 0, "edge")],
    },
    # ---------- 2. Средний ----------
    {
        "title": "Уникальные элементы", "topic": "Списки", "difficulty": 2, "function_name": "unique",
        "description": "Напишите функцию unique(items), которая возвращает новый список без повторов, "
                       "сохраняя порядок первого появления. Исходный список не изменяйте.",
        "starter": ("items", "Список без повторов в порядке первого появления.", "[3, 1, 3, 2, 1]"),
        "tests": [_t([[3, 1, 3, 2, 1]], [3, 1, 2]), _t([["a", "b", "a"]], ["a", "b"]),
                  _t([[]], [], "edge"), _t([[5, 5, 5]], [5], "edge"), _t([[1, 2, 3]], [1, 2, 3], "edge")],
    },
    {
        "title": "Второй максимум", "topic": "Списки", "difficulty": 2, "function_name": "second_max",
        "description": "Напишите функцию second_max(nums), возвращающую второе по величине различное значение списка. "
                       "Если такого нет (меньше двух различных чисел) — верните None. Не сортируйте весь список.",
        "starter": ("nums", "Второе по величине различное значение или None.", "[4, 1, 7, 3]"),
        "tests": [_t([[4, 1, 7, 3]], 4), _t([[10, 20]], 10), _t([[7, 7, 5]], 5, "edge"),
                  _t([[3, 3, 3]], None, "edge"), _t([[]], None, "edge"), _t([[-1, -5, -3]], -3, "edge")],
    },
    {
        "title": "Транспонирование матрицы", "topic": "Списки", "difficulty": 2, "function_name": "transpose",
        "description": "Напишите функцию transpose(m) для прямоугольной матрицы (списка строк одинаковой длины): "
                       "верните новую матрицу, где строки стали столбцами. Для пустой матрицы — [].",
        "starter": ("m", "Транспонированная матрица.", "[[1, 2, 3], [4, 5, 6]]"),
        "tests": [_t([[[1, 2, 3], [4, 5, 6]]], [[1, 4], [2, 5], [3, 6]]), _t([[[1, 2], [3, 4]]], [[1, 3], [2, 4]]),
                  _t([[]], [], "edge"), _t([[[7]]], [[7]], "edge"), _t([[[1, 2, 3]]], [[1], [2], [3]], "edge")],
    },
    {
        "title": "Два числа с суммой", "topic": "Словари", "difficulty": 2, "function_name": "two_sum",
        "description": "Напишите функцию two_sum(nums, target), которая возвращает индексы [i, j] (i < j) двух чисел, "
                       "дающих в сумме target. Если пар несколько — та, у которой j наименьший. Если пары нет — []. "
                       "Постарайтесь обойтись одним проходом со словарём.",
        "starter": ("nums, target", "Индексы двух чисел с суммой target.", "[2, 7, 11, 15], 9"),
        "tests": [_t([[2, 7, 11, 15], 9], [0, 1]), _t([[3, 2, 4], 6], [1, 2]), _t([[1, 5, 3, 3], 6], [0, 1]),
                  _t([[3, 3], 6], [0, 1], "edge"), _t([[1, 2], 7], [], "edge"), _t([[], 0], [], "edge")],
    },
    {
        "title": "Анаграммы", "topic": "Строки", "difficulty": 2, "function_name": "is_anagram",
        "description": "Напишите функцию is_anagram(a, b): True, если строки состоят из одних и тех же букв "
                       "в одинаковом количестве. Регистр и пробелы не учитываются.",
        "starter": ("a, b", "Являются ли строки анаграммами.", "'листок', 'столик'"),
        "tests": [_t(["листок", "столик"], True), _t(["Listen", "Silent"], True), _t(["кот", "ток"], True),
                  _t(["abc", "abd"], False), _t(["aab", "abb"], False, "edge"), _t(["", ""], True, "edge"),
                  _t(["Dormitory", "dirty room"], True, "edge")],
    },
    {
        "title": "Сжатие строки", "topic": "Строки", "difficulty": 2, "function_name": "compress",
        "description": "Напишите функцию compress(s), которая заменяет серии одинаковых символов на символ и длину серии: "
                       "«aaabcc» → «a3bc2». Серия длины 1 записывается одним символом.",
        "starter": ("s", "Сжать серии одинаковых символов.", "'aaabcc'"),
        "tests": [_t(["aaabcc"], "a3bc2"), _t(["abc"], "abc"), _t(["zzzzzzzzzzzz"], "z12"),
                  _t([""], "", "edge"), _t(["a"], "a", "edge"), _t(["aabaa"], "a2ba2", "edge")],
    },
    {
        "title": "Группировка по первой букве", "topic": "Словари", "difficulty": 2, "function_name": "group_by_first",
        "description": "Напишите функцию group_by_first(words), возвращающую словарь {первая буква в нижнем регистре: "
                       "список слов в исходном порядке}. Пустые строки пропускаются.",
        "starter": ("words", "Сгруппировать слова по первой букве.", "['кот', 'Кит', 'мир']"),
        "tests": [_t([["кот", "Кит", "мир"]], {"к": ["кот", "Кит"], "м": ["мир"]}),
                  _t([["apple", "avocado", "banana"]], {"a": ["apple", "avocado"], "b": ["banana"]}),
                  _t([[]], {}, "edge"), _t([["", "x"]], {"x": ["x"]}, "edge")],
    },
    {
        "title": "Сложение счётчиков", "topic": "Словари", "difficulty": 2, "function_name": "merge_counts",
        "description": "Напишите функцию merge_counts(a, b) для двух словарей {ключ: число}: верните новый словарь, "
                       "где значения общих ключей сложены. Исходные словари не изменяйте.",
        "starter": ("a, b", "Объединить словари, складывая значения.", "{'x': 1}, {'x': 2, 'y': 3}"),
        "tests": [_t([{"x": 1}, {"x": 2, "y": 3}], {"x": 3, "y": 3}), _t([{"a": 5}, {"b": 1}], {"a": 5, "b": 1}),
                  _t([{}, {}], {}, "edge"), _t([{"a": 2}, {}], {"a": 2}, "edge"), _t([{"a": -1}, {"a": 1}], {"a": 0}, "edge")],
    },
    {
        "title": "Простые числа до n", "topic": "Алгоритмы", "difficulty": 2, "function_name": "primes_up_to",
        "description": "Напишите функцию primes_up_to(n), возвращающую список всех простых чисел от 2 до n включительно. "
                       "Для n < 2 — пустой список. Подсказка: решето Эратосфена.",
        "starter": ("n", "Список простых чисел ≤ n.", "20"),
        "tests": [_t([20], [2, 3, 5, 7, 11, 13, 17, 19]), _t([10], [2, 3, 5, 7]), _t([2], [2], "edge"),
                  _t([1], [], "edge"), _t([0], [], "edge"), _t([30], [2, 3, 5, 7, 11, 13, 17, 19, 23, 29], "edge")],
    },
    {
        "title": "Римские цифры", "topic": "Строки", "difficulty": 2, "function_name": "to_roman",
        "description": "Напишите функцию to_roman(n) для 1 ≤ n ≤ 3999, возвращающую запись числа римскими цифрами: "
                       "4 → «IV», 9 → «IX», 1994 → «MCMXCIV».",
        "starter": ("n", "Число римскими цифрами.", "1994"),
        "tests": [_t([3], "III"), _t([58], "LVIII"), _t([1994], "MCMXCIV"),
                  _t([4], "IV", "edge"), _t([9], "IX", "edge"), _t([3999], "MMMCMXCIX", "edge"), _t([1], "I", "edge")],
    },
    {
        "title": "Сбалансированные скобки", "topic": "Стек", "difficulty": 2, "function_name": "is_balanced",
        "description": "Напишите функцию is_balanced(s): True, если скобки (), [] и {} в строке расставлены правильно — "
                       "каждая закрыта скобкой того же вида и в правильном порядке. Остальные символы игнорируются.",
        "starter": ("s", "Правильно ли расставлены скобки.", "'(a[b]{c})'"),
        "tests": [_t(["(a[b]{c})"], True), _t(["([)]"], False), _t(["{[()()]}"], True), _t(["(()"], False),
                  _t([""], True, "edge"), _t([")("], False, "edge"), _t(["]"], False, "edge")],
    },
    # ---------- 3. Продвинутый ----------
    {
        "title": "Числа Фибоначчи", "topic": "Рекурсия и ДП", "difficulty": 3, "function_name": "fib",
        "description": "Напишите функцию fib(n), возвращающую n-е число Фибоначчи (fib(0) = 0, fib(1) = 1). "
                       "Решение должно быстро работать для n до 90: наивная рекурсия не подойдёт.",
        "starter": ("n", "n-е число Фибоначчи.", "10"),
        "tests": [_t([10], 55), _t([2], 1), _t([20], 6765),
                  _t([0], 0, "edge"), _t([1], 1, "edge"), _t([70], 190392490709135, "edge")],
    },
    {
        "title": "Выпрямление списка", "topic": "Рекурсия и ДП", "difficulty": 3, "function_name": "flatten",
        "description": "Напишите функцию flatten(nested), которая превращает список с вложенными списками любой глубины "
                       "в плоский список, сохраняя порядок элементов.",
        "starter": ("nested", "Плоский список из вложенного.", "[1, [2, [3, 4]], 5]"),
        "tests": [_t([[1, [2, [3, 4]], 5]], [1, 2, 3, 4, 5]), _t([[[1, 2], [3]]], [1, 2, 3]),
                  _t([[]], [], "edge"), _t([[[[[]]]]], [], "edge"), _t([[[[["x"]]], "y"]], ["x", "y"], "edge")],
    },
    {
        "title": "Слияние отсортированных списков", "topic": "Алгоритмы", "difficulty": 3, "function_name": "merge_sorted",
        "description": "Напишите функцию merge_sorted(a, b) для двух отсортированных по возрастанию списков: верните "
                       "один отсортированный список за O(len(a) + len(b)). sorted() и sort() не используйте.",
        "starter": ("a, b", "Слить два отсортированных списка.", "[1, 4, 7], [2, 3, 8]"),
        "tests": [_t([[1, 4, 7], [2, 3, 8]], [1, 2, 3, 4, 7, 8]), _t([[1, 2], [3, 4]], [1, 2, 3, 4]),
                  _t([[], [1, 2]], [1, 2], "edge"), _t([[], []], [], "edge"), _t([[1, 1, 2], [1, 3]], [1, 1, 1, 2, 3], "edge")],
    },
    {
        "title": "Объединение интервалов", "topic": "Алгоритмы", "difficulty": 3, "function_name": "merge_intervals",
        "description": "Напишите функцию merge_intervals(intervals) для списка отрезков [начало, конец]: объедините "
                       "пересекающиеся и касающиеся отрезки и верните их списком, отсортированным по началу.",
        "starter": ("intervals", "Объединить пересекающиеся отрезки.", "[[1, 3], [2, 6], [8, 10]]"),
        "tests": [_t([[[1, 3], [2, 6], [8, 10]]], [[1, 6], [8, 10]]), _t([[[5, 7], [1, 2]]], [[1, 2], [5, 7]]),
                  _t([[[1, 4], [4, 5]]], [[1, 5]], "edge"), _t([[]], [], "edge"), _t([[[1, 10], [2, 3], [4, 5]]], [[1, 10]], "edge")],
    },
    {
        "title": "Самая длинная подстрока без повторов", "topic": "Алгоритмы", "difficulty": 3, "function_name": "longest_unique",
        "description": "Напишите функцию longest_unique(s), возвращающую длину самой длинной подстроки без повторяющихся "
                       "символов. Подсказка: метод «скользящего окна» за O(n).",
        "starter": ("s", "Длина самой длинной подстроки без повторов.", "'abcabcbb'"),
        "tests": [_t(["abcabcbb"], 3), _t(["bbbbb"], 1), _t(["pwwkew"], 3),
                  _t([""], 0, "edge"), _t(["abba"], 2, "edge"), _t(["абвгд"], 5, "edge")],
    },
]


def as_row(t: dict) -> dict:
    params, doc, example = t["starter"]
    return {
        "title": t["title"], "topic": t["topic"], "description": t["description"], "function_name": t["function_name"],
        "starter_code": _starter(t["function_name"], params, doc, example),
        "tests_json": json.dumps(t["tests"], ensure_ascii=False), "difficulty": t["difficulty"],
    }


BANK_VERSION = 1


def install(db) -> int:
    """Add the bank once per BANK_VERSION; a teacher's later edits and deletions are never undone."""
    done = db.scalar("SELECT value FROM app_meta WHERE key = 'bank_version'")
    if done is not None and int(done) >= BANK_VERSION:
        return 0
    existing = {r["title"] for r in db.all("SELECT title FROM tasks")}
    added = 0
    for t in BANK:
        if t["title"] in existing:
            continue
        db.run("INSERT INTO tasks(title, topic, description, function_name, starter_code, tests_json, difficulty) "
               "VALUES (:title, :topic, :description, :function_name, :starter_code, :tests_json, :difficulty)", as_row(t))
        added += 1
    for title, level in DEMO_DIFFICULTY.items():
        db.run("UPDATE tasks SET difficulty = :d WHERE title = :t", {"d": level, "t": title})
    db.run("DELETE FROM app_meta WHERE key = 'bank_version'")
    db.run("INSERT INTO app_meta(key, value) VALUES ('bank_version', :v)", {"v": str(BANK_VERSION)})
    return added

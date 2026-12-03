"""Every task in the bank is checked against a reference solution, so no expected value is wrong.

The solutions live only here, not in the app."""
import copy
import json

import pytest

from app.bank import BANK, LEVELS

REFERENCE = {
    "max3": "def max3(a, b, c):\n    m = a\n    if b > m: m = b\n    if c > m: m = c\n    return m\n",
    "is_leap": "def is_leap(y):\n    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)\n",
    "fizzbuzz": ("def fizzbuzz(n):\n    out = []\n    for i in range(1, n + 1):\n"
                 "        out.append('FizzBuzz' if i % 15 == 0 else 'Fizz' if i % 3 == 0 else 'Buzz' if i % 5 == 0 else str(i))\n"
                 "    return out\n"),
    "digit_sum": "def digit_sum(n):\n    return sum(int(d) for d in str(abs(n)))\n",
    "factorial": "def factorial(n):\n    r = 1\n    for i in range(2, n + 1): r *= i\n    return r\n",
    "count_vowels": "def count_vowels(s):\n    return sum(1 for ch in s.lower() if ch in 'аеёиоуыэюяaeiou')\n",
    "reverse_words": "def reverse_words(s):\n    return ' '.join(reversed(s.split()))\n",
    "average": "def average(nums):\n    return round(sum(nums) / len(nums), 2) if nums else None\n",
    "unique": "def unique(items):\n    seen, out = set(), []\n    for x in items:\n        if x not in seen: seen.add(x); out.append(x)\n    return out\n",
    "second_max": "def second_max(nums):\n    u = sorted(set(nums))\n    return u[-2] if len(u) >= 2 else None\n",
    "transpose": "def transpose(m):\n    return [list(r) for r in zip(*m)]\n",
    "two_sum": ("def two_sum(nums, target):\n    seen = {}\n    for j, x in enumerate(nums):\n"
                "        if target - x in seen: return [seen[target - x], j]\n        seen.setdefault(x, j)\n    return []\n"),
    "is_anagram": "def is_anagram(a, b):\n    f = lambda s: sorted(s.lower().replace(' ', ''))\n    return f(a) == f(b)\n",
    "compress": ("def compress(s):\n    out, i = [], 0\n    while i < len(s):\n        j = i\n"
                 "        while j < len(s) and s[j] == s[i]: j += 1\n        out.append(s[i] + (str(j - i) if j - i > 1 else ''))\n"
                 "        i = j\n    return ''.join(out)\n"),
    "group_by_first": ("def group_by_first(words):\n    d = {}\n    for w in words:\n"
                       "        if w: d.setdefault(w[0].lower(), []).append(w)\n    return d\n"),
    "merge_counts": "def merge_counts(a, b):\n    r = dict(a)\n    for k, v in b.items(): r[k] = r.get(k, 0) + v\n    return r\n",
    "primes_up_to": "def primes_up_to(n):\n    return [p for p in range(2, n + 1) if all(p % d for d in range(2, int(p ** 0.5) + 1))]\n",
    "to_roman": ("def to_roman(n):\n    vals = [(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),(40,'XL'),"
                 "(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]\n    out = ''\n    for v, s in vals:\n"
                 "        while n >= v: out += s; n -= v\n    return out\n"),
    "is_balanced": ("def is_balanced(s):\n    pairs, st = {')': '(', ']': '[', '}': '{'}, []\n    for ch in s:\n"
                    "        if ch in '([{': st.append(ch)\n        elif ch in pairs:\n"
                    "            if not st or st.pop() != pairs[ch]: return False\n    return not st\n"),
    "fib": "def fib(n):\n    a, b = 0, 1\n    for _ in range(n): a, b = b, a + b\n    return a\n",
    "flatten": ("def flatten(x):\n    out = []\n    for v in x:\n"
                "        out.extend(flatten(v) if isinstance(v, list) else [v])\n    return out\n"),
    "merge_sorted": ("def merge_sorted(a, b):\n    i = j = 0; out = []\n    while i < len(a) and j < len(b):\n"
                     "        if a[i] <= b[j]: out.append(a[i]); i += 1\n        else: out.append(b[j]); j += 1\n"
                     "    return out + a[i:] + b[j:]\n"),
    "merge_intervals": ("def merge_intervals(iv):\n    out = []\n    for s, e in sorted(iv):\n"
                        "        if out and s <= out[-1][1]: out[-1][1] = max(out[-1][1], e)\n        else: out.append([s, e])\n"
                        "    return out\n"),
    "longest_unique": ("def longest_unique(s):\n    last, start, best = {}, 0, 0\n    for i, ch in enumerate(s):\n"
                       "        if last.get(ch, -1) >= start: start = last[ch] + 1\n        last[ch] = i\n"
                       "        best = max(best, i - start + 1)\n    return best\n"),
}


def test_bank_shape():
    names = [t["function_name"] for t in BANK]
    assert len(names) == len(set(names)) and len({t["title"] for t in BANK}) == len(BANK)
    assert {t["difficulty"] for t in BANK} == set(LEVELS)
    for t in BANK:
        assert any(x["kind"] == "edge" for x in t["tests"]), t["title"]
        json.dumps(t["tests"])  # tests must survive the JSON round trip unchanged
        assert json.loads(json.dumps(t["tests"])) == t["tests"], t["title"]


@pytest.mark.parametrize("task", BANK, ids=[t["function_name"] for t in BANK])
def test_reference_passes_every_test(task):
    ns: dict = {}
    exec(REFERENCE[task["function_name"]], ns)
    fn = ns[task["function_name"]]
    for t in task["tests"]:
        assert fn(*copy.deepcopy(t["args"])) == t["expected"], (task["title"], t["args"])


def test_bank_installed_with_difficulty(client):
    tasks = client.get("/api/tasks").json()
    titles = {t["title"]: t for t in tasks}
    assert all(t["title"] in titles for t in BANK)
    assert titles["Бинарный поиск"]["difficulty"] == 3 and titles["FizzBuzz"]["difficulty"] == 1
    # starter code calls the right function
    assert all(f"def {t['function_name']}(" in titles[t["title"]]["starter_code"] for t in BANK)

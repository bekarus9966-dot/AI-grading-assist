"""Parsing and validation of uploaded .csv / .xlsx gradebooks.

Two layouts are accepted:
* long  — one row per (student, assessment, score);
* wide  — one row per student, one numeric column per assessment.
"""
from __future__ import annotations

import csv
import io
import re

STUDENT_RX = re.compile(r"(студент|student|фио|name|имя|id_student|учащ|обучающ)", re.I)
ASSESS_RX = re.compile(r"(работ|задан|assessment|task|тест|lab|id_assessment|контрол)", re.I)
SCORE_RX = re.compile(r"(балл|оценк|score|grade|result|mark)", re.I)
MAX_ROWS = 200_000


class UploadError(ValueError):
    pass


def read_table(content: bytes, filename: str) -> list[list[str]]:
    name = filename.lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise UploadError(f"Не удалось открыть XLSX: {exc}") from exc
        ws = wb.worksheets[0]
        rows = [["" if v is None else str(v).strip() for v in row] for row in ws.iter_rows(values_only=True)]
    elif name.endswith(".csv"):
        text = None
        for enc in ("utf-8-sig", "cp1251"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise UploadError("Не удалось определить кодировку CSV (ожидается UTF-8 или Windows-1251)")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    else:
        raise UploadError("Поддерживаются только файлы .csv и .xlsx")
    rows = [r for r in rows if any(c for c in r)]
    if len(rows) < 2:
        raise UploadError("Файл пуст или содержит только заголовок")
    if len(rows) > MAX_ROWS:
        raise UploadError(f"Слишком много строк ({len(rows)}), максимум {MAX_ROWS}")
    width = max(len(r) for r in rows)
    return [r + [""] * (width - len(r)) for r in rows]


def to_num(v: str):
    try:
        return float(str(v).replace(",", ".").replace("%", "").strip())
    except ValueError:
        return None


def detect(rows: list[list[str]]) -> dict:
    header, body = rows[0], rows[1:]
    n = len(header)
    numeric_share = []
    for j in range(n):
        vals = [r[j] for r in body if r[j] != ""]
        numeric_share.append(sum(1 for v in vals if to_num(v) is not None) / len(vals) if vals else 0)

    def find(rx, exclude=()):
        for j, h in enumerate(header):
            if j not in exclude and rx.search(h):
                return j
        return None

    student = find(STUDENT_RX)
    if student is None:
        student = next((j for j in range(n) if numeric_share[j] < 0.5), 0)
    assess = find(ASSESS_RX, exclude=(student,))
    score = find(SCORE_RX, exclude=(student,) if assess is None else (student, assess))
    if assess is not None and score is not None and numeric_share[score] >= 0.6:
        return {"format": "long", "student_col": header[student], "assessment_col": header[assess],
                "score_col": header[score], "score_cols": []}
    score_cols = [header[j] for j in range(n) if j != student and numeric_share[j] >= 0.6 and header[j]]
    return {"format": "wide", "student_col": header[student], "assessment_col": None, "score_col": None,
            "score_cols": score_cols}


def build_records(rows: list[list[str]], mapping: dict) -> tuple[list[dict], list[str], list[str]]:
    header, body = rows[0], rows[1:]
    errors, warnings = [], []
    idx = {h: j for j, h in enumerate(header)}

    def col(name):
        if name not in idx:
            errors.append(f"Колонка «{name}» не найдена в файле")
            return None
        return idx[name]

    s_j = col(mapping.get("student_col"))
    raw = []  # (student, assessment, order, value)
    if mapping.get("format") == "long":
        a_j, v_j = col(mapping.get("assessment_col")), col(mapping.get("score_col"))
        if errors:
            return [], errors, warnings
        order: dict[str, int] = {}
        for i, r in enumerate(body, start=2):
            if not r[s_j] or not r[a_j]:
                continue
            v = to_num(r[v_j])
            if v is None:
                if r[v_j]:
                    warnings.append(f"Строка {i}: «{r[v_j]}» не число — пропущено")
                continue
            order.setdefault(r[a_j], len(order))
            raw.append((r[s_j], r[a_j], order[r[a_j]], v))
    else:
        cols = mapping.get("score_cols") or []
        if not cols:
            errors.append("Не выбрано ни одной колонки с баллами")
        js = [col(c) for c in cols]
        if errors:
            return [], errors, warnings
        for i, r in enumerate(body, start=2):
            if not r[s_j]:
                continue
            for k, (c, j) in enumerate(zip(cols, js)):
                v = to_num(r[j])
                if v is None:
                    if r[j]:
                        warnings.append(f"Строка {i}, «{c}»: «{r[j]}» не число — пропущено")
                    continue
                raw.append((r[s_j], c, k, v))

    if not raw:
        errors.append("Не найдено ни одного числового балла")
        return [], errors, warnings
    top = max(v for *_, v in raw)
    scale = mapping.get("scale_max") or (5 if top <= 5 else 10 if top <= 10 else 100)
    if scale != 100:
        warnings.append(f"Баллы приведены к шкале 0–100 из шкалы 0–{scale:g}")
    out_of_range = sum(1 for *_, v in raw if v < 0 or v > scale)
    if out_of_range:
        warnings.append(f"{out_of_range} значений вне диапазона 0–{scale:g} — обрезаны")
    records = [{
        "student_key": s, "student_name": s, "assessment_key": a, "assessment_name": a,
        "assessment_order": float(o), "score": round(max(0.0, min(100.0, v / scale * 100)), 2),
    } for s, a, o, v in raw]
    if len(warnings) > 30:
        warnings = warnings[:30] + [f"… и ещё {len(warnings) - 30} предупреждений"]
    return records, errors, warnings


def preview(content: bytes, filename: str) -> dict:
    rows = read_table(content, filename)
    mapping = detect(rows)
    records, errors, warnings = build_records(rows, mapping)
    return {
        "filename": filename, "columns": rows[0], "rows": rows[1:21], "total_rows": len(rows) - 1,
        "mapping": mapping, "errors": errors, "warnings": warnings,
        "stats": {"records": len(records), "students": len({r["student_key"] for r in records}),
                  "assessments": len({r["assessment_key"] for r in records})},
    }

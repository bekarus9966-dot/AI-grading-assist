"""OULAD adapter.

Reads the real Open University Learning Analytics Dataset from ``backend/data/oulad`` when
studentInfo.csv, assessments.csv and studentAssessment.csv are present (vle.csv/studentVle.csv
optional). Otherwise a deterministic demo slice with the identical schema is generated, so the
rest of the platform never needs to know which one is in use.
"""
from __future__ import annotations

import csv
import os
import random
import sys
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(os.environ.get("OULAD_DIR", Path(__file__).resolve().parent.parent / "data" / "oulad"))
REQUIRED = ("studentInfo.csv", "assessments.csv", "studentAssessment.csv")
FINAL_RESULTS = ["Distinction", "Pass", "Fail", "Withdrawn"]


def _read(name: str, cols: tuple[str, ...] | None = None) -> list[dict]:
    """Read a CSV; with cols keep only those columns (interned) — the real tables are ~200k rows."""
    with open(DATA_DIR / name, newline="", encoding="utf-8-sig") as f:
        if cols is None:
            return list(csv.DictReader(f))
        return [{c: sys.intern(r[c]) for c in cols} for r in csv.DictReader(f)]


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _vle_clicks() -> dict[tuple, int]:
    """Aggregate studentVle.csv (≈10M rows) to clicks per (module, presentation, student); cached on disk."""
    cache = DATA_DIR / "_vle_clicks_cache.csv"
    src = DATA_DIR / "studentVle.csv"
    if not src.exists() and not cache.exists():
        return {}
    # The 450 MB source is not deployed: the committed cache is used on its own.
    if src.exists() and (not cache.exists() or cache.stat().st_mtime < src.stat().st_mtime):
        agg: dict[tuple, int] = {}
        with open(src, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                key = (r["code_module"], r["code_presentation"], r["id_student"])
                agg[key] = agg.get(key, 0) + int(float(r["sum_click"] or 0))
        with open(cache, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["code_module", "code_presentation", "id_student", "clicks"])
            for (m, p, s), c in agg.items():
                w.writerow([m, p, s, c])
    with open(cache, newline="", encoding="utf-8") as f:
        return {(r["code_module"], r["code_presentation"], r["id_student"]): int(r["clicks"]) for r in csv.DictReader(f)}


def _demo() -> dict:
    rng = random.Random(2013)
    student_info, assessments, student_assessment, clicks = [], [], [], {}
    aid = 1750
    for module, pres, n_students in [("AAA", "2013J", 70), ("AAA", "2014J", 65), ("BBB", "2013J", 90), ("CCC", "2014B", 80)]:
        mod_assess = []
        for k in range(5):
            aid += 1
            mod_assess.append({"code_module": module, "code_presentation": pres, "id_assessment": str(aid),
                               "assessment_type": "TMA" if k % 2 == 0 else "CMA", "date": str(19 + k * 35), "weight": "10"})
        aid += 1
        mod_assess.append({"code_module": module, "code_presentation": pres, "id_assessment": str(aid),
                           "assessment_type": "Exam", "date": "", "weight": "100"})
        assessments += mod_assess
        hardness = {"AAA": 0, "BBB": -6, "CCC": -12}[module]
        for i in range(n_students):
            sid = str(100000 + rng.randint(0, 899999))
            ability = rng.gauss(66 + hardness, 16)
            drift = rng.gauss(0, 4)
            engagement = max(0.05, rng.gauss(1.0, 0.45))
            withdrawn_at = rng.randint(1, 4) if rng.random() < 0.12 else None
            scores = []
            for k, a in enumerate(mod_assess):
                if withdrawn_at is not None and k >= withdrawn_at:
                    break
                if rng.random() < 0.06 * (2 - engagement):
                    continue
                s = max(0, min(100, round(ability + drift * k + 8 * (engagement - 1) + rng.gauss(0, 9))))
                scores.append(s)
                student_assessment.append({"id_assessment": a["id_assessment"], "id_student": sid,
                                           "date_submitted": a["date"] or "240", "is_banked": "0", "score": str(s)})
            avg = sum(scores) / len(scores) if scores else 0
            if withdrawn_at is not None:
                result = "Withdrawn"
            elif avg >= 75:
                result = "Distinction"
            elif avg >= 40:
                result = "Pass"
            else:
                result = "Fail"
            student_info.append({"code_module": module, "code_presentation": pres, "id_student": sid,
                                 "gender": rng.choice("MF"), "region": rng.choice(["Scotland", "London Region", "Wales", "North Region"]),
                                 "highest_education": rng.choice(["A Level or Equivalent", "HE Qualification", "Lower Than A Level"]),
                                 "age_band": rng.choice(["0-35", "35-55"]), "num_of_prev_attempts": str(rng.choice([0, 0, 0, 1])),
                                 "final_result": result})
            clicks[(module, pres, sid)] = int(max(20, rng.gauss(1400, 500) * engagement))
    return {"studentInfo": student_info, "assessments": assessments, "studentAssessment": student_assessment, "clicks": clicks}


@lru_cache(maxsize=1)
def load() -> dict:
    if all((DATA_DIR / f).exists() for f in REQUIRED):
        data = {"studentInfo": _read("studentInfo.csv", ("code_module", "code_presentation", "id_student", "final_result")),
                "assessments": _read("assessments.csv"),
                "studentAssessment": _read("studentAssessment.csv", ("id_assessment", "id_student", "score")),
                "clicks": _vle_clicks()}
        data["mode"] = "real"
    else:
        data = _demo()
        data["mode"] = "demo"
    data["vle_available"] = bool(data["clicks"])
    return data


def meta() -> dict:
    d = load()
    modules = sorted({r["code_module"] for r in d["studentInfo"]})
    presentations = sorted({r["code_presentation"] for r in d["studentInfo"]})
    pairs = sorted({(r["code_module"], r["code_presentation"]) for r in d["studentInfo"]})
    return {
        "mode": d["mode"], "data_dir": str(DATA_DIR), "required_files": list(REQUIRED),
        "vle_available": d["vle_available"], "modules": modules, "presentations": presentations,
        "module_presentations": [{"code_module": m, "code_presentation": p} for m, p in pairs],
        "final_results": FINAL_RESULTS,
        "counts": {"students": len(d["studentInfo"]), "assessments": len(d["assessments"]),
                   "student_assessments": len(d["studentAssessment"])},
    }


def records(code_module: str | None = None, code_presentation: str | None = None,
            final_result: list[str] | None = None, assessment_types: list[str] | None = None) -> tuple[list[dict], dict]:
    """Return (ScoreRecords, student_meta) for the filtered slice."""
    d = load()
    students = {}
    for r in d["studentInfo"]:
        if code_module and r["code_module"] != code_module:
            continue
        if code_presentation and r["code_presentation"] != code_presentation:
            continue
        if final_result and r["final_result"] not in final_result:
            continue
        key = (r["code_module"], r["code_presentation"], r["id_student"])
        students[key] = r

    assess = {}
    for a in d["assessments"]:
        if code_module and a["code_module"] != code_module:
            continue
        if code_presentation and a["code_presentation"] != code_presentation:
            continue
        if assessment_types and a["assessment_type"] not in assessment_types:
            continue
        assess[a["id_assessment"]] = a

    multi = not (code_module and code_presentation)
    out = []
    for sa in d["studentAssessment"]:
        a = assess.get(sa["id_assessment"])
        if a is None:
            continue
        key = (a["code_module"], a["code_presentation"], sa["id_student"])
        if key not in students:
            continue
        score = _num(sa["score"])
        if score is None:
            continue
        prefix = f"{a['code_module']}-{a['code_presentation']} " if multi else ""
        out.append({
            "student_key": "/".join(key) if multi else sa["id_student"],
            "student_name": f"{prefix}ID {sa['id_student']}",
            "assessment_key": sa["id_assessment"],
            "assessment_name": f"{prefix}{a['assessment_type']} {sa['id_assessment']}",
            "assessment_order": _num(a["date"], 999.0),
            "score": score,
        })

    student_meta = {}
    for key, r in students.items():
        sk = "/".join(key) if multi else key[2]
        student_meta[sk] = {"final_result": r["final_result"], "clicks": d["clicks"].get(key),
                            "code_module": key[0], "code_presentation": key[1]}
    return out, student_meta

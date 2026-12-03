"""Source-agnostic analytics over ScoreRecord dicts.

ScoreRecord = {student_key, student_name, assessment_key, assessment_name, assessment_order, score(0..100)}
"""
from __future__ import annotations

import statistics as st
from collections import defaultdict

MAX_STUDENTS_RETURNED = 300


def level_of(score: float, th: dict) -> str:
    if score >= th["high"]:
        return "high"
    if score >= th["pass"]:
        return "medium"
    return "low"


def slope(ys: list[float]) -> float:
    n = len(ys)
    if n < 2:
        return 0.0
    mx, my = (n - 1) / 2, sum(ys) / n
    den = sum((i - mx) ** 2 for i in range(n))
    return sum((i - mx) * (y - my) for i, y in enumerate(ys)) / den


def pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    try:
        return round(st.correlation(xs, ys), 3)
    except st.StatisticsError:
        return None


def compute(records: list[dict], thresholds: dict | None = None, student_meta: dict | None = None,
            error_tags: list[dict] | None = None) -> dict:
    th = {"pass": 40.0, "high": 70.0, **(thresholds or {})}
    student_meta = student_meta or {}
    if not records:
        return {"empty": True, "thresholds": th}

    by_student: dict[str, list[dict]] = defaultdict(list)
    by_assess: dict[str, list[float]] = defaultdict(list)
    assess_info: dict[str, dict] = {}
    for r in records:
        by_student[r["student_key"]].append(r)
        by_assess[r["assessment_key"]].append(r["score"])
        assess_info.setdefault(r["assessment_key"], {"name": r["assessment_name"], "order": r["assessment_order"]})

    ordered_assess = sorted(assess_info, key=lambda k: (assess_info[k]["order"], assess_info[k]["name"]))

    students = []
    for key, rs in by_student.items():
        rs.sort(key=lambda r: (r["assessment_order"], r["assessment_name"]))
        ys = [r["score"] for r in rs]
        mean = sum(ys) / len(ys)
        tr = slope(ys)
        students.append({
            "key": key, "name": rs[0]["student_name"], "mean": round(mean, 1), "count": len(ys),
            "level": level_of(mean, th), "trend": round(tr, 2), "first": ys[0], "last": ys[-1],
            "delta": round(ys[-1] - ys[0], 1), "min": min(ys),
            "scores": {r["assessment_key"]: round(r["score"], 1) for r in rs},
            "meta": student_meta.get(key, {}),
        })
    students.sort(key=lambda s: -s["mean"])

    means = [s["mean"] for s in students]
    all_scores = [r["score"] for r in records]
    levels = {lv: sum(1 for s in students if s["level"] == lv) for lv in ("high", "medium", "low")}

    assessments = []
    for k in ordered_assess:
        vals = by_assess[k]
        assessments.append({
            "key": k, "name": assess_info[k]["name"], "order": assess_info[k]["order"], "count": len(vals),
            "mean": round(sum(vals) / len(vals), 1), "median": round(st.median(vals), 1),
            "pass_rate": round(100 * sum(1 for v in vals if v >= th["pass"]) / len(vals), 1),
            "levels": {lv: sum(1 for v in vals if level_of(v, th) == lv) for lv in ("high", "medium", "low")},
        })

    histogram = [{"bin": f"{b}–{b + 10 if b < 90 else 100}", "from": b, "count": 0} for b in range(0, 100, 10)]
    for v in all_scores:
        histogram[min(9, int(v // 10))]["count"] += 1

    # Risk: low mean, a falling trend, or a weak latest result.
    at_risk = []
    for s in students:
        reasons = []
        if s["level"] == "low":
            reasons.append(f"средний балл {s['mean']} ниже порога {th['pass']:g}")
        if s["count"] >= 2 and s["trend"] <= -5:
            reasons.append(f"падающая динамика ({s['trend']:+.1f} балла за работу)")
        if s["last"] < th["pass"] <= s["mean"]:
            reasons.append(f"последняя работа {s['last']:g} ниже порога")
        fr = s["meta"].get("final_result")
        if fr in ("Fail", "Withdrawn") and not reasons:
            reasons.append(f"итог курса OULAD: {fr}")
        if reasons:
            at_risk.append({"key": s["key"], "name": s["name"], "mean": s["mean"], "trend": s["trend"], "reasons": reasons})
    at_risk.sort(key=lambda r: (r["mean"], r["trend"]))

    segments = None
    if any(s["meta"].get("final_result") for s in students):
        groups: dict[str, list[dict]] = defaultdict(list)
        for s in students:
            groups[s["meta"].get("final_result", "—")].append(s)
        segments = [{
            "final_result": fr, "students": len(g), "mean": round(st.fmean(x["mean"] for x in g), 1),
            "clicks": round(st.fmean(x["meta"]["clicks"] for x in g if x["meta"].get("clicks") is not None), 0)
            if any(x["meta"].get("clicks") is not None for x in g) else None,
        } for fr, g in sorted(groups.items(), key=lambda kv: -st.fmean(x["mean"] for x in kv[1]))]
    with_clicks = [s for s in students if s["meta"].get("clicks") is not None]
    clicks_corr = pearson([s["meta"]["clicks"] for s in with_clicks], [s["mean"] for s in with_clicks])

    total_students = len(students)
    truncated = total_students > MAX_STUDENTS_RETURNED
    if truncated:  # keep a representative spread across the distribution plus every at-risk student
        step = total_students / MAX_STUDENTS_RETURNED
        keep = {students[int(i * step)]["key"] for i in range(MAX_STUDENTS_RETURNED)}
        keep |= {r["key"] for r in at_risk[:100]}
        students_out = [s for s in students if s["key"] in keep]
    else:
        students_out = students

    return {
        "empty": False,
        "thresholds": th,
        "summary": {
            "students": total_students, "assessments": len(assessments), "records": len(records),
            "mean": round(st.fmean(all_scores), 1), "median": round(st.median(all_scores), 1),
            "std": round(st.pstdev(all_scores), 1),
            "student_mean": round(st.fmean(means), 1),
            "pass_rate": round(100 * sum(1 for m in means if m >= th["pass"]) / total_students, 1),
            "improving": sum(1 for s in students if s["count"] >= 2 and s["trend"] >= 2),
            "declining": sum(1 for s in students if s["count"] >= 2 and s["trend"] <= -2),
        },
        "levels": levels,
        "assessments": assessments,
        "histogram": histogram,
        "students": students_out,
        "students_truncated": truncated,
        "at_risk": at_risk[:50],
        "at_risk_total": len(at_risk),
        "segments": segments,
        "clicks_correlation": clicks_corr,
        "error_tags": error_tags,
    }

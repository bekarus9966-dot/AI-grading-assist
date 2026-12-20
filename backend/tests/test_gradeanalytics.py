"""AI-GradeAnalytics: the six acceptance tests of the test protocol (docs/AI-GradeAnalytics.md).

T1 loading data · T2 invalid score · T3 empty vs zero · T4 match with a manual calculation · T5 filters ·
T6 grounding of the AI recommendation.
"""
from pathlib import Path

import pytest

from app import gradeadvice, gradeanalytics as ga, llm

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "gradeanalytics_sample.csv"
HEAD = "Студент;Работа;Критерий;Балл;Макс\n"


def _csv(text: str) -> dict:
    return {"file": ("t.csv", ("\ufeff" + text).encode("utf-8"), "text/csv")}


def _upload(client, text: str, name: str = "тест") -> int:
    r = client.post("/api/grade-analytics/commit", files=_csv(text), data={"name": name})
    assert r.status_code == 200, r.text
    return r.json()["dataset_id"]


# Hand-checked data: 2 works × 3 criteria (max 10 / 5 / 5 = 20 points).
MANUAL = HEAD + "".join(
    f"{s};{w};{c};{v};{m}\n"
    for s, w, vals in [
        ("Анна", "Р1", (8, 4, 3)), ("Анна", "Р2", (9, 5, 4)),      # 15/20 = 75 → 18/20 = 90
        ("Борис", "Р1", (5, 2, 2)), ("Борис", "Р2", (3, 1, 2)),    # 9/20 = 45 → 6/20 = 30
        ("Вера", "Р1", (6, 3, 3)), ("Вера", "Р2", (7, 2, 3)),      # 12/20 = 60 → 12/20 = 60
    ]
    for c, m, v in zip(("Корректность", "Граничные случаи", "Стиль"), (10, 5, 5), vals)
)


def test_t1_loading_csv_and_requirements(client):
    content = SAMPLE.read_bytes()
    pv = client.post("/api/grade-analytics/preview", files={"file": ("sample.csv", content, "text/csv")}).json()
    assert pv["error_count"] == 0
    assert pv["stats"] == {"records": 216, "empty": 5, "zero": pv["stats"]["zero"], "students": 18, "works": 3,
                           "criteria": 4}
    assert all(r["ok"] for r in pv["requirements"])  # ≥ 15 students, ≥ 3 works, ≥ 3 common criteria

    ds = client.post("/api/grade-analytics/sample").json()["dataset_id"]
    a = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": ds}).json()
    assert len(a["students"]) == 18 and [w["counted"] for w in a["works"]] == [18, 18, 17]
    assert any(d["id"] == ds and d["students"] == 18 for d in client.get("/api/grade-analytics/datasets").json())

    wide = "Студент;Р1 | Корректность | 10;Р1 | Стиль | 5\nАнна;7;4\n"  # the other layout
    p = ga.parse(ga.read_rows(("\ufeff" + wide).encode(), "w.csv"))
    assert p["layout"] == "wide" and [r["score"] for r in p["records"]] == [7, 4]


def test_t2_invalid_score_is_rejected(client):
    bad = HEAD + "Анна;Р1;Корректность;abc;10\nАнна;Р1;Стиль;-1;5\nАнна;Р1;Тесты;12;10\nАнна;Р2;Стиль;4;5\n"
    pv = client.post("/api/grade-analytics/preview", files=_csv(bad)).json()
    assert pv["error_count"] == 3 and pv["stats"]["records"] == 1
    assert "не число" in pv["errors"][0] and "вне диапазона 0–5" in pv["errors"][1] and "вне диапазона 0–10" in pv["errors"][2]
    before = len(client.get("/api/grade-analytics/datasets").json())
    r = client.post("/api/grade-analytics/commit", files=_csv(bad), data={"name": "плохой"})
    assert r.status_code == 400 and "Исправьте 3" in r.json()["detail"]
    assert len(client.get("/api/grade-analytics/datasets").json()) == before  # nothing stored


def test_t3_empty_differs_from_zero(client):
    text = HEAD + (
        "Пустой;Р1;Корректность;8;10\nПустой;Р1;Стиль;;5\n"       # empty: 8/10 = 80, one criterion counted
        "Ноль;Р1;Корректность;8;10\nНоль;Р1;Стиль;0;5\n"          # zero: 8/15 = 53.3, both counted
        "Не сдал;Р1;Корректность;;10\nНе сдал;Р1;Стиль;—;5\n"     # no result at all
    )
    a = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": _upload(client, text)}).json()
    res = {s["name"]: s["results"]["Р1"] for s in a["students"]}
    assert res["Пустой"]["pct"] == 80.0 and res["Пустой"]["counted"] == 1 and res["Пустой"]["empty"] == ["Стиль"]
    assert res["Ноль"]["pct"] == 53.3 and res["Ноль"]["counted"] == 2 and res["Ноль"]["empty"] == []
    assert res["Не сдал"]["pct"] is None and res["Не сдал"]["level"] is None
    w = a["works"][0]
    assert (w["students"], w["counted"], w["empty"], w["partial"]) == (3, 2, 1, 1)
    assert w["mean"] == round((80 + 53.3) / 2, 1)  # the student without a result is not a zero in the mean


def test_t4_matches_manual_calculation(client):
    a = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": _upload(client, MANUAL)}).json()
    s = {x["name"]: x for x in a["students"]}
    assert [s[n]["results"]["Р1"]["pct"] for n in ("Анна", "Борис", "Вера")] == [75.0, 45.0, 60.0]
    assert [s[n]["results"]["Р2"]["pct"] for n in ("Анна", "Борис", "Вера")] == [90.0, 30.0, 60.0]
    assert s["Анна"]["results"]["Р1"]["obtained"] == 15 and s["Анна"]["results"]["Р1"]["max"] == 20
    assert [s[n]["delta"] for n in ("Анна", "Борис", "Вера")] == [15.0, -15.0, 0.0]  # percentage points
    r1, r2 = a["works"]
    assert r1["mean"] == 60.0 and r2["mean"] == 60.0                      # (75+45+60)/3, (90+30+60)/3
    assert r1["pass_rate"] == 66.7 and r2["pass_rate"] == 66.7            # 2 of 3 at ≥ 50
    assert r1["levels"] == {"high": 1, "medium": 1, "low": 1}            # 75 high, 60 medium, 45 low
    assert r2["levels"] == {"high": 1, "medium": 1, "low": 1}
    # criteria change of the group: «Корректность» (8+5+6)/30 = 63.3 → (9+3+7)/30 = 63.3
    crit = {c["criterion"]: c for c in a["group_change"]["criteria"]}
    assert crit["Корректность"]["first"] == round((80 + 50 + 60) / 3, 1) and crit["Корректность"]["delta"] == 0.0
    assert crit["Граничные случаи"]["first"] == 60.0 and crit["Граничные случаи"]["last"] == round((100 + 20 + 40) / 3, 1)
    # rules: Борис — «Граничные случаи» 40% → 20% (R1) and −15 п.п. (R2); Анна and Вера need no support
    borys = next(x for x in a["support"] if x["name"] == "Борис")
    assert {h["rule"] for h in borys["rules"]} == {"R1", "R2"} and len(a["support"]) == 1


def test_t5_filters_by_work_and_student(client):
    ds = _upload(client, MANUAL)
    full = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": ds}).json()
    one_work = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": ds, "works": ["Р2"]}).json()
    assert [w["key"] for w in one_work["works"]] == ["Р2"] and one_work["group_change"] is None
    assert all(list(s["results"]) == ["Р2"] for s in one_work["students"])
    assert len(one_work["all_works"]) == 2  # the filter still lists every work to choose from
    assert one_work["requirements"] == full["requirements"]  # checked on the whole data set

    one_student = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": ds,
                                                             "students": ["Вера"]}).json()
    assert [s["name"] for s in one_student["students"]] == ["Вера"] and list(one_student["raw"]) == ["Вера"]
    assert one_student["works"] == full["works"]   # group statistics stay over the whole group
    assert one_student["support"] == []            # Вера needs no support
    assert one_student["raw"]["Вера"]["Р2"]["Граничные случаи"] == {"score": 2, "max": 5}  # raw score of a criterion


@pytest.fixture
def advice_data(client):
    ds = _upload(client, MANUAL)
    a = client.post("/api/grade-analytics", json={"source": "upload", "dataset_id": ds}).json()
    tasks = [{"id": 101, "title": "Сумма чётных", "topic": "Циклы", "difficulty": 1},
             {"id": 102, "title": "Палиндром", "topic": "Строки", "difficulty": 2}]
    return ds, a, tasks


def test_t6_ai_recommendation_is_grounded(client, monkeypatch, advice_data):
    _, a, tasks = advice_data
    borys = next(s for s in a["students"] if s["name"] == "Борис")
    vera = next(s for s in a["students"] if s["name"] == "Вера")

    # Rules only: indicator = the weakest criterion of the last work, its value taken from the data.
    rules = gradeadvice.generate(a, [borys], tasks, prefer_llm=False)["recommendations"][0]
    assert rules["indicator"]["criterion"] == "Граничные случаи" and rules["indicator"]["value_pct"] == 20.0
    assert rules["next_task"]["task_id"] == 101 and rules["check"]["target_pct"] == 50
    assert gradeadvice.validate(rules, a, borys, gradeadvice.candidates(tasks, "low")) == []

    def fake(system, user, schema, effort="low"):
        assert "Борис" in user and "Граничные случаи" in user  # the model sees the real facts
        return {"recommendations": [
            {"student_key": "Борис", "indicator": {"criterion": "Граничные случаи", "work_key": "Р2", "value_pct": 20,
                                                    "text": "Граничные случаи — 20%"},
             "next_task": {"task_id": 101, "why": "базовые циклы"},
             "check": {"criterion": "Граничные случаи", "target_pct": 60, "text": "не ниже 60%"},
             "advice": "Разобрать пустой список."},
            {"student_key": "Вера", "indicator": {"criterion": "Стиль", "work_key": "Р2", "value_pct": 35,  # invented
                                                   "text": "Стиль — 35%"},
             "next_task": {"task_id": 999, "why": "нет такого"},
             "check": {"criterion": "Стиль", "target_pct": 70, "text": "70%"}, "advice": "…"},
        ]}, "fake-model"

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "complete_json", fake)
    out = gradeadvice.generate(a, [borys, vera], tasks)["recommendations"]
    assert out[0]["mode"] == "llm" and out[0]["grounded"] and out[0]["next_task"]["title"] == "Сумма чётных"
    assert out[1]["mode"] == "rules" and "ai_rejected" in out[1]
    assert any("не совпадает с данными" in p for p in out[1]["ai_rejected"])
    assert any("#999" in p for p in out[1]["ai_rejected"])
    # replaced by the rule-based one: Вера's real weakest criterion in Р2 is «Граничные случаи» 2/5 = 40%
    assert out[1]["indicator"]["criterion"] == "Граничные случаи" and out[1]["indicator"]["value_pct"] == 40.0


def test_recommendations_endpoint_picks_two_support_students(client):
    ds = client.post("/api/grade-analytics/sample").json()["dataset_id"]
    out = client.post("/api/grade-analytics/recommendations", json={"source": "upload", "dataset_id": ds}).json()
    assert out["mode"] == "rules" and len(out["recommendations"]) == 2
    assert [r["name"] for r in out["recommendations"]] == ["Рахимов Арман", "Ермекова Әсем"]
    assert all(r["indicator"] and r["next_task"] and r["check"] for r in out["recommendations"])

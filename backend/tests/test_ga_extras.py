"""AI-GradeAnalytics extras: trend forecast, goals from recommendations with automatic checking, support alerts on
the attention page, the student's skill profile and the Excel report."""
from io import BytesIO

from openpyxl import load_workbook

from app import gradeanalytics as ga

TH = {**ga.DEFAULT_THRESHOLDS}
TASK = {
    "title": "Цели: сумма", "topic": "Циклы", "description": "Верните сумму списка.", "function_name": "total",
    "starter_code": "def total(xs):\n    pass\n",
    "tests": [{"args": [[1, 2]], "expected": 3, "kind": "basic"}, {"args": [[]], "expected": 0, "kind": "edge"}],
}
GOOD = "def total(xs):\n    return sum(xs)\n"
BAD = "def total(xs):\n    return 0\n"


def _tests(passed: bool):
    return [{**t, "actual": t["expected"] if passed else None, "passed": passed, "error": None} for t in TASK["tests"]]


def _submit(client, task_id, sid, passed):
    r = client.post("/api/submissions", json={"task_id": task_id, "student_id": sid, "code": GOOD if passed else BAD,
                                              "test_results": _tests(passed), "use_llm": False})
    assert r.status_code == 200, r.text
    return r.json()["submission_id"]


def test_forecast_is_a_linear_trend():
    f = ga.forecast([40, 50, 60], 4, TH)
    assert f["value"] == 70 and f["slope"] == 10 and f["points"] == 3 and f["level"] == "medium" and not f["risk"]
    one = ga.forecast([None, 30], 3, TH)  # a single result: the forecast is that result
    assert one["value"] == 30 and one["slope"] is None and one["risk"]
    assert ga.forecast([90, 100], 5, TH)["value"] == 100  # clamped to 0–100
    assert ga.forecast([None, None], 3, TH) is None
    # Through the API: Борис 45 → 30 continues to 15 at work 3, below the pass threshold.
    head = "Студент;Работа;Критерий;Балл;Макс\n"
    rows = head + "Борис;Р1;К;9;20\nБорис;Р2;К;6;20\nАнна;Р1;К;15;20\nАнна;Р2;К;18;20\n"
    p = ga.parse(ga.read_rows(rows.encode(), "f.csv"))
    a = ga.compute(p["records"])
    by = {s["name"]: s["forecast"] for s in a["students"]}
    assert by["Борис"]["value"] == 15 and by["Борис"]["risk"] and by["Анна"]["value"] == 100
    assert a["forecast"]["horizon"] == 3 and [x["name"] for x in a["forecast"]["risk"]] == ["Борис"]
    assert ga.compute(p["records"], horizon=4)["forecast"]["horizon"] == 4


def test_goal_is_checked_after_the_next_review(client, as_student):
    task = client.post("/api/tasks", json={**TASK, "published": True}).json()
    sid = client.post("/api/students", json={"name": "Цель Тестова", "group_name": "ЦТ-1"}).json()["id"]
    goal = client.post("/api/grade-analytics/goals", json={
        "source": "platform", "student_key": str(sid), "student_name": "Цель Тестова", "task_id": task["id"],
        "criterion": "Корректность", "baseline_pct": 30, "target_pct": 60, "note": "Отработать корректность"}).json()
    assert goal["status"] == "open" and goal["student_id"] == sid and goal["auto"]
    again = client.post("/api/grade-analytics/goals", json={
        "source": "platform", "student_key": str(sid), "student_name": "Цель Тестова", "task_id": task["id"],
        "criterion": "Корректность", "target_pct": 60})
    assert again.status_code == 409  # the same open assignment twice

    _submit(client, task["id"], sid, passed=False)
    g = client.get("/api/grade-analytics/goals?source=platform").json()
    g = next(x for x in g if x["id"] == goal["id"])
    assert g["status"] == "missed" and g["result_pct"] < 60

    sub = _submit(client, task["id"], sid, passed=True)  # a missed goal is checked again on the next attempt
    g = next(x for x in client.get("/api/grade-analytics/goals").json() if x["id"] == goal["id"])
    assert g["status"] == "met" and g["result_pct"] >= 60 and g["submission_id"] == sub

    att = client.get("/api/attention").json()
    assert any(i["kind"] == "goal" and i["goal_id"] == goal["id"] and i["status"] == "met" for i in att["items"])

    as_student(sid)
    skills = client.get("/api/progress").json()["skills"]
    assert [x["id"] for x in skills["goals"]] == [goal["id"]] and skills["goals"][0]["status"] == "met"
    assert [c["name"] for c in skills["criteria"]][:2] == ["Корректность", "Граничные случаи"]
    assert len(skills["works"]) == 1 and skills["forecast"]["points"] == 1


def test_goal_for_an_uploaded_student_links_by_name_or_is_closed_by_hand(client):
    task = client.post("/api/tasks", json={**TASK, "title": "Цели: файл", "published": True}).json()
    sid = client.post("/api/students", json={"name": "Файлова  Дана", "group_name": "ЦТ-2"}).json()["id"]
    base = {"source": "upload", "dataset_id": 999, "task_id": task["id"], "criterion": "Граничные случаи",
            "target_pct": 60}
    linked = client.post("/api/grade-analytics/goals", json={**base, "student_key": "x1", "student_name": "файлова дана"}).json()
    assert linked["student_id"] == sid  # case and spaces ignored
    loose = client.post("/api/grade-analytics/goals", json={**base, "student_key": "x2", "student_name": "Нет Такого"}).json()
    assert loose["student_id"] is None and not loose["auto"]
    closed = client.patch(f"/api/grade-analytics/goals/{loose['id']}", json={"result_pct": 72}).json()
    assert closed["status"] == "met" and closed["result_pct"] == 72
    assert client.patch("/api/grade-analytics/goals/999999", json={"result_pct": 1}).status_code == 404
    assert client.delete(f"/api/grade-analytics/goals/{loose['id']}").json()["ok"]


def test_support_rule_reaches_the_attention_page(client):
    sid = client.post("/api/students", json={"name": "Сигнал Тестов", "group_name": "СТ-1"}).json()["id"]
    for title in ("Сигнал 1", "Сигнал 2"):
        task = client.post("/api/tasks", json={**TASK, "title": title, "published": True}).json()
        _submit(client, task["id"], sid, passed=False)  # correctness below the threshold twice in a row → R1
    att = client.get("/api/attention?group=СТ-1").json()
    item = next(i for i in att["items"] if i["kind"] == "support" and i["student"]["id"] == sid)
    assert any(r["rule"] == "R1" and "Корректность" in r["text"] for r in item["rules"])
    assert item["forecast"]["points"] == 2 and att["thresholds"]["pass"] == 50


def test_excel_report(client):
    ds = client.post("/api/grade-analytics/sample").json()["dataset_id"]
    r = client.post("/api/grade-analytics/export", json={"source": "upload", "dataset_id": ds, "horizon": 4})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["Сводка", "Обучающиеся", "Баллы по критериям", "Поддержка", "Цели"]
    ws = wb["Обучающиеся"]
    assert ws.max_row == 19 and ws.cell(row=1, column=6).value == "Прогноз (работа № 4)"
    assert wb["Баллы по критериям"].max_row == 217  # 216 scores + header, empty ones kept as «пусто»
    assert len(wb["Сводка"]._charts) == 2

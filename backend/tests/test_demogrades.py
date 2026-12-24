import json

from conftest import passing_tests

from app.db import session

URL = "/api/grades/demo"


def cells(client, sid, group):
    rows = client.get("/api/gradebook", params={"group": group}).json()["rows"]
    return next(r for r in rows if r["student"]["id"] == sid)["cells"]


def add(client, name, group):
    return client.post("/api/students", json={"name": name, "group_name": group}).json()["id"]


def test_fill_keeps_real_grades_and_clear_removes_only_demo(client):
    a, b = add(client, "Демо А", "ГР-D"), add(client, "Демо Б", "ГР-D")
    tasks = list(cells(client, a, "ГР-D"))
    client.put("/api/grades", json={"student_id": a, "task_id": int(tasks[0]), "score": 33, "comment": "устно"})
    # A plain grade from the first version is replaced by an attempt.
    with session() as db:
        db.run("INSERT INTO grades(student_id, task_id, score, comment, teacher) VALUES (:s, :t, 77, 'Демо-данные', 'demo')",
               {"s": a, "t": int(tasks[1])})
    info = {s["id"]: s for s in client.get(URL, params={"group": "ГР-D"}).json()}
    assert info[a]["empty"] == len(tasks) - 1 and info[a]["demo"] == 1

    assert client.post(URL, json={"student_ids": [a]}).json()["filled"] == len(tasks) - 1
    got = cells(client, a, "ГР-D")
    assert got[tasks[0]]["final"] == 33 and got[tasks[0]]["attempts"] == 0
    assert all(0 <= c["final"] <= 100 for c in got.values())
    assert got[tasks[1]]["attempts"] >= 1 and got[tasks[1]]["override"] is None
    assert all(c["final"] is None for c in cells(client, b, "ГР-D").values())  # not picked
    info = {s["id"]: s for s in client.get(URL, params={"group": "ГР-D"}).json()}
    assert info[a]["empty"] == 0 and info[a]["demo"] == len(tasks) - 1 and info[b]["empty"] == len(tasks)
    assert client.post(URL, json={"student_ids": [a]}).json()["filled"] == 0

    assert client.delete(URL, params={"group": "ГР-D"}).json()["removed"] == len(tasks) - 1
    left = {t: c["final"] for t, c in cells(client, a, "ГР-D").items() if c["final"] is not None}
    assert left == {tasks[0]: 33}
    with session() as db:
        assert db.scalar("SELECT COUNT(*) FROM reviews WHERE mode = 'demo'") == 0
        assert db.scalar("SELECT COUNT(*) FROM hints WHERE mode = 'demo'") == 0


def test_attempts_are_consistent_and_feed_every_page(client):
    ids = [add(client, f"Демо {i}", "ГР-F") for i in range(8)]
    client.post(URL, json={"student_ids": ids})
    with session() as db:
        rows = db.all("SELECT s.id, s.student_id, s.created_at, s.tests_passed, s.tests_total, s.test_results_json, r.correctness, r.mode "
                      "FROM submissions s JOIN reviews r ON r.submission_id = s.id WHERE s.code_hash LIKE 'demo:%' ORDER BY s.id")
    for r in rows:
        tests = json.loads(r["test_results_json"])
        assert r["mode"] == "demo" and len(tests) == r["tests_total"] and sum(t["passed"] for t in tests) == r["tests_passed"]
        assert abs(r["correctness"] - 100 * r["tests_passed"] / r["tests_total"]) < 0.1
    for sid in ids:  # ids follow the dates within a student's history
        dates = [str(r["created_at"]) for r in rows if r["student_id"] == sid]
        assert dates and max(dates) == dates[-1]

    a = client.post("/api/grade-analytics", json={"source": "platform", "group": "ГР-F"}).json()
    assert len(a["students"]) == 8 and 1 <= len(a["support"]) <= 5
    p = client.post("/api/analytics", json={"source": "platform", "platform": {"group_name": "ГР-F"}, "use_llm": False})
    assert p.status_code == 200 and p.json()["at_risk_total"] >= 1
    kinds = client.get("/api/attention", params={"group": "ГР-F"}).json()["counts"]
    assert kinds.get("low") and kinds.get("support")
    assert client.get("/api/analytics/tasks", params={"group": "ГР-F"}).status_code == 200
    prog = client.get("/api/progress", params={"student_id": ids[5]}).json()
    assert prog["timeline"] and prog["errors"]
    client.delete(URL)


def test_real_submission_takes_over_and_students_have_no_access(client, as_student):
    sid = add(client, "Демо В", "ГР-E")
    task = next(t for t in client.get("/api/tasks").json() if t["function_name"] == "sum_even")
    limited = client.post("/api/tasks", json={**{k: task[k] for k in ("topic", "description", "function_name", "starter_code", "tests")},
                                              "title": "С лимитом", "max_attempts": 1, "group_name": "ГР-E"}).json()
    client.post(URL, json={"student_ids": [sid]})
    assert cells(client, sid, "ГР-E")[str(limited["id"])]["attempts"] == 1
    as_student(sid)
    assert client.get(URL).status_code == 403
    assert client.post(URL, json={"student_ids": [sid]}).status_code == 403
    assert client.delete(URL).status_code == 403
    r = client.post("/api/submissions", json={"task_id": limited["id"], "code": "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)\n",
                                              "test_results": passing_tests(task), "use_llm": False})
    assert r.status_code == 200  # the demo attempt does not use up the limit
    from app.auth import current_user
    from app.main import app
    app.dependency_overrides.pop(current_user, None)
    cell = cells(client, sid, "ГР-E")[str(limited["id"])]
    assert cell["submission_id"] == r.json()["submission_id"]
    client.delete(URL)
    assert cells(client, sid, "ГР-E")[str(limited["id"])]["final"] == cell["final"]

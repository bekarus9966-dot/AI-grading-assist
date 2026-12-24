from conftest import passing_tests

URL = "/api/grades/demo"


def cells(client, sid, group):
    rows = client.get("/api/gradebook", params={"group": group}).json()["rows"]
    return next(r for r in rows if r["student"]["id"] == sid)["cells"]


def test_fill_keeps_existing_grades_and_clear_removes_only_demo(client):
    a = client.post("/api/students", json={"name": "Демо А", "group_name": "ГР-D"}).json()["id"]
    b = client.post("/api/students", json={"name": "Демо Б", "group_name": "ГР-D"}).json()["id"]
    tasks = list(cells(client, a, "ГР-D"))
    client.put("/api/grades", json={"student_id": a, "task_id": int(tasks[0]), "score": 33, "comment": "устно"})

    assert client.post(URL, json={"student_ids": [a]}).json()["filled"] == len(tasks) - 1
    got = cells(client, a, "ГР-D")
    assert got[tasks[0]]["final"] == 33
    assert all(0 <= c["final"] <= 100 for c in got.values())
    assert got[tasks[1]]["comment"] == "Демо-данные"
    assert all(c["final"] is None for c in cells(client, b, "ГР-D").values())  # not picked
    info = {s["id"]: s for s in client.get(URL, params={"group": "ГР-D"}).json()}
    assert info[a]["empty"] == 0 and info[a]["demo"] == len(tasks) - 1 and info[b]["empty"] == len(tasks)
    assert client.post(URL, json={"student_ids": [a]}).json()["filled"] == 0

    # Edited by hand: a real grade from now on.
    client.put("/api/grades", json={"student_id": a, "task_id": int(tasks[1]), "score": 71})
    assert client.delete(URL, params={"group": "ГР-D"}).json()["removed"] == len(tasks) - 2
    left = {t: c["final"] for t, c in cells(client, a, "ГР-D").items() if c["final"] is not None}
    assert left == {tasks[0]: 33, tasks[1]: 71}


def test_submission_replaces_demo_grade_and_students_have_no_access(client, as_student):
    sid = client.post("/api/students", json={"name": "Демо В", "group_name": "ГР-E"}).json()["id"]
    client.post(URL, json={"student_ids": [sid]})
    task = next(t for t in client.get("/api/tasks").json() if t["function_name"] == "sum_even")
    as_student(sid)
    assert client.get(URL).status_code == 403
    assert client.post(URL, json={"student_ids": [sid]}).status_code == 403
    assert client.delete(URL).status_code == 403
    r = client.post("/api/submissions", json={"task_id": task["id"], "code": "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)\n",
                                              "test_results": passing_tests(task), "use_llm": False})
    assert r.status_code == 200
    from app.auth import current_user
    from app.main import app
    app.dependency_overrides.pop(current_user, None)
    cell = cells(client, sid, "ГР-E")[str(task["id"])]
    assert cell["override"] is None and cell["final"] == cell["auto"]
    client.delete(URL)

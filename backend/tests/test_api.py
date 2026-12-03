from conftest import passing_tests

GOOD_SUM_EVEN = '''def sum_even(nums):
    """Sum of even numbers."""
    return sum(n for n in nums if n % 2 == 0)
'''

NEW_TASK = {
    "title": "Максимум списка", "topic": "Списки", "description": "Верните максимум списка или None для пустого.",
    "function_name": "max_of", "starter_code": "def max_of(xs):\n    pass\n",
    "tests": [{"args": [[1, 5, 2]], "expected": 5, "kind": "basic"}, {"args": [[]], "expected": None, "kind": "edge"}],
}


def test_health_checks_database(client):
    r = client.get("/api/health").json()
    assert r["database"] == "sqlite" and r["database_ok"] is True and r["auth_enabled"] is False


def test_seed_and_teacher_endpoints(client):
    assert len(client.get("/api/tasks").json()) >= 4
    assert len(client.get("/api/students").json()) >= 10
    assert client.get("/api/groups").status_code == 200


def test_task_crud_and_validation(client):
    bad = client.post("/api/tasks", json={**NEW_TASK, "function_name": "1bad"})
    assert bad.status_code == 422
    t = client.post("/api/tasks", json={**NEW_TASK, "deadline": "2030-01-10T23:59:00+05:00", "max_attempts": 2}).json()
    assert t["deadline"] == "2030-01-10T18:59:00Z" and t["max_attempts"] == 2 and t["published"] == 1
    upd = client.put(f"/api/tasks/{t['id']}", json={**NEW_TASK, "title": "Максимум", "published": False}).json()
    assert upd["title"] == "Максимум" and upd["published"] == 0 and upd["deadline"] is None
    assert client.delete(f"/api/tasks/{t['id']}").json()["ok"]


def test_student_sees_only_published_tasks_of_own_group(client, as_student):
    sid = client.post("/api/students", json={"name": "Группа Тест", "group_name": "ГР-1"}).json()["id"]
    mine = client.post("/api/tasks", json={**NEW_TASK, "title": "Для ГР-1", "group_name": "ГР-1"}).json()
    other = client.post("/api/tasks", json={**NEW_TASK, "title": "Для ГР-2", "group_name": "ГР-2"}).json()
    hidden = client.post("/api/tasks", json={**NEW_TASK, "title": "Черновик", "published": False}).json()
    as_student(sid)
    ids = {t["id"] for t in client.get("/api/tasks").json()}
    assert mine["id"] in ids and other["id"] not in ids and hidden["id"] not in ids
    assert client.get("/api/students").status_code == 403  # teacher-only
    r = client.post("/api/submissions", json={"task_id": other["id"], "code": "x", "test_results": []})
    assert r.status_code == 404


def test_attempt_limit_and_student_cannot_submit_for_others(client, as_student):
    sid = client.post("/api/students", json={"name": "Лимит Тест", "group_name": "ГР-L"}).json()["id"]
    task = client.post("/api/tasks", json={**NEW_TASK, "max_attempts": 1}).json()
    as_student(sid)
    body = {"task_id": task["id"], "student_id": 1, "code": "def max_of(xs):\n    return max(xs) if xs else None\n",
            "test_results": passing_tests(task), "use_llm": False}
    first = client.post("/api/submissions", json=body)
    assert first.status_code == 200
    subs = client.get("/api/submissions").json()
    assert {s["student_id"] for s in subs} == {sid}  # submitted as themselves, sees only own
    assert client.post("/api/submissions", json=body).status_code == 409


def test_gradebook_override_hints_and_export(client, as_student):
    tasks = client.get("/api/tasks").json()
    task = next(t for t in tasks if t["function_name"] == "sum_even")
    sid = client.post("/api/students", json={"name": "Журнал Тест", "group_name": "ГР-J"}).json()["id"]
    as_student(sid)
    hint = client.post("/api/hints", json={"task_id": task["id"], "code": "def sum_even(nums):\n    pass\n", "test_results": []})
    assert hint.status_code == 200 and hint.json()["mode"] == "rules" and hint.json()["used"] == 1
    client.post("/api/submissions", json={"task_id": task["id"], "code": GOOD_SUM_EVEN,
                                          "test_results": passing_tests(task), "use_llm": False})
    from app.main import app
    from app.auth import current_user
    app.dependency_overrides.pop(current_user, None)  # back to teacher

    book = client.get("/api/gradebook", params={"group": "ГР-J"}).json()
    cell = book["rows"][0]["cells"][str(task["id"])]
    assert cell["hints"] == 1 and cell["penalty"] == 5 and cell["final"] == round(cell["auto"] - 5, 1)

    client.put("/api/grades", json={"student_id": sid, "task_id": task["id"], "score": 91, "comment": "Устно защитил"})
    cell = client.get("/api/gradebook", params={"group": "ГР-J"}).json()["rows"][0]["cells"][str(task["id"])]
    assert cell["final"] == 91 and cell["comment"] == "Устно защитил"
    client.put("/api/grades", json={"student_id": sid, "task_id": task["id"], "score": None})
    cell = client.get("/api/gradebook", params={"group": "ГР-J"}).json()["rows"][0]["cells"][str(task["id"])]
    assert cell["override"] is None

    xlsx = client.get("/api/gradebook/export", params={"format": "xlsx", "group": "ГР-J"})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    csv_ = client.get("/api/gradebook/export", params={"format": "csv"})
    assert "Студент;Группа" in csv_.content.decode("utf-8-sig")


def test_hint_limit(client, as_student):
    task = client.post("/api/tasks", json=NEW_TASK).json()
    sid = client.post("/api/students", json={"name": "Подсказки Тест", "group_name": "ГР-H"}).json()["id"]
    as_student(sid)
    for _ in range(3):
        assert client.post("/api/hints", json={"task_id": task["id"], "code": "", "test_results": []}).status_code == 200
    assert client.post("/api/hints", json={"task_id": task["id"], "code": "", "test_results": []}).status_code == 409
    assert len(client.get("/api/hints", params={"task_id": task["id"]}).json()["hints"]) == 3


def test_drafts_roundtrip(client, as_student):
    task = client.get("/api/tasks").json()[0]
    sid = client.post("/api/students", json={"name": "Черновик Тест", "group_name": "ГР-D"}).json()["id"]
    as_student(sid)
    assert client.get(f"/api/drafts/{task['id']}").json()["code"] is None
    client.put(f"/api/drafts/{task['id']}", json={"code": "print(1)"})
    client.put(f"/api/drafts/{task['id']}", json={"code": "print(2)"})
    assert client.get(f"/api/drafts/{task['id']}").json()["code"] == "print(2)"


def test_progress_for_student(client, as_student):
    sid = client.get("/api/students").json()[0]["id"]  # a seeded student with history
    as_student(sid)
    p = client.get("/api/progress").json()
    assert p["student"]["id"] == sid and p["summary"]["assigned"] >= 4
    assert p["timeline"] and p["recommendations"]


def test_similarity_flags_renamed_copy(client):
    task = client.post("/api/tasks", json=NEW_TASK).json()
    a = client.post("/api/students", json={"name": "Автор", "group_name": "ГР-S"}).json()["id"]
    b = client.post("/api/students", json={"name": "Копия", "group_name": "ГР-S"}).json()["id"]
    c = client.post("/api/students", json={"name": "Сам", "group_name": "ГР-S"}).json()["id"]
    original = ("def max_of(xs):\n    if not xs:\n        return None\n    best = xs[0]\n"
                "    for x in xs[1:]:\n        if x > best:\n            best = x\n    return best\n")
    renamed = original.replace("best", "m").replace("xs", "values").replace("x ", "v ").replace("x:", "v:")
    own = "def max_of(xs):\n    return max(xs) if xs else None\n"
    for sid, code in ((a, original), (b, renamed + "# мой код\n"), (c, own)):
        client.post("/api/submissions", json={"task_id": task["id"], "student_id": sid, "code": code,
                                              "test_results": passing_tests(task), "use_llm": False})
    r = client.get("/api/similarity", params={"task_id": task["id"], "group": "ГР-S"}).json()
    assert r["compared"] == 3
    names = [{p["a"]["student_name"], p["b"]["student_name"]} for p in r["pairs"]]
    assert {"Автор", "Копия"} in names and all("Сам" not in n for n in names)


def test_bulk_task_update_and_teacher_stats(client):
    a = client.post("/api/tasks", json={**NEW_TASK, "title": "Пакет A"}).json()
    b = client.post("/api/tasks", json={**NEW_TASK, "title": "Пакет B", "group_name": "ГР-9"}).json()
    r = client.patch("/api/tasks/bulk", json={"ids": [a["id"], b["id"]], "published": False, "difficulty": 3,
                                              "deadline": "2030-05-01T12:00:00+03:00", "group_name": None})
    assert r.status_code == 200 and r.json()["updated"] == 2
    tasks = {t["id"]: t for t in client.get("/api/tasks").json()}
    for tid in (a["id"], b["id"]):
        t = tasks[tid]
        assert t["published"] == 0 and t["difficulty"] == 3 and t["deadline"] == "2030-05-01T09:00:00Z" and t["group_name"] is None
        assert t["stats"] == {"attempts": 0, "students": 0, "mean": None}
    # untouched fields stay; nothing to change is an error
    client.patch("/api/tasks/bulk", json={"ids": [a["id"]], "published": True})
    assert {t["id"]: t for t in client.get("/api/tasks").json()}[a["id"]]["difficulty"] == 3
    assert client.patch("/api/tasks/bulk", json={"ids": [a["id"]]}).status_code == 400
    assert client.patch("/api/tasks/bulk", json={"ids": [a["id"]], "difficulty": None}).status_code == 400


def test_gradebook_lists_tasks_without_submissions_for_manual_grades(client):
    t = client.post("/api/tasks", json={**NEW_TASK, "title": "Без попыток"}).json()
    book = client.get("/api/gradebook").json()
    col = next(c for c in book["tasks"] if c["id"] == t["id"])
    assert col["activity"] == 0
    sid = book["rows"][0]["student"]["id"]
    client.put("/api/grades", json={"student_id": sid, "task_id": t["id"], "score": 80, "comment": "устно"})
    book = client.get("/api/gradebook").json()
    assert next(c for c in book["tasks"] if c["id"] == t["id"])["activity"] == 1
    assert book["rows"][0]["cells"][str(t["id"])]["final"] == 80
    csv_text = client.get(f"/api/gradebook/export?format=csv&tasks={t['id']}").content.decode("utf-8-sig")
    header = csv_text.splitlines()[0].split(";")
    assert header[:3] == ["Студент", "Группа", "Без попыток"] and header[3] == "Сдано"

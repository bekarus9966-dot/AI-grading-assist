"""Background AI review with cache and retry, line comments, rubrics, task JSON exchange, teacher overview,
task analytics, notifications."""
from datetime import datetime, timedelta, timezone

import pytest

from app import llm, main, notify, reviewer, rubric

TASK = {
    "title": "Сумма чётных", "topic": "Циклы", "description": "Верните сумму чётных чисел списка.",
    "function_name": "sum_even", "starter_code": "def sum_even(xs):\n    pass\n",
    "tests": [{"args": [[1, 2, 4]], "expected": 6, "kind": "basic"}, {"args": [[]], "expected": 0, "kind": "edge"}],
}
CODE = "def sum_even(xs):\n    return sum(x for x in xs if x % 2 == 0)\n"


def _tests(passed=True):
    return [{**t, "actual": t["expected"] if passed else None, "passed": passed, "error": None} for t in TASK["tests"]]


def _student(client, name="Фон Тест", group="ФТ-1"):
    return client.post("/api/students", json={"name": name, "group_name": group}).json()["id"]


@pytest.fixture
def fake_llm(monkeypatch):
    """LLM 'available'; llm_review returns a fixed result or raises, as the test sets."""
    calls = []
    behaviour = {"fail": False}

    def review(task, code, tests, stdout, stderr):
        calls.append(code)
        if behaviour["fail"]:
            raise RuntimeError("Все модели Gemini недоступны: APIError: 503 UNAVAILABLE overloaded")
        r = reviewer.heuristic_review(task, code, tests, stderr)
        return {**r, "mode": "llm", "model": "fake-model", "summary": "Хорошее решение."}

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(reviewer, "llm_review", review)
    return {"calls": calls, "behaviour": behaviour}


def _submit(client, task_id, sid, code=CODE, passed=True):
    return client.post("/api/submissions", json={"task_id": task_id, "student_id": sid, "code": code,
                                                 "test_results": _tests(passed), "use_llm": True}).json()


def test_review_finishes_in_background_and_reuses_cache(client, fake_llm):
    task = client.post("/api/tasks", json=TASK).json()
    sid = _student(client)
    first = _submit(client, task["id"], sid)
    assert first["review_state"] == "pending" and first["review"]["mode"] == "heuristic" and not first["cached"]
    done = client.get(f"/api/submissions/{first['submission_id']}/review").json()  # background ran after the response
    assert done["review_state"] == "done" and done["review"]["mode"] == "llm" and done["review"]["model"] == "fake-model"

    again = _submit(client, task["id"], sid, code=CODE + "\n\n")  # trailing blank lines: same code
    assert again["cached"] and again["review_state"] == "done" and again["review"]["mode"] == "llm"
    assert len(fake_llm["calls"]) == 1
    other = _submit(client, task["id"], sid, passed=False)  # different test outcome → a new review
    assert other["review_state"] == "pending" and len(fake_llm["calls"]) == 2


def test_failed_ai_review_is_friendly_for_students_and_can_be_retried(client, fake_llm, as_student):
    task = client.post("/api/tasks", json={**TASK, "title": "Повтор ревью"}).json()
    sid = _student(client, "Повтор Тест")
    fake_llm["behaviour"]["fail"] = True
    sub = _submit(client, task["id"], sid)["submission_id"]
    teacher_view = client.get(f"/api/submissions/{sub}/review").json()["review"]
    assert teacher_view["mode"] == "heuristic" and "503" in teacher_view["fallback_reason"]
    assert teacher_view["fallback_kind"] == "busy"
    attention = client.get("/api/attention").json()
    assert any(i["kind"] == "no_ai" and i["submission_id"] == sub for i in attention["items"])

    as_student(sid)
    student_view = client.get(f"/api/submissions/{sub}/review").json()["review"]
    assert "fallback_reason" not in student_view and student_view["fallback_kind"] == "busy"
    fake_llm["behaviour"]["fail"] = False
    assert client.post(f"/api/submissions/{sub}/retry-review").json()["review_state"] == "pending"
    assert client.get(f"/api/submissions/{sub}/review").json()["review"]["mode"] == "llm"
    assert client.post(f"/api/submissions/{sub}/retry-review").status_code == 409  # already reviewed by the AI
    used = client.get(f"/api/submissions?task_id={task['id']}").json()
    assert len(used) == 1  # the retry did not create another attempt


def test_endless_loop_scores_zero_correctness(client, fake_llm, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    task = client.post("/api/tasks", json={**TASK, "title": "Бесконечный цикл"}).json()
    sid = _student(client, "Цикл Тест")
    r = client.post("/api/submissions", json={
        "task_id": task["id"], "student_id": sid, "code": "def sum_even(xs):\n    while True:\n        pass\n",
        "stderr": "TimeoutError: превышено время выполнения (5 с)", "test_results": []}).json()
    assert (r["tests_passed"], r["tests_total"]) == (0, 2)
    assert r["review"]["correctness"] == 0 and r["review"]["edge_cases"] == 0
    assert [i["tag"] for i in r["review"]["issues"]].count("infinite_loop_risk") == 1


def test_endless_loop_overrides_ai_correctness(client, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: (
        {"correctness": 90, "edge_cases": 50, "quality": 50, "style": 50, "summary": "ok", "issues": []}, "fake"))
    task = client.post("/api/tasks", json={**TASK, "title": "Бесконечный цикл с ИИ"}).json()
    sid = _student(client, "Цикл ИИ")
    sub = client.post("/api/submissions", json={"task_id": task["id"], "student_id": sid, "code": "while True: pass",
                                                "stderr": "TimeoutError", "test_results": []}).json()["submission_id"]
    review = client.get(f"/api/submissions/{sub}/review").json()["review"]
    assert review["mode"] == "llm" and review["correctness"] == 0


def test_stale_pending_review_counts_as_done(client, fake_llm, monkeypatch):
    task = client.post("/api/tasks", json={**TASK, "title": "Зависшее ревью"}).json()
    sid = _student(client, "Зависший Тест")
    monkeypatch.setattr(main, "_finish_review", lambda *a: None)  # the background job never finishes
    sub = _submit(client, task["id"], sid)["submission_id"]
    assert client.get(f"/api/submissions/{sub}/review").json()["review_state"] == "pending"
    monkeypatch.setattr(main, "PENDING_TIMEOUT_S", -1)
    assert client.get(f"/api/submissions/{sub}/review").json()["review_state"] == "done"


def test_submission_detail_has_previous_attempt_for_diff(client):
    task = client.post("/api/tasks", json={**TASK, "title": "Дифф"}).json()
    sid = _student(client, "Дифф Тест")
    a = _submit(client, task["id"], sid, code="def sum_even(xs):\n    return 0\n", passed=False)["submission_id"]
    b = _submit(client, task["id"], sid)["submission_id"]
    d = client.get(f"/api/submissions/{b}").json()
    assert d["previous"]["id"] == a and "return 0" in d["previous"]["code"] and d["number"] == 2
    assert d["task"]["title"] == "Дифф" and d["student"]["id"] == sid and "code_hash" not in d["submission"]


def test_line_comments_and_questions_for_the_teacher(client, as_student):
    task = client.post("/api/tasks", json={**TASK, "title": "Комментарии"}).json()
    sid, other = _student(client, "Комм Тест"), _student(client, "Чужой Тест")
    sub = _submit(client, task["id"], sid)["submission_id"]
    c = client.post(f"/api/submissions/{sub}/comments", json={"line": 2, "text": "Хорошо, но назовите переменную понятнее"}).json()
    assert c["line"] == 2 and c["author_role"] == "teacher"
    assert client.post(f"/api/submissions/{sub}/comments", json={"line": 99, "text": "нет строки"}).status_code == 400

    as_student(other)
    assert client.get(f"/api/submissions/{sub}/comments").status_code == 404
    as_student(sid)
    client.post(f"/api/submissions/{sub}/comments", json={"line": 2, "text": "А как лучше назвать?"})
    assert [x["author_role"] for x in client.get(f"/api/submissions/{sub}/comments").json()] == ["teacher", "student"]
    assert client.get(f"/api/submissions?task_id={task['id']}").json()[0]["comments"] == 2
    assert client.delete(f"/api/comments/{c['id']}").status_code == 404  # a student cannot delete the teacher's comment

    from app.auth import current_user
    from app.main import app
    app.dependency_overrides.pop(current_user, None)  # back to the teacher
    q = [i for i in client.get("/api/attention").json()["items"] if i["kind"] == "question"]
    assert any(i["submission_id"] == sub and "назвать" in i["text"] for i in q)
    client.post(f"/api/submissions/{sub}/comments", json={"text": "Например, evens"})
    q = [i for i in client.get("/api/attention").json()["items"] if i["kind"] == "question"]
    assert not any(i["submission_id"] == sub for i in q)  # answered


def test_rubric_validation_and_weights():
    with pytest.raises(rubric.RubricError, match="100"):
        rubric.validate({"weights": {"correctness": 50, "edge_cases": 10, "quality": 10, "style": 10}})
    r = rubric.validate({"weights": {"correctness": 50, "edge_cases": 10, "quality": 10, "style": 10},
                         "criteria": [{"name": "Рекурсия", "description": "решить рекурсивно", "weight": 20}]})
    scores = {"correctness": 100, "edge_cases": 100, "quality": 100, "style": 100}
    assert rubric.final_score(scores, {"Рекурсия": 0}, r)[0] == 80.0
    heuristic, weights = rubric.final_score(scores, {}, r)  # criteria not judged → standard weights rescaled
    assert heuristic == 100.0 and "criterion:Рекурсия" not in weights and weights["correctness"] == 62.5
    assert rubric.stored(rubric.validate({})) == {}


def test_task_rubric_is_saved_and_applied(client):
    bad = client.post("/api/tasks", json={**TASK, "rubric": {"weights": {"correctness": 10}}})
    assert bad.status_code == 422 and "100" in bad.text
    custom = {"weights": {"correctness": 100, "edge_cases": 0, "quality": 0, "style": 0}, "criteria": []}
    t = client.post("/api/tasks", json={**TASK, "title": "Только тесты", "rubric": custom}).json()
    assert t["rubric"]["weights"]["correctness"] == 100
    sid = _student(client, "Рубрика Тест")
    r = client.post("/api/submissions", json={"task_id": t["id"], "student_id": sid, "use_llm": False,
                                              "code": "def sum_even(xs):\n  BadName = 1\n  return sum(x for x in xs if x % 2 == 0)\n",
                                              "test_results": _tests()}).json()["review"]
    assert r["score"] == 100.0 and r["style"] < 100 and r["weights"]["correctness"] == 100.0


def test_tasks_export_import_roundtrip(client):
    t = client.post("/api/tasks", json={**TASK, "title": "Экспорт", "deadline": "2030-01-01T00:00:00Z", "group_name": "ЭК-1"}).json()
    res = client.get(f"/api/tasks/export?ids={t['id']}")
    data = res.json()
    assert "attachment" in res.headers["content-disposition"] and data["format"] == "codeassess-tasks"
    assert data["tasks"][0]["title"] == "Экспорт" and "deadline" not in data["tasks"][0]
    again = client.post("/api/tasks/import", json=data).json()
    assert again["skipped"] == ["Экспорт"] and not again["created"]
    data["tasks"][0]["title"] = "Экспорт (курс 2)"
    data["tasks"].append({"title": "Битое", "topic": "x", "description": "коротко", "function_name": "1bad", "tests": []})
    out = client.post("/api/tasks/import", json=data).json()
    assert len(out["created"]) == 1 and len(out["errors"]) == 1
    new = next(x for x in client.get("/api/tasks").json() if x["id"] == out["created"][0]["id"])
    assert new["published"] == 0 and new["group_name"] is None
    assert client.post("/api/tasks/import", json={"format": "other", "tasks": [{}]}).status_code == 400


def test_task_analytics_and_overview(client):
    t = client.post("/api/tasks", json={**TASK, "title": "Аналитика", "group_name": "АН-1",
                                        "deadline": (datetime.now(timezone.utc) + timedelta(hours=10)).isoformat()}).json()
    ids = [_student(client, f"Аналит {i}", "АН-1") for i in range(4)]
    for sid in ids[:3]:
        _submit(client, t["id"], sid, passed=False)  # everyone fails both tests
    stats = client.get("/api/analytics/tasks?group=АН-1").json()
    row = next(x for x in stats["tasks"] if x["task"]["id"] == t["id"])
    assert row["assigned"] == 4 and row["submitted"] == 3 and row["pass_rate"] == 0
    assert row["estimated_difficulty"] == 3 and row["mismatch"]  # set as базовый, results say otherwise
    assert row["failing_tests"][0]["share"] == 100
    assert stats["heatmap"]["cells"]["АН-1"]["Циклы"]["n"] == 3

    items = client.get("/api/attention?group=АН-1").json()["items"]
    assert sum(1 for i in items if i["kind"] == "low") == 3
    soon = next(i for i in items if i["kind"] == "deadline" and i["task"]["id"] == t["id"])
    assert soon["count"] == 1 and soon["names"] == ["Аналит 3"]


def test_deadline_reminders_and_notify_setting(client, as_student, monkeypatch):
    t = client.post("/api/tasks", json={**TASK, "title": "Напоминание", "group_name": "НП-1",
                                        "deadline": (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()}).json()
    sid = _student(client, "Напомнить Тест", "НП-1")
    assert client.post("/api/cron/reminders").status_code == 403
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    off = client.post("/api/cron/reminders", headers={"X-Cron-Secret": "s3cret"}).json()
    assert off == {"sent": 0, "skipped": 0, "smtp": False}  # nothing marked as sent without SMTP

    sent = []
    monkeypatch.setattr(notify, "enabled", lambda: True)
    monkeypatch.setattr(notify, "send", lambda to, subject, body: sent.append((to, subject)) or True)
    from app.db import session
    with session() as db:
        db.run("UPDATE students SET email = 'np@uni.test' WHERE id = :id", {"id": sid})
        due = [d for d in notify.due_reminders(db) if d["task"]["id"] == t["id"]]
        assert [d["student_id"] for d in due] == [sid]
    r = client.post("/api/cron/reminders", headers={"X-Cron-Secret": "s3cret"}).json()
    assert r["sent"] >= 1 and ("np@uni.test", f"Срок сдачи «Напоминание» — через 5 ч.") in sent
    assert not any(s[0] == "np@uni.test" for s in sent[1:])
    client.post("/api/cron/reminders", headers={"X-Cron-Secret": "s3cret"})
    assert sum(1 for s in sent if s[0] == "np@uni.test") == 1  # once per student and task

    client.put("/api/grades", json={"student_id": sid, "task_id": t["id"], "score": 90, "comment": "Отлично"})
    assert sent[-1] == ("np@uni.test", "Оценка по «Напоминание»: 90")

    as_student(sid)
    assert client.get("/api/me").json()["notify"] is True
    assert client.put("/api/me/notify", json={"notify": False}).json()["notify"] is False
    with session() as db:
        assert notify.recipient(db, sid) is None

from conftest import passing_tests

from app.adaptive import assess


def _cell(final=None, attempts=0, submitted="2026-01-01T00:00:00Z"):
    return {"final": final, "attempts": attempts if final is None else max(attempts, 1), "max_attempts": None,
            "missing": False, "submitted_at": submitted if final is not None else None, "override": None}


def _task(i, d, topic="T"):
    return {"id": i, "title": f"t{i}", "topic": topic, "difficulty": d, "deadline": None}


def test_level_rises_with_good_results_and_recommends_next_level():
    items = [(_task(1, 1), _cell(90, submitted="2026-01-01")), (_task(2, 1), _cell(80, submitted="2026-01-02")),
             (_task(3, 1), _cell()), (_task(4, 2), _cell()), (_task(5, 3), _cell())]
    r = assess(items)
    assert r["level"] == 2 and r["label"] == "Средний"
    assert r["next"][0]["task_id"] == 4  # the level-2 task comes first


def test_strong_results_on_harder_tasks_count_for_lower_levels():
    items = [(_task(1, 1), _cell(65)), (_task(2, 2), _cell(94)), (_task(3, 2), _cell(95)), (_task(4, 3), _cell(87)),
             (_task(5, 3), _cell())]
    assert assess(items)["level"] == 3


def test_level_starts_at_basic_and_explains_what_is_missing():
    r = assess([(_task(1, 1), _cell(95)), (_task(2, 2), _cell())])
    assert r["level"] == 1 and "ещё 1" in r["to_next"]


def test_level_drops_after_three_weak_results():
    items = [(_task(1, 1), _cell(90, submitted="2026-01-01")), (_task(2, 1), _cell(90, submitted="2026-01-02")),
             (_task(3, 2), _cell(30, submitted="2026-01-03")), (_task(4, 2), _cell(40, submitted="2026-01-04")),
             (_task(5, 2), _cell(35, submitted="2026-01-05"))]
    r = assess(items)
    assert r["level"] == 1  # weak medium results pull the average below the bar
    assert any(x["reason"].startswith("Улучшите") for x in r["next"])  # weak tasks offered for a retry
    # Many strong basic tasks keep level 2 open, but three weak results in a row step back to consolidate.
    strong = [(_task(10 + i, 1), _cell(100, submitted=f"2026-01-0{i + 1}")) for i in range(6)]
    weak = [(_task(20 + i, 2), _cell(45, submitted=f"2026-02-0{i + 1}")) for i in range(3)]
    r = assess(strong + weak)
    assert r["lowered"] and r["level"] == 1 and "Последние 3" in r["reason"]


def test_student_task_list_marks_recommended(client, as_student):
    sid = client.post("/api/students", json={"name": "Адаптив Тест", "group_name": "ГР-A"}).json()["id"]
    as_student(sid)
    tasks = client.get("/api/tasks").json()
    picked = [t for t in tasks if t["recommended"]]
    assert 1 <= len(picked) <= 3 and all(t["difficulty"] == 1 for t in picked)
    prog = client.get("/api/progress").json()
    assert prog["level"]["level"] == 1 and prog["level"]["next"]
    # two strong basic solutions open the middle level
    for t in [t for t in tasks if t["difficulty"] == 1][:2]:
        client.post("/api/submissions", json={"task_id": t["id"], "code": "pass", "test_results": passing_tests(t), "use_llm": False})
    lvl = client.get("/api/progress").json()["level"]
    assert lvl["by_level"]["1"]["done"] == 2


def test_import_preview_then_commit_and_email_match(client):
    csv_text = ("ФИО;Email;Группа\nИмпортов Иван Иванович;ivan@uni.test;ИМ-1\nПетров Пётр;;\n"
                "Плохой Email;not-an-email;ИМ-1\nИмпортов Иван Иванович;ivan@uni.test;ИМ-1\n")
    files = {"file": ("list.csv", csv_text.encode("utf-8"), "text/csv")}
    prev = client.post("/api/students/import", files=files, data={"group": "ИМ-2"}).json()
    assert prev["committed"] is False
    assert prev["counts"] == {"create": 2, "update": 0, "same": 0, "error": 2}
    assert prev["rows"][1]["group_name"] == "ИМ-2"  # default group fills the gap
    assert client.get("/api/groups").json() and not any(g["group_name"] == "ИМ-1" for g in client.get("/api/groups").json())

    done = client.post("/api/students/import", files=files, data={"group": "ИМ-2", "commit": "true"}).json()
    assert done["committed"] and done["counts"]["create"] == 2
    again = client.post("/api/students/import", files={"file": ("l.csv", "ФИО;Email;Группа\nИванов-Импортов Иван;ivan@uni.test;ИМ-3\n".encode(), "text/csv")},
                        data={"commit": "true"}).json()
    assert again["counts"]["update"] == 1  # matched by email: renamed and moved, not duplicated
    names = [s["name"] for s in client.get("/api/students").json()]
    assert "Иванов-Импортов Иван" in names and "Импортов Иван Иванович" not in names


def test_import_xlsx_with_split_name_columns(client):
    import io

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Фамилия", "Имя", "Отчество", "Почта"])
    ws.append(["Сидорова", "Анна", "Петровна", "anna@uni.test"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/students/import", files={"file": ("l.xlsx", buf.getvalue(), "application/octet-stream")},
                    data={"group": "ИМ-X"}).json()
    assert r["rows"][0]["name"] == "Сидорова Анна Петровна" and r["rows"][0]["email"] == "anna@uni.test"
    assert r["counts"]["create"] == 1


def test_gemini_skips_models_on_cooldown(monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "GEMINI_MODEL", "a")
    monkeypatch.setattr(llm, "GEMINI_FALLBACKS", ["b", "c"])
    monkeypatch.setattr(llm, "_skip_until", {})
    assert llm._gemini_order() == ["a", "b", "c"]
    llm._cool("a", 60)
    assert llm._gemini_order() == ["b", "c", "a"]  # the cooling model is still a last resort


def _fake_gemini(monkeypatch, script):
    """script(model, config) -> response text or raises; returns the call log."""
    from types import SimpleNamespace

    from app import llm
    calls = []

    def generate_content(model, contents, config):
        calls.append((model, str(config.thinking_config.thinking_level.value).lower() if config.thinking_config else None))
        return SimpleNamespace(text=script(model, config, len(calls)))

    monkeypatch.setattr(llm, "_clients", {"gemini": SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))})
    monkeypatch.setattr(llm, "GEMINI_MODEL", "a")
    monkeypatch.setattr(llm, "GEMINI_FALLBACKS", ["b"])
    monkeypatch.setattr(llm, "GEMINI_THINKING", "minimal")
    monkeypatch.setattr(llm, "_skip_until", {})
    monkeypatch.setattr(llm, "_no_thinking", set())
    monkeypatch.setattr(llm, "RETRY_PAUSE_S", 0)
    return calls


def _api_error(code, message):
    from google.genai import errors
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


def test_gemini_retries_without_unsupported_thinking_level(monkeypatch):
    from app import llm

    def script(model, config, n):
        if config.thinking_config:
            raise _api_error(400, "Thinking level MINIMAL is not supported for this model.")
        return '{"ok": true}'
    calls = _fake_gemini(monkeypatch, script)
    assert llm._gemini("s", "u", {"type": "object"}, "low") == ({"ok": True}, "a")
    assert calls == [("a", "minimal"), ("a", None)]
    llm._gemini("s", "u", {"type": "object"}, "low")
    assert calls[-1] == ("a", None)  # remembered: no second rejected request


def test_gemini_tries_again_after_everything_is_overloaded(monkeypatch):
    from app import llm

    def script(model, config, n):
        if n <= 2:
            raise _api_error(503, "The model is overloaded.")
        return '{"ok": 1}'
    calls = _fake_gemini(monkeypatch, script)
    data, model = llm._gemini("s", "u", {"type": "object"}, "low")
    assert data == {"ok": 1} and len(calls) == 3

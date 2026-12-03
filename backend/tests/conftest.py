"""Test setup: a throwaway SQLite database, no LLM, no Supabase — every request is a local teacher unless a test
switches the current user to a student."""
import os
import sys
import tempfile
from pathlib import Path

# Must be set before the app (and backend/.env, which only fills unset names) is imported.
_tmp = tempfile.mkdtemp(prefix="codeassess-test-")
os.environ["CODEASSESS_DB"] = str(Path(_tmp) / "test.db")
os.environ["DATABASE_URL"] = ""
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_JWT_SECRET"] = ""
os.environ["LLM_PROVIDER"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import CurrentUser, current_user  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs the lifespan: schema, migrations, demo seed
        yield c


@pytest.fixture
def as_student(client):
    """Switch requests to a student account linked to the given students.id."""
    def use(student_id: int, name: str = "Студент"):
        app.dependency_overrides[current_user] = lambda: CurrentUser(
            id=f"stu-{student_id}", email=f"s{student_id}@test", role="student", student_id=student_id, name=name)
    yield use
    app.dependency_overrides.pop(current_user, None)


def passing_tests(task: dict) -> list[dict]:
    return [{**t, "actual": t["expected"], "passed": True, "error": None} for t in task["tests"]]

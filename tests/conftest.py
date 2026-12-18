import os
import sys
import tempfile

# Use a throw-away database for tests, set BEFORE the app is imported.
_db_file = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db_file}"
os.environ["SECRET_KEY"] = "test-secret"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest  # noqa: E402

import app as zeon  # noqa: E402


@pytest.fixture()
def client():
    zeon.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with zeon.app.app_context():
        zeon.db.drop_all()
        zeon.db.create_all()
        admin = zeon.User(name="Admin", email="admin@test.com", role="admin")
        admin.set_password("adminpass")
        student = zeon.User(name="Stu", email="stu@test.com", role="user")
        student.set_password("stupass")
        cat = zeon.Category(name="Programming")
        skill = zeon.Skill(name="Python", level="Intermediate Level", category=cat)
        for i in range(4):
            q = zeon.Question(question_text=f"Q{i}", explanation=f"Because {i}")
            for code in "ABCD":
                q.answers.append(zeon.Answer(answer_text=f"{code}{i}", is_correct=(code == "B")))
            skill.questions.append(q)
        zeon.db.session.add_all([admin, student, skill])
        zeon.db.session.commit()
    return zeon.app.test_client()


def login(client, email, password):
    return client.post("/", data={"username": email, "password": password},
                       follow_redirects=False)

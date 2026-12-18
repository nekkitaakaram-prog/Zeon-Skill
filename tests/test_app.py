import time

import ai
import app as zeon
from conftest import login


# ---------- authentication & security ----------
def test_password_is_hashed(client):
    with zeon.app.app_context():
        user = zeon.User.query.filter_by(email="stu@test.com").first()
        assert user.password_hash != "stupass"
        assert user.check_password("stupass")


def test_login_wrong_password_fails(client):
    resp = login(client, "stu@test.com", "wrong")
    assert resp.status_code == 302 and resp.location.endswith("/")
    assert client.get("/home").status_code == 302  # still logged out


def test_register_never_creates_admin(client):
    client.post("/register", data={"name": "Eve", "email": "eve@zeon.com", "password": "secret1"})
    with zeon.app.app_context():
        assert zeon.User.query.filter_by(email="eve@zeon.com").first().role == "user"


def test_register_rejects_short_password(client):
    client.post("/register", data={"name": "Bob", "email": "bob@test.com", "password": "123"})
    with zeon.app.app_context():
        assert zeon.User.query.filter_by(email="bob@test.com").first() is None


def test_admin_routes_blocked_for_anonymous_and_students(client):
    for url in ["/categories", "/all-skill", "/editskill/1", "/skill-results", "/dashboard"]:
        assert client.get(url).status_code == 302
    assert client.post("/skills/delete/1").status_code == 302
    login(client, "stu@test.com", "stupass")
    assert client.post("/skills/delete/1").status_code == 302
    with zeon.app.app_context():
        assert zeon.db.session.get(zeon.Skill, 1) is not None  # nothing was deleted


def test_admin_can_open_admin_pages(client):
    login(client, "admin@test.com", "adminpass")
    for url in ["/dashboard", "/categories", "/all-skill", "/create-skill",
                "/editskill/1", "/skill-results"]:
        assert client.get(url).status_code == 200, url


# ---------- taking a test ----------
def _answers_for(client, correct_count):
    """Build form data: choose the correct option (B) for the first N questions."""
    data = {}
    with zeon.app.app_context():
        skill = zeon.db.session.get(zeon.Skill, 1)
        for i, q in enumerate(skill.questions):
            pick = next(a for a in q.answers if a.is_correct == (i < correct_count))
            data[f"question_{q.id}"] = str(pick.id)
    return data


def test_full_test_flow_scores_and_stores_answers(client):
    login(client, "stu@test.com", "stupass")
    assert client.get("/testqn/1").status_code == 200
    resp = client.post("/testresult/1", data=_answers_for(client, 3))
    assert resp.status_code == 302
    page = client.get(resp.location)
    assert page.status_code == 200 and b"3 / 4" in page.data
    assert b"Because" in page.data  # explanation shown for the wrong answer
    with zeon.app.app_context():
        attempt = zeon.UserScore.query.one()
        assert attempt.score == 3 and len(attempt.answers) == 4


def test_cannot_retake_or_double_submit(client):
    login(client, "stu@test.com", "stupass")
    client.get("/testqn/1")
    client.post("/testresult/1", data=_answers_for(client, 4))
    assert client.get("/testqn/1").status_code == 302          # retake blocked
    client.post("/testresult/1", data=_answers_for(client, 4))  # double submit
    with zeon.app.app_context():
        assert zeon.UserScore.query.count() == 1


def test_submit_without_starting_is_rejected(client):
    login(client, "stu@test.com", "stupass")
    resp = client.post("/testresult/1", data=_answers_for(client, 4))
    assert resp.status_code == 302
    with zeon.app.app_context():
        assert zeon.UserScore.query.count() == 0


def test_late_submission_scores_zero(client):
    login(client, "stu@test.com", "stupass")
    client.get("/testqn/1")
    with client.session_transaction() as sess:
        sess["start_1"] = time.time() - 10_000     # pretend the test started long ago
    client.post("/testresult/1", data=_answers_for(client, 4))
    with zeon.app.app_context():
        attempt = zeon.UserScore.query.one()
        assert attempt.timed_out and attempt.score == 0


def test_results_pages_and_leaderboard(client):
    login(client, "stu@test.com", "stupass")
    client.get("/testqn/1")
    client.post("/testresult/1", data=_answers_for(client, 2))
    assert b"Python" in client.get("/viewresult").data
    assert b"Stu" in client.get("/leaderboard/1").data
    login(client, "admin@test.com", "adminpass")  # no-op: already logged in as student
    client.get("/logout")
    login(client, "admin@test.com", "adminpass")
    assert client.get("/viewresults/1").status_code == 200
    assert b"50.00" in client.get("/viewresults/1").data


def test_student_cannot_view_someone_elses_result(client):
    login(client, "stu@test.com", "stupass")
    client.get("/testqn/1")
    client.post("/testresult/1", data=_answers_for(client, 2))
    client.get("/logout")
    with zeon.app.app_context():
        other = zeon.User(name="Other", email="other@test.com", role="user")
        other.set_password("otherpass")
        zeon.db.session.add(other)
        zeon.db.session.commit()
    login(client, "other@test.com", "otherpass")
    assert client.get("/myresult/1").status_code == 302


# ---------- admin: create skill (the old code lost the correct answers) ----------
def test_create_skill_saves_correct_answer(client):
    login(client, "admin@test.com", "adminpass")
    client.post("/create-skill", data={
        "name": "SQL", "level": "Mid-Level", "category_id": "1", "description": "d",
        "questions[]": ["What is a primary key?"],
        "option_a[]": ["A duplicate"], "option_b[]": ["A unique row identifier"],
        "option_c[]": ["A view"], "option_d[]": ["A trigger"],
        "correct_answer[]": ["B"], "explanations[]": ["Keys identify rows."],
    })
    with zeon.app.app_context():
        skill = zeon.Skill.query.filter_by(name="SQL").one()
        correct = [a.answer_text for a in skill.questions[0].answers if a.is_correct]
        assert correct == ["A unique row identifier"]
        assert skill.questions[0].explanation == "Keys identify rows."


def test_create_skill_rejects_question_without_correct_answer(client):
    login(client, "admin@test.com", "adminpass")
    client.post("/create-skill", data={
        "name": "Bad", "level": "Mid-Level", "category_id": "1",
        "questions[]": ["Q?"], "option_a[]": ["a"], "option_b[]": ["b"],
        "option_c[]": ["c"], "option_d[]": ["d"], "correct_answer[]": [""],
    })
    with zeon.app.app_context():
        assert zeon.Skill.query.filter_by(name="Bad").first() is None


def test_deleting_skill_removes_its_scores(client):
    login(client, "stu@test.com", "stupass")
    client.get("/testqn/1")
    client.post("/testresult/1", data=_answers_for(client, 4))
    client.get("/logout")
    login(client, "admin@test.com", "adminpass")
    client.post("/skills/delete/1")
    with zeon.app.app_context():
        assert zeon.UserScore.query.count() == 0 and zeon.UserAnswer.query.count() == 0


# ---------- AI ----------
GOOD = ('[{"question":"What is 2+2?","options":["3","4","5","6"],'
        '"correct":"B","explanation":"Basic addition."}]')


def test_parse_questions_accepts_valid_json_and_fences():
    assert ai.parse_questions(GOOD)[0]["correct"] == "B"
    assert ai.parse_questions("```json\n" + GOOD + "\n```")[0]["options"][1] == "4"


def test_parse_questions_skips_malformed_items():
    bad = '[{"question":"x","options":["a","b"],"correct":"A"}]'
    try:
        ai.parse_questions(bad)
        assert False, "should raise"
    except ai.AIError:
        pass


def test_ai_endpoint_is_admin_only_and_handles_missing_key(client, monkeypatch):
    assert client.post("/admin/ai/generate", json={"topic": "x"}).status_code == 302
    login(client, "admin@test.com", "adminpass")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    resp = client.post("/admin/ai/generate", json={"topic": "Python"})
    assert resp.status_code == 400 and "GEMINI_API_KEY" in resp.get_json()["error"]


def test_ai_endpoint_returns_questions(client, monkeypatch):
    monkeypatch.setattr(ai, "generate_mcqs",
                        lambda topic, level, count: ai.parse_questions(GOOD))
    login(client, "admin@test.com", "adminpass")
    resp = client.post("/admin/ai/generate", json={"topic": "Maths", "count": 1})
    assert resp.status_code == 200 and resp.get_json()["questions"][0]["correct"] == "B"

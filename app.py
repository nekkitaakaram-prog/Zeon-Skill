"""Zeon Skill - an online skill assessment platform (Flask + SQLAlchemy).

Roles:  user  -> takes timed MCQ tests, sees results, history and leaderboards
        admin -> manages categories, skills and questions, sees all results,
                 can generate questions with AI
"""
import os
import random
import secrets
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

import click
from flask import (Flask, flash, jsonify, redirect, render_template, request,
                   session, url_for)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

import ai

# ---------------------------------------------------------------------------
# App setup (all secrets/config come from environment variables)
# ---------------------------------------------------------------------------
app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
if not os.environ.get("SECRET_KEY"):
    print("WARNING: SECRET_KEY not set. Using a temporary key (sessions reset on restart).")

# SQLite by default; set DATABASE_URL to use MySQL/PostgreSQL, e.g.
# mysql+pymysql://user:password@localhost/zeonskill
database_url = os.environ.get("DATABASE_URL") or "sqlite:///zeon.db"
if database_url.startswith("postgres://"):  # some hosts still give the old prefix
    database_url = database_url.replace("postgres://", "postgresql://", 1)
if database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}  # reconnect if the host closed the connection
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.permanent_session_lifetime = timedelta(minutes=60)
db = SQLAlchemy(app)
csrf = CSRFProtect(app)

SECONDS_PER_QUESTION = 30   # test duration = questions x 30 s
GRACE_SECONDS = 20          # allowance for network delay on submit
PASS_PERCENTAGE = 50


# ---------------------------------------------------------------------------
# Database models
# ---------------------------------------------------------------------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="user")  # "admin" or "user"

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)


class Skill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(200))
    level = db.Column(db.String(50))
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=True)

    category = db.relationship("Category", backref="skills")
    questions = db.relationship("Question", backref="skill", lazy=True,
                                cascade="all, delete-orphan")
    user_scores = db.relationship("UserScore", backref="skill", lazy=True,
                                  cascade="all, delete-orphan")


class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question_text = db.Column(db.String(500), nullable=False)
    explanation = db.Column(db.String(1000))  # shown to students after the test
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id"), nullable=False)
    answers = db.relationship("Answer", backref="question", lazy=True,
                              cascade="all, delete-orphan")


class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    answer_text = db.Column(db.String(200), nullable=False)
    is_correct = db.Column(db.Boolean, default=False, nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey("question.id"), nullable=False)


class UserScore(db.Model):
    """One finished attempt of one skill by one user."""
    __table_args__ = (db.UniqueConstraint("user_id", "skill_id", name="uq_user_skill"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id"), nullable=False)
    user_name = db.Column(db.String(100), nullable=False)
    user_email = db.Column(db.String(100), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    percentage = db.Column(db.Float, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    submitted_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
                             nullable=False)
    timed_out = db.Column(db.Boolean, default=False, nullable=False)

    answers = db.relationship("UserAnswer", backref="attempt", lazy=True,
                              cascade="all, delete-orphan")


class UserAnswer(db.Model):
    """What the student answered. Texts are copied so later edits don't change history."""
    id = db.Column(db.Integer, primary_key=True)
    score_id = db.Column(db.Integer, db.ForeignKey("user_score.id"), nullable=False)
    question_text = db.Column(db.String(500), nullable=False)
    selected_text = db.Column(db.String(200))
    correct_text = db.Column(db.String(200))
    explanation = db.Column(db.String(1000))
    is_correct = db.Column(db.Boolean, default=False, nullable=False)


with app.app_context():
    db.create_all()
    # On hosts without a shell (e.g. Render free plan) create the first admin from
    # environment variables. An existing account is never changed.
    _admin_email = (os.environ.get("ADMIN_EMAIL") or "").strip().lower()
    _admin_password = os.environ.get("ADMIN_PASSWORD") or ""
    if _admin_email and len(_admin_password) >= 8 \
            and not User.query.filter_by(email=_admin_email).first():
        _admin = User(name=os.environ.get("ADMIN_NAME", "Admin"), email=_admin_email, role="admin")
        _admin.set_password(_admin_password)
        db.session.add(_admin)
        db.session.commit()


# ---------------------------------------------------------------------------
# Helpers and access control
# ---------------------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access only.", "danger")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def status_for(percentage):
    if percentage >= PASS_PERCENTAGE:
        return "Pass"
    return "Average" if percentage >= 35 else "Fail"


def test_seconds(skill):
    return max(len(skill.questions), 1) * SECONDS_PER_QUESTION


def save_questions_from_form(skill):
    """Read the create-skill form lists and add valid questions to the skill.

    Returns the number of questions saved. Raises ValueError for invalid input.
    """
    questions = request.form.getlist("questions[]")
    options = {code: request.form.getlist(f"option_{code.lower()}[]") for code in "ABCD"}
    corrects = request.form.getlist("correct_answer[]")
    explanations = request.form.getlist("explanations[]")

    def pick(lst, i):
        return lst[i].strip() if i < len(lst) and lst[i] else ""

    saved = 0
    for i, q_text in enumerate(questions):
        q_text = q_text.strip()
        if not q_text:
            continue
        answers = [(code, pick(options[code], i)) for code in "ABCD"]
        answers = [(code, text) for code, text in answers if text]
        correct = pick(corrects, i)
        if len(answers) < 2 or correct not in [code for code, _ in answers]:
            raise ValueError(f"Question {i + 1}: add at least 2 options and choose a correct answer.")
        question = Question(question_text=q_text[:500],
                            explanation=pick(explanations, i)[:1000] or None)
        skill.questions.append(question)
        for code, text in answers:
            question.answers.append(Answer(answer_text=text[:200], is_correct=(code == correct)))
        saved += 1
    return saved


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard" if session.get("role") == "admin" else "home"))

    if request.method == "POST":
        email = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()

        if user and user.check_password(password):
            session.clear()
            session.permanent = True
            session["username"] = user.name
            session["email"] = user.email
            session["role"] = user.role
            session["user_id"] = user.id
            flash(f"Welcome back, {user.name}!", "success")
            return redirect(url_for("dashboard" if user.role == "admin" else "home"))

        flash("Invalid email or password", "danger")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or "@" not in email or "." not in email:
            flash("Please enter a valid name and email.", "danger")
            return redirect(url_for("register"))
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return redirect(url_for("register"))
        if User.query.filter_by(email=email).first():
            flash("Email already registered", "danger")
            return redirect(url_for("register"))

        # Everyone who registers is a normal user. Admins are created with the
        # `flask --app app create-admin` command (see README).
        user = User(name=name, email=email, role="user")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash("Successfully Registered!", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# User routes
# ---------------------------------------------------------------------------
@app.route("/home")
@login_required
def home():
    if session.get("role") != "user":
        return redirect(url_for("dashboard"))
        skills = Skill.query.order_by(Skill.id.desc()).limit(6).all()
    return render_template("home.html", skills=skills, header=True, footer=True)


@app.route("/popularquiz")
@login_required
def popularquiz():
    skills_by_category = {}
    for skill in Skill.query.order_by(Skill.id).all():
        name = skill.category.name if skill.category else "General"
        skills_by_category.setdefault(name, []).append(skill)
    return render_template("popularquiz.html", skills_by_category=skills_by_category,
                           categories=list(skills_by_category.keys()),
                           header=True, footer=True)


@app.route("/testqn/<int:skill_id>")
@login_required
def testqn(skill_id):
    skill = db.get_or_404(Skill, skill_id)
    user_id = session["user_id"]

    if UserScore.query.filter_by(user_id=user_id, skill_id=skill.id).first():
        flash("You have already attempted this test. You cannot retake it.", "danger")
        return redirect(url_for("viewresult"))
    if not skill.questions:
        flash("This test has no questions yet.", "warning")
        return redirect(url_for("popularquiz"))

    # The server keeps the start time, so refreshing the page cannot reset the clock.
    key = f"start_{skill_id}"
    total = test_seconds(skill)
    started = session.get(key)
    if not started or time.time() - started > total + GRACE_SECONDS:
        started = time.time()
        session[key] = started
    remaining = max(int(total - (time.time() - started)), 1)

    questions = list(skill.questions)
    random.shuffle(questions)
    return render_template("testqn.html", skill=skill, questions=questions,
                           remaining_seconds=remaining, footer=True)


@app.route("/quizview")
@login_required
def quizview():
        return redirect(url_for("popularquiz"))


@app.route("/testresult/<int:skill_id>", methods=["POST"])
@login_required
def testresult(skill_id):
    skill = db.get_or_404(Skill, skill_id)
    user = db.get_or_404(User, session["user_id"])

    if UserScore.query.filter_by(user_id=user.id, skill_id=skill.id).first():
        flash("You have already submitted this test.", "danger")
        return redirect(url_for("viewresult"))

    started = session.pop(f"start_{skill_id}", None)
    if started is None:
        flash("Please start the test from the quiz page.", "warning")
        return redirect(url_for("popularquiz"))

    timed_out = time.time() - started > test_seconds(skill) + GRACE_SECONDS
    total = len(skill.questions)
    score = 0
    attempt = UserScore(user_id=user.id, skill_id=skill.id, user_name=user.name,
                        user_email=user.email, score=0, total=total,
                        percentage=0.0, timed_out=timed_out)

    for question in skill.questions:
        correct = next((a for a in question.answers if a.is_correct), None)
        selected = None
        raw = request.form.get(f"question_{question.id}")
        if raw and raw.isdigit() and not timed_out:
            selected = next((a for a in question.answers if a.id == int(raw)), None)
        is_correct = bool(selected and selected.is_correct)
        score += int(is_correct)
        attempt.answers.append(UserAnswer(
            question_text=question.question_text,
            selected_text=selected.answer_text if selected else None,
            correct_text=correct.answer_text if correct else None,
            explanation=question.explanation,
            is_correct=is_correct))

    attempt.score = score
    attempt.percentage = (score / total) * 100 if total else 0.0
    db.session.add(attempt)
    db.session.commit()

    if timed_out:
        flash("Time limit exceeded, so this attempt was scored as 0.", "danger")
    return redirect(url_for("myresult", score_id=attempt.id))


@app.route("/myresult/<int:score_id>")
@login_required
def myresult(score_id):
    attempt = db.get_or_404(UserScore, score_id)
    if attempt.user_id != session["user_id"] and session.get("role") != "admin":
        flash("You can only view your own results.", "danger")
        return redirect(url_for("viewresult"))
    results = [{
        "question": a.question_text,
        "user_answer": a.selected_text or "Not Answered",
        "correct_answer": a.correct_text or "N/A",
        "is_correct": a.is_correct,
        "explanation": a.explanation,
    } for a in attempt.answers]
    return render_template("testresult.html", skill=attempt.skill, total=attempt.total,
                           score=attempt.score, results=results,
                           passed=attempt.percentage >= PASS_PERCENTAGE,
                           attempt=attempt)


@app.route("/viewresult")
@login_required
def viewresult():
    attempts = (UserScore.query.filter_by(user_id=session["user_id"])
                .order_by(UserScore.submitted_at.desc()).all())
    passed = sum(1 for a in attempts if a.percentage >= PASS_PERCENTAGE)
    return render_template("viewresult.html", attempts=attempts, passed=passed,
                           failed=len(attempts) - passed,
                           pass_percentage=PASS_PERCENTAGE, footer=True)


@app.route("/leaderboard/<int:skill_id>")
@login_required
def leaderboard(skill_id):
    skill = db.get_or_404(Skill, skill_id)
    rows = (UserScore.query.filter_by(skill_id=skill.id, timed_out=False)
            .order_by(UserScore.percentage.desc(), UserScore.submitted_at.asc())
            .limit(10).all())
    return render_template("leaderboard.html", skill=skill, rows=rows)


# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------
@app.route("/dashboard")
@admin_required
def dashboard():
    attempted_skills_count = db.session.query(UserScore.skill_id).distinct().count()

    recent_skills_data = []
    for skill in Skill.query.order_by(Skill.id.desc()).limit(5).all():
        recent_skills_data.append({
            "title": skill.name,
            "category": skill.category.name if skill.category else "N/A",
            "questions": len(skill.questions),
            "marks": len(skill.questions),  # 1 mark per question
            "attempts": UserScore.query.filter_by(skill_id=skill.id).count(),
        })

    # Analytics: attempts, average score and pass rate per skill
    stats_rows = (db.session.query(
                    Skill.id, Skill.name, func.count(UserScore.id),
                    func.avg(UserScore.percentage))
                  .join(UserScore, UserScore.skill_id == Skill.id)
                  .group_by(Skill.id, Skill.name).all())
    skill_stats = []
    for skill_id, name, attempts, avg in stats_rows:
        pass_count = UserScore.query.filter(
            UserScore.skill_id == skill_id,
            UserScore.percentage >= PASS_PERCENTAGE).count()
        skill_stats.append({"name": name, "attempts": attempts,
                            "avg": round(avg or 0, 1),
                            "pass_rate": round(100 * pass_count / attempts, 1)})

    return render_template("dashboard.html", username=session.get("username"),
                           footer=True, sidebar=True, header=True,
                           categories_count=Category.query.count(),
                           skills_count=Skill.query.count(),
                           attempted_skills_count=attempted_skills_count,
                           users_count=User.query.count(),
                           recent_skills=recent_skills_data, skill_stats=skill_stats)


@app.route("/categories", methods=["GET", "POST"])
@admin_required
def categories():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name and not Category.query.filter_by(name=name).first():
            db.session.add(Category(name=name[:100]))
            db.session.commit()
        return redirect(url_for("categories"))
    cats = Category.query.order_by(Category.id.asc()).all()
    return render_template("categories.html", categories=cats)


@app.route("/create-skill", methods=["GET", "POST"])
@admin_required
def createskill():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        level = request.form.get("level", "").strip()
        category_id = request.form.get("category_id", "")

        if not name or not level or not category_id.isdigit():
            flash("Please fill Name, Level and Category.", "danger")
            return redirect(url_for("createskill"))

        skill = Skill(name=name[:100], description=description[:200] or None,
                      level=level, category_id=int(category_id))
        try:
            save_questions_from_form(skill)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("createskill"))

        db.session.add(skill)
        db.session.commit()
        flash("Skill created.", "success")
        return redirect(url_for("allskill"))

    categories_list = Category.query.order_by(Category.name).all()
    return render_template("create-skill.html", categories=categories_list)


@app.route("/admin/ai/generate", methods=["POST"])
@admin_required
def ai_generate():
    """Returns AI-generated MCQs as JSON. The admin reviews them before saving."""
    payload = request.get_json(silent=True) or {}
    try:
        count = int(payload.get("count", 5))
    except (TypeError, ValueError):
        count = 5
    try:
        questions = ai.generate_mcqs(payload.get("topic", ""),
                                     payload.get("level", "Intermediate"), count)
    except ai.AIError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"questions": questions})


@app.route("/all-skill", methods=["GET", "POST"])
@admin_required
def allskill():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        level = request.form.get("level", "").strip()
        category_id = request.form.get("category_id", "")
        if name and level and category_id.isdigit():
            db.session.add(Skill(name=name[:100], description=description[:200] or None,
                                 level=level, category_id=int(category_id)))
            db.session.commit()
        return redirect(url_for("allskill"))

    skills = Skill.query.order_by(Skill.id.asc()).all()
    categories_list = Category.query.order_by(Category.name).all()
    return render_template("all-skill.html", skills=skills, categories=categories_list)


@app.route("/editskill/<int:id>", methods=["GET", "POST"])
@admin_required
def editskill(id):
    skill = db.get_or_404(Skill, id)
    categories_list = Category.query.all()

    if request.method == "POST":
        skill.name = request.form.get("name", skill.name).strip()[:100]
        skill.description = request.form.get("description", "").strip()[:200]
        category_id = request.form.get("category_id", "")
        if category_id.isdigit():
            skill.category_id = int(category_id)
        skill.level = request.form.get("level", skill.level)

        q_ids = request.form.getlist("question_ids[]")
        q_texts = request.form.getlist("questions[]")
        opts = {c: request.form.getlist(f"option_{c.lower()}[]") for c in "ABCD"}
        new_qs = request.form.getlist("new_questions[]")
        new_opts = {c: request.form.getlist(f"new_option_{c.lower()}[]") for c in "ABCD"}

        # correct answers arrive as correct_answer[0], correct_answer[1], ...
        corrects = {}
        for key, value in request.form.items():
            if key.startswith("correct_answer["):
                try:
                    corrects[int(key[key.find("[") + 1:key.find("]")])] = value
                except ValueError:
                    continue

        def safe_get(lst, i):
            return lst[i].strip() if i < len(lst) and lst[i] else ""

        # 1) update existing questions (answers are replaced)
        for i, qid in enumerate(q_ids):
            question = db.session.get(Question, int(qid)) if qid.isdigit() else None
            if not question or question.skill_id != skill.id:
                continue
            question.question_text = safe_get(q_texts, i) or question.question_text
            question.answers.clear()
            for code in "ABCD":
                text = safe_get(opts[code], i)
                if text:
                    question.answers.append(Answer(answer_text=text[:200],
                                                   is_correct=(corrects.get(i) == code)))

        # 2) add new questions
        start = len(q_ids)
        for j, q_text in enumerate(new_qs):
            if not q_text.strip():
                continue
            question = Question(question_text=q_text.strip()[:500])
            skill.questions.append(question)
            for code in "ABCD":
                text = safe_get(new_opts[code], j)
                if text:
                    question.answers.append(Answer(answer_text=text[:200],
                                                   is_correct=(corrects.get(start + j) == code)))

        db.session.commit()
        flash("Skill updated successfully!", "success")
        return redirect(url_for("allskill"))

    return render_template("edit-skill.html", skill=skill, categories=categories_list)


@app.route("/skills/delete/<int:id>", methods=["POST"])
@admin_required
def delete_skill(id):
    db.session.delete(db.get_or_404(Skill, id))
    db.session.commit()
    flash("Skill deleted.", "info")
    return redirect(url_for("allskill"))


@app.route("/skill-results")
@admin_required
def skillsresults():
    scores = UserScore.query.order_by(UserScore.submitted_at.desc()).all()
    return render_template("skills-results.html", scores=scores)


@app.route("/viewresults/<int:user_score_id>")
@admin_required
def viewresults(user_score_id):
    attempt = db.get_or_404(UserScore, user_score_id)
    skill = attempt.skill
    user_info = {
        "name": attempt.user_name,
        "email": attempt.user_email,
        "category": skill.category.name if skill and skill.category else "N/A",
        "skill": skill.name if skill else "N/A",
        "level": skill.level if skill else "N/A",
        "date": attempt.submitted_at.strftime("%d %b %Y, %H:%M UTC"),
    }
    score_info = {
        "score": attempt.score,
        "total": attempt.total,
        "percentage": f"{attempt.percentage:.2f}",
        "status": status_for(attempt.percentage),
    }
    questions_results = [{
        "question": a.question_text,
        "user_answer": a.selected_text or "Not Answered",
        "correct_answer": a.correct_text or "N/A",
        "is_correct": a.is_correct,
    } for a in attempt.answers]
    return render_template("view-results.html", user_info=user_info,
                           score_info=score_info, questions_results=questions_results)


# ---------------------------------------------------------------------------
# Command-line helpers:  flask --app app create-admin / seed-demo
# ---------------------------------------------------------------------------
@app.cli.command("create-admin")
@click.option("--name", prompt=True)
@click.option("--email", prompt=True)
@click.password_option()
def create_admin(name, email, password):
    """Create (or promote) an admin account."""
    email = email.strip().lower()
    user = User.query.filter_by(email=email).first() or User(email=email)
    user.name, user.role = name, "admin"
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    click.echo(f"Admin ready: {email}")


@app.cli.command("seed-demo")
def seed_demo():
    """Add a demo category and Python skill so the app is not empty."""
    category = Category.query.filter_by(name="Programming").first() or Category(name="Programming")
    skill = Skill(name="Python Basics", description="Core Python concepts",
                  level="Intermediate Level", category=category)
    demo = [
        ("Which keyword defines a function in Python?", ["def", "func", "function", "lambda"], "A",
         "Functions are defined with the def keyword."),
        ("What is the output of len([1, 2, 3])?", ["2", "3", "4", "Error"], "B",
         "len returns the number of items, which is 3."),
        ("Which data type is immutable?", ["list", "dict", "tuple", "set"], "C",
         "Tuples cannot be changed after creation."),
        ("Which symbol starts a comment in Python?", ["//", "#", "/*", "--"], "B",
         "A # starts a single-line comment."),
        ("What does 'pip' do?", ["Runs tests", "Installs packages", "Formats code", "Compiles code"], "B",
         "pip is the package installer for Python."),
    ]
    for text, options, correct, explanation in demo:
        q = Question(question_text=text, explanation=explanation)
        for code, option in zip("ABCD", options):
            q.answers.append(Answer(answer_text=option, is_correct=(code == correct)))
        skill.questions.append(q)
    db.session.add(skill)
    db.session.commit()
    click.echo("Demo skill added.")


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")

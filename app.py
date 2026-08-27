from flask import Flask, redirect, render_template, url_for, request, session, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import timedelta
import random


# Flask App Setup
app = Flask(__name__)
app.secret_key = "abcd"   # Secret key for session & flash messages


# Database Config
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///mydatabase.db"   # SQLite DB file
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)   # SQLAlchemy ORM

# Database Models
# User Table (for authentication)
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(10), nullable=False, default='user')  # "admin" or "user"

# Question Table (each question belongs to a skill)
class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question_text = db.Column(db.String(500), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey('skill.id'), nullable=False)  # FK → Skill
    answers = db.relationship('Answer', backref='question', lazy=True, cascade="all, delete-orphan")  # Related answers

# Answer Table (options for each question)
class Answer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    answer_text = db.Column(db.String(200), nullable=False)
    is_correct = db.Column(db.Boolean, default=False, nullable=False)  # Marks correct answer
    question_id = db.Column(db.Integer, db.ForeignKey('question.id'), nullable=False)  # FK → Question

# Category Table (groups skills)
class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)

# Skill Table (quiz topic, belongs to a category, has questions)
class Skill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(200))
    level = db.Column(db.String(50))   # Skill difficulty level
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=True)  # FK → Category

    category = db.relationship('Category', backref='skills')  # Relationship with Category
    questions = db.relationship('Question', backref='skill', lazy=True, cascade="all, delete-orphan")  # Related questions

class UserScore(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey('skill.id'), nullable=False) 
    user_name = db.Column(db.String(100), nullable=False)
    user_email = db.Column(db.String(100), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    percentage = db.Column(db.Float, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    
    skill = db.relationship('Skill', backref='user_scores')

# Session lifetime (auto logout after 60 minutes)
app.permanent_session_lifetime = timedelta(minutes=60)

with app.app_context():
     db.create_all() 


# --------------------
# USER ROUTES
# --------------------

# Login page (handles login form)
@app.route("/", methods=["GET", "POST"])
def login():
    # If already logged in → redirect based on role
    if 'username' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('dashboard'))
        return redirect(url_for('home'))

    if request.method == 'POST':
        email = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(email=email, password=password).first()

        if user:
            # Store user info in session
            session['username'] = user.name
            session['email'] = user.email
            session['role'] = user.role
            session['user_id'] = user.id 
            session.permanent = True
            flash(f"Welcome back, {user.name}!", "success")

            # Redirect by role
            if user.role == 'admin':
                return redirect(url_for('dashboard'))
            return redirect(url_for('home'))

        flash("Invalid email or password", "danger")
        return redirect(url_for('login'))

    return render_template("login.html")

# Registration page
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        role = 'admin' if email.endswith('@zeon.com') else 'user'  # Auto admin if email ends with @zeon.com

        # Prevent duplicate emails
        if User.query.filter_by(email=email).first():
            flash("Email already registered", "danger")
            return redirect(url_for('register'))

        # Save new user
        new_user = User(name=name, email=email, password=password, role=role)
        db.session.add(new_user)
        db.session.commit()

        flash("Successfully Registered!", "success")
        return redirect(url_for('login'))

    return render_template("register.html")


# Logout (clear session)
@app.route("/logout")
def logout():
     session.clear()
     flash("You have been logged out.", "info")
     return redirect(url_for('login'))

# Home page (only for users)
@app.route('/home')
def home():
    if 'username' not in session or session.get('role') != 'user':
        return redirect(url_for('login'))
    return render_template("home.html", header=True, footer=True)

# Popular Quiz (group skills by category)
@app.route('/popularquiz')
def popularquiz():
    if 'username' not in session:
            flash("Please log in to start a quiz.", "warning")
            return redirect(url_for('login'))

    all_skills = Skill.query.all()
    skills_by_category = {}
    for skill in all_skills:
        if skill.category not in skills_by_category:
            skills_by_category[skill.category] = []
        skills_by_category[skill.category].append(skill)
        
    return render_template(
        "popularquiz.html", 
        skills_by_category=skills_by_category, 
        categories=skills_by_category.keys(),
        header=True,
        footer=True
    )

# Test Question Page (user attempts quiz)
@app.route('/testqn/<int:skill_id>' , methods=['GET','POST'])
def testqn(skill_id):
    if 'username' not in session:
        flash("Please log in to start a quiz.", "warning")
        return redirect(url_for('login'))
    
    user_id = session.get('user_id')
    skill = Skill.query.get_or_404(skill_id)

    existing_attempt = UserScore.query.filter_by(user_id=user_id, skill_id=skill.id).first()
    if existing_attempt:
        flash("You have already attempted this test. You cannot retake it.", "danger")
        return redirect(url_for('popularquiz'))

    # Shuffle questions
    questions = list(skill.questions)
    random.shuffle(questions)

    return render_template("testqn.html", skill=skill, questions=questions, footer=True, quiz_duration=5)


# Placeholder quiz-related pages
@app.route('/quizview')
def quizview():
    return render_template("quizview.html", footer=True)

@app.route('/testresult/<int:skill_id>', methods=['POST','GET'])
def testresult(skill_id):
    # Check login
    if 'username' not in session:
        flash("Please log in.", "warning")
        return redirect(url_for('login'))

    user_id = session.get('user_id')
    if not user_id:
        flash("User session expired. Please log in again.", "warning")
        return redirect(url_for('login'))

    skill = Skill.query.get_or_404(skill_id)
    total = len(skill.questions)
    score = 0
    results = []

    for question in skill.questions:
        # Get selected answer from form
        ans_id = request.form.get(f'question_{question.id}')
        selected_answer = Answer.query.get(int(ans_id)) if ans_id else None

        if ans_id:
            try:
                selected = Answer.query.get(int(ans_id))
            except Exception:
                selected = None
        else:
            selected = None

        user_answer_text = selected.answer_text if selected else "Not Answered"
        correct_answer_obj = next((a for a in question.answers if a.is_correct), None)
        correct_answer_text = correct_answer_obj.answer_text if correct_answer_obj else "N/A"

        is_correct = bool(selected and selected.is_correct)
        if is_correct:
            score += 1

        # Append data for template
        results.append({
            'question_id': question.id,
            'question': question.question_text,
            'user_answer': user_answer_text,
            'correct_answer': correct_answer_text,
            'is_correct': is_correct
        })

    percentage = (score / total) * 100 if total > 0 else 0

    user = User.query.get_or_404(user_id)

    if user:
        userscore = UserScore(
            user_id=user.id,
            skill_id=skill.id,
            user_name=user.name,
            user_email=user.email,
            score=score,
            total=total,
            percentage=percentage
        )
    db.session.add(userscore)
    db.session.commit()

    # Pass/fail
    passed = score >= (total * 0.5) if total > 0 else False

    return render_template(
        'testresult.html',
        skill=skill,
        total=total,
        score=score,
        passed=passed,
        results=results
    )

@app.route('/viewresult')
def viewresult():
    if 'username' not in session:
            flash("Please log in to start a quiz.", "warning")
            return redirect(url_for('login'))
    
    return render_template("viewresult.html", footer=True)


# --------------------
# ADMIN ROUTES
# --------------------

# Dashboard (only for admins)
@app.route("/dashboard")
def dashboard():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

        # Fetch dynamic data
    categories_count = Category.query.count()
    skills_count = Skill.query.count()
    attempted_skills_count = UserScore.query.distinct(UserScore.skill_id).count()  # unique skills attempted
    users_count = User.query.count()

    # Recent Skills (last 5 added)
    recent_skills = Skill.query.order_by(Skill.id.desc()).limit(5).all()

    # Prepare table data for recent skills
    recent_skills_data = []
    for skill in recent_skills:
        total_questions = len(skill.questions)
        total_marks = total_questions  # assuming 1 mark per question
        attempts = UserScore.query.filter_by(skill_id=skill.id).count()
        category_name = skill.category.name if skill.category else "N/A"
        recent_skills_data.append({
            'title': skill.name,
            'category': category_name,
            'questions': total_questions,
            'marks': total_marks,
            'attempts': attempts
        })

    return render_template(
        "dashboard.html",
        username=session.get('username'),
        footer=True,
        sidebar=True,
        header=True,
        categories_count=categories_count,
        skills_count=skills_count,
        attempted_skills_count=attempted_skills_count,
        users_count=users_count,
        recent_skills=recent_skills_data
    )

# Categories (add/view categories)
@app.route("/categories", methods=['GET', 'POST'])
def categories():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if name:
            existing = Category.query.filter_by(name=name).first()
            if not existing:
                cat = Category(name=name)
                db.session.add(cat)
                db.session.commit()
        return redirect(url_for('categories'))
    cats = Category.query.order_by(Category.id.asc()).all()
    return render_template("categories.html", categories=cats)

# Create Skill (admin adds new skill + its questions/answers)
@app.route("/create-skill", methods=['GET', 'POST'])
def createskill():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))

    if request.method == 'POST':
        # Get skill details
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        level = request.form.get('level', '').strip()
        category_id = request.form.get('category_id')

        if not name or not level or not category_id:
            flash("Please fill Name, Level and Category.", "danger")
            return redirect(url_for('createskill'))

        # Save skill
        skill = Skill(
            name=name,
            description=description or None,
            level=level,
            category_id=int(category_id)
        )
        db.session.add(skill)
        db.session.commit()

        # Save related questions & answers
        questions = request.form.getlist("questions[]")
        options_a = request.form.getlist("option_a[]")
        options_b = request.form.getlist("option_b[]")
        options_c = request.form.getlist("option_c[]")
        options_d = request.form.getlist("option_d[]")
        corrects = request.form.getlist("correct_answer[]")

        corrects_map = {}

        # first try simple array style
        arr = request.form.getlist('correct_answer[]')
        if arr:
            for idx, val in enumerate(arr):
                if val:
                    corrects_map[idx] = val
        else:
            # fallback: keys like correct_answer[0], correct_answer[1], ...
            for key, val in request.form.items():
                if key.startswith('correct_answer['):
                    try:
                        idx = int(key[key.find('[') + 1 : key.find(']')])
                        corrects_map[idx] = val
                    except Exception:
                        pass

        for i, q_text in enumerate(questions):
            if not q_text.strip():
                continue

            # Save question
            question = Question(question_text=q_text.strip(), skill_id=skill.id)
            db.session.add(question)
            db.session.flush()  # ensure question.id is available

            # Save answers
            a = options_a[i].strip() if i < len(options_a) else ''
            b = options_b[i].strip() if i < len(options_b) else ''
            c = options_c[i].strip() if i < len(options_c) else ''
            d = options_d[i].strip() if i < len(options_d) else ''
            correct = corrects[i].strip() if i < len(corrects) else ''

            correct = corrects_map.get(i, '')

            ans_list = [('A', a), ('B', b), ('C', c), ('D', d)]
            for code, text in ans_list:
                if not text:
                    continue
                ans = Answer(
                    answer_text=text,
                    is_correct=(correct == code),
                    question_id=question.id
                )
                db.session.add(ans)

        db.session.commit()
        return redirect(url_for('allskill'))

    # GET request → show create form
    categories = Category.query.order_by(Category.name).all()
    return render_template("create-skill.html", categories=categories)

# View all skills
@app.route("/all-skill", methods=['GET', 'POST'])
def allskill():
    if request.method == 'POST':
        # Create skill from modal
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        level = request.form.get('level', '').strip()
        category_id = request.form.get('category_id')

        if name and level and category_id:
            s = Skill(name=name, description=description or None, level=level, category_id=int(category_id))
            db.session.add(s)
            db.session.commit()
        return redirect(url_for('allskill'))

    skills = Skill.query.order_by(Skill.id.asc()).all()
    categories = Category.query.order_by(Category.name).all()
    return render_template("all-skill.html", skills=skills, categories=categories)

# Edit a skill (admin can update skill info + its questions/answers)
@app.route("/editskill/<int:id>", methods=["GET", "POST"])
def editskill(id):
    skill = Skill.query.get_or_404(id)
    categories = Category.query.all()

    if request.method == "POST":
        # update skill details
        skill.name = request.form["name"]
        skill.description = request.form["description"]
        skill.category_id = request.form["category_id"]
        skill.level = request.form["level"]

        # update questions + answers
        q_ids = request.form.getlist("question_ids[]")
        q_texts = request.form.getlist("questions[]")
        a_texts = request.form.getlist("option_a[]")
        b_texts = request.form.getlist("option_b[]")
        c_texts = request.form.getlist("option_c[]")
        d_texts = request.form.getlist("option_d[]")

        # --- fetch arrays for newly added questions (separate lists) ---
        new_qs = request.form.getlist("new_questions[]")
        new_a = request.form.getlist("new_option_a[]")
        new_b = request.form.getlist("new_option_b[]")
        new_c = request.form.getlist("new_option_c[]")
        new_d = request.form.getlist("new_option_d[]")

        # collect correct answers dict like {0:"A", 1:"C", ...}
        corrects = {}
        for key, value in request.form.items():
            if key.startswith("correct_answer["):
                try:
                    idx = int(key[key.find("[") + 1 : key.find("]")])
                    corrects[idx] = value
                except ValueError:
                    continue

         # helper to avoid index errors
        def safe_get(lst, i):
            return lst[i] if i < len(lst) else ""

        # --- 1) Update existing questions and replace their answers ---
        for i, qid in enumerate(q_ids):
            if not qid:
                continue
            q = Question.query.get(int(qid))
            if not q:
                continue

             # update question text
            q.question_text = safe_get(q_texts, i).strip() if safe_get(q_texts, i) else q.question_text

            # delete old answers
            Answer.query.filter_by(question_id=q.id).delete()

            # add new answers A..D for this question (safe indexing)
            option_map = [
                ("A", safe_get(a_texts, i)),
                ("B", safe_get(b_texts, i)),
                ("C", safe_get(c_texts, i)),
                ("D", safe_get(d_texts, i)),
            ]
            for code, text in option_map:
                if not text or not text.strip():
                    continue
                is_corr = (corrects.get(i) == code)
                ans = Answer(answer_text=text.strip(), is_correct=is_corr, question_id=q.id)
                db.session.add(ans)

            # --- 2) Add newly created questions (if any) and their answers ---
        start_index = len(q_ids)  # indexes for new questions' correct_answer[...] keys start from here
        for j, q_text in enumerate(new_qs):
            if not q_text or not q_text.strip():
                continue
            new_q = Question(question_text=q_text.strip(), skill_id=skill.id)
            db.session.add(new_q)
            db.session.flush()  # get new_q.id

            idx = start_index + j  # index used in corrects dict for this new question

            new_options = [
                ("A", safe_get(new_a, j)),
                ("B", safe_get(new_b, j)),
                ("C", safe_get(new_c, j)),
                ("D", safe_get(new_d, j)),
            ]
            for code, text in new_options:
                if not text or not text.strip():
                    continue
                is_corr = (corrects.get(idx) == code)
                ans = Answer(answer_text=text.strip(), is_correct=is_corr, question_id=new_q.id)
                db.session.add(ans)

        db.session.commit()
        flash("Skill updated successfully!", "success")
        return redirect(url_for("allskill"))

    return render_template("edit-skill.html", skill=skill, categories=categories)


# Delete a skill
@app.route("/skills/delete/<int:id>", methods=['POST'])
def delete_skill(id):
    skill = Skill.query.get_or_404(id)
    db.session.delete(skill)
    db.session.commit()
    return redirect(url_for('allskill'))

# Skill Results (admin view)
@app.route("/skill-results")
def skillsresults():
    if session.get('role') != 'admin':
        flash("Access denied!", "danger")
        return redirect(url_for('login'))
    
    scores = UserScore.query.all()
    return render_template("skills-results.html", scores=scores)

# View Results (admin view)
@app.route("/viewresults/<int:user_score_id>")
def viewresults(user_score_id):
    score = UserScore.query.get_or_404(user_score_id)
    
    # User & skill info
    user_info = {
        'name': score.user_name,
        'email': score.user_email,
        'category': score.skill.category.name if score.skill and score.skill.category else "N/A",
        'skill': score.skill.name if score.skill else "N/A",
        'level': score.skill.level if score.skill else "N/A",
        'date': score.id , # Or add a created_at field if you want actual date
    }

    # Score info
    score_info = {
        'score': score.score,
        'total': score.total,
        'percentage': "%.2f" % score.percentage,
        'status': 'Pass' if score.percentage >= 50 else 'Average' if score.percentage >= 35 else 'Fail'
    }

    # Questions & answers (for accordion)
    questions_results = []
    if score.skill:
        for q in score.skill.questions:
            selected_answer = Answer.query.filter_by(question_id=q.id).first()  # Or track selected answer in UserScore
            correct_answer = next((a for a in q.answers if a.is_correct), None)
            questions_results.append({
                'question': q.question_text,
                'user_answer': selected_answer.answer_text if selected_answer else "Not Answered",
                'correct_answer': correct_answer.answer_text if correct_answer else "N/A",
                'is_correct': selected_answer.is_correct if selected_answer else False
            })

    return render_template(
        "view-results.html",
        user_info=user_info,
        score_info=score_info,
        questions_results=questions_results
    )



# --------------------
# Run App
# --------------------
if __name__ == "__main__":
    with app.app_context():
        app.run(debug=True)
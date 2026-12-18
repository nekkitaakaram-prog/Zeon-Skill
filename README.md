# Zeon Skill - Online Skill Assessment Platform

A Flask web app where admins create skill tests and students take timed multiple-choice
assessments, see instant results with explanations, and compare scores on leaderboards.
Admins can generate questions with AI (Google Gemini) and review analytics.

> Add screenshots here: `docs/login.png`, `docs/test.png`, `docs/dashboard.png`.

## Features

**Students**
- Register / log in, browse skills by category, take a shuffled timed MCQ test
- Server-enforced timer (30 s per question); refreshing the page cannot reset the clock
- Instant result with a per-question review and explanations for wrong answers
- "My Results" history and a Top-10 leaderboard for every skill

**Admins**
- Manage categories, skills and questions (create / edit / delete)
- **AI question generator**: enter a topic, get MCQs with answers and explanations, review, then save
- Dashboard with totals, attempts, average score and pass rate per skill (Chart.js)
- View every student's attempt with the exact answers they selected

**Engineering**
- Passwords hashed with Werkzeug, CSRF protection (Flask-WTF), role-based access control
- Secrets and configuration through environment variables, nothing hard-coded
- SQLAlchemy ORM with a unique constraint (one attempt per user per skill) and cascading deletes
- SQLite by default, MySQL / PostgreSQL through `DATABASE_URL`
- 19 automated tests (pytest)

## Tech stack
Python, Flask, Flask-SQLAlchemy, Flask-WTF, SQLite / MySQL, Jinja2, Bootstrap 5, JavaScript,
Chart.js, Google Gemini API, pytest

## Run locally

```bash
python -m venv venv
venv\Scripts\activate          # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt

# copy .env.example to .env and set values, or set environment variables:
#   Windows (PowerShell):  $env:SECRET_KEY="a-long-random-string"
#   macOS/Linux:           export SECRET_KEY="a-long-random-string"

flask --app app create-admin      # asks for name, email and password
flask --app app seed-demo         # optional: adds a sample Python quiz
flask --app app run
```

Open http://127.0.0.1:5000

### Environment variables
| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Signs login sessions. Required in production. |
| `DATABASE_URL` | Optional. Default is SQLite. MySQL example: `mysql+pymysql://user:pass@localhost/zeonskill` (also `pip install PyMySQL`). |
| `GEMINI_API_KEY` | Optional. Enables the AI question generator (free key from Google AI Studio). |
| `GEMINI_MODEL` | Optional. Default `gemini-2.5-flash`. |

## Tests
```bash
python -m pytest -q
```

## Project structure
```
app.py          routes, models, access control, CLI commands
ai.py           Gemini client + strict validation of AI output
templates/      Jinja2 pages (student and admin)
static/         CSS, JavaScript, images
tests/          pytest tests
```

## Security notes
- Anyone who registers is a normal user. Admin accounts are only created with `create-admin`.
- AI output is validated (4 options, exactly one correct answer) and shown to the admin for review before saving.
- Possible next steps: rate limiting on login, email verification, Docker, CI with GitHub Actions.

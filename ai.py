"""AI helper: generates multiple-choice questions with an LLM (Google Gemini REST API).

The API key is read from the GEMINI_API_KEY environment variable and is never
stored in the code or in the repository.
"""
import json
import os

import requests

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-2.5-flash"


class AIError(Exception):
    """Raised when question generation fails (missing key, API error, bad output)."""


def build_prompt(topic: str, level: str, count: int) -> str:
    return (
        f"Create {count} multiple-choice questions to assess a candidate on: {topic}.\n"
        f"Difficulty: {level}.\n"
        "Rules:\n"
        "- Each question has exactly 4 options.\n"
        "- Exactly one option is correct.\n"
        "- Questions must be factual, unambiguous and different from each other.\n"
        "- Add a 1-2 sentence explanation of why the correct answer is right.\n"
        "Return ONLY a JSON array. Each item must look like:\n"
        '{"question": "...", "options": ["...", "...", "...", "..."], '
        '"correct": "A", "explanation": "..."}\n'
        'where "correct" is one of A, B, C or D.'
    )


def parse_questions(raw_text: str) -> list:
    """Turn the model's text into a validated list of question dicts."""
    text = raw_text.strip()
    # Models sometimes wrap JSON in ```json fences.
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIError("The AI returned text that is not valid JSON. Please try again.") from exc

    if isinstance(data, dict):
        data = data.get("questions", [])
    if not isinstance(data, list) or not data:
        raise AIError("The AI returned no questions. Please try again.")

    clean = []
    for item in data:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question", "")).strip()
        options = item.get("options", [])
        correct = str(item.get("correct", "")).strip().upper()[:1]
        if (
            not question
            or not isinstance(options, list)
            or len(options) != 4
            or any(not str(o).strip() for o in options)
            or correct not in ("A", "B", "C", "D")
        ):
            continue  # skip malformed items instead of saving bad data
        clean.append(
            {
                "question": question[:500],
                "options": [str(o).strip()[:200] for o in options],
                "correct": correct,
                "explanation": str(item.get("explanation", "")).strip()[:1000],
            }
        )
    if not clean:
        raise AIError("None of the generated questions were valid. Please try again.")
    return clean


def generate_mcqs(topic: str, level: str = "Intermediate", count: int = 5) -> list:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise AIError("AI is not configured. Set the GEMINI_API_KEY environment variable.")

    topic = (topic or "").strip()
    if not topic:
        raise AIError("Please enter a topic.")
    count = max(1, min(int(count), 10))
    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)

    try:
        resp = requests.post(
            GEMINI_URL.format(model=model),
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": build_prompt(topic, level, count)}]}],
                "generationConfig": {
                    "temperature": 0.7,
                    "responseMimeType": "application/json",
                },
            },
            timeout=45,
        )
    except requests.RequestException as exc:
        raise AIError("Could not reach the AI service. Check your internet connection.") from exc

    if resp.status_code != 200:
        raise AIError(f"The AI service returned an error ({resp.status_code}).")

    try:
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as exc:
        raise AIError("Unexpected response from the AI service.") from exc

    return parse_questions(text)

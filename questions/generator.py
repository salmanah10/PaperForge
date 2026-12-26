import json
import re

from materials.search import retrieve

from . import llm
from .models import Question
from .prompts import SYSTEM, build_prompt

MAX_PER_REQUEST = 5
LETTERS = "ABCD"


class GenerationError(Exception):
    pass


def build_context(chunks):
    limit = llm.max_context_chars()
    parts, used, total = [], [], 0
    for chunk in chunks:
        block = f"[{chunk.material.title} - {chunk.label}]\n{chunk.text}"
        if total + len(block) > limit and parts:
            break
        parts.append(block)
        used.append(f"{chunk.material.title} ({chunk.label})")
        total += len(block)
    return "\n\n".join(parts), used


def parse_json(raw):
    """Parse the model's answer; tolerate code fences around the JSON."""
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("questions", [])
    if not isinstance(data, list):
        raise ValueError("expected a list of questions")
    return data


def clean_item(item, qtype):
    """Return a dict of Question fields, or None if the item is unusable."""
    if not isinstance(item, dict):
        return None
    text = str(item.get("question", "")).strip()
    answer = str(item.get("answer", "")).strip()
    explanation = str(item.get("explanation", "")).strip()
    if not text or not answer:
        return None
    options = []
    if qtype == Question.MCQ:
        raw = item.get("options")
        if not isinstance(raw, list) or len(raw) != 4:
            return None
        options = [re.sub(r"^[A-Da-d][\).:]\s+", "", str(o).strip()) for o in raw]
        if not all(options) or len(set(o.lower() for o in options)) != 4:
            return None
        letter = answer[:1].upper()
        if letter not in LETTERS or (len(answer) > 1 and not re.match(r"^[A-Da-d][\).:\s]", answer)):
            return None
        answer = letter
    return {"text": text, "options": options, "answer": answer, "explanation": explanation}


def ask_for_items(prompt, complete):
    """Ask the AI and return the parsed list; retry once if the answer is not valid JSON."""
    for _ in range(2):
        raw = complete(prompt, system=SYSTEM)
        try:
            return parse_json(raw)
        except (ValueError, json.JSONDecodeError):
            continue
    return None


def generate_questions(topic, qtype, difficulty, count, complete=None):
    """Ask the AI for questions about a topic and save the valid ones.

    If the AI returns fewer questions than requested, one more request asks
    for the missing ones. Returns (saved_questions, skipped_count).
    Raises GenerationError or llm.LLMError with a message for the teacher.
    """
    complete = complete or llm.complete
    count = max(1, min(int(count), MAX_PER_REQUEST))

    chunks = retrieve(topic)
    if not chunks:
        raise GenerationError(
            "No material found for this topic. Upload slides or notes for the course first."
        )
    context, used = build_context(chunks)

    saved, skipped, seen = [], 0, set()
    for round_number in range(2):  # the second round only tops up missing questions
        need = count - len(saved)
        if need <= 0:
            break
        prompt = build_prompt(topic.title, qtype, difficulty, need, context,
                              avoid=[q.text for q in saved])
        items = ask_for_items(prompt, complete)
        if items is None:
            if round_number == 0:
                raise GenerationError("The AI answer could not be understood. Please try again.")
            break
        for item in items[:need]:
            fields = clean_item(item, qtype)
            key = fields["text"].lower() if fields else None
            if not fields or key in seen:
                skipped += 1
                continue
            seen.add(key)
            saved.append(
                Question.objects.create(
                    course=topic.course,
                    topic=topic,
                    qtype=qtype,
                    difficulty=difficulty,
                    marks=Question.DEFAULT_MARKS[qtype],
                    source=", ".join(used[:3])[:300],
                    **fields,
                )
            )
    if not saved:
        raise GenerationError("The AI did not return any usable questions. Please try again.")
    return saved, skipped

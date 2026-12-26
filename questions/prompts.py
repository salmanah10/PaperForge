SYSTEM = (
    "You are an experienced university exam setter. You write clear, correct exam "
    "questions using ONLY the study material you are given. You never use outside facts."
)

DIFFICULTY_RULES = {
    "easy": "EASY: recall of definitions, facts and terms that are stated directly in the material.",
    "medium": "MEDIUM: apply a concept to a simple case, compare two ideas, or explain why.",
    "hard": "HARD: analysis, multi-step reasoning, or evaluating and designing a solution.",
}

TYPE_RULES = {
    "mcq": (
        "Multiple-choice questions. Each item: "
        '{"question": str, "options": [4 strings without letters], '
        '"answer": "A"|"B"|"C"|"D", "explanation": str}. '
        "Exactly one option is correct and the wrong options are plausible."
    ),
    "short": (
        "Short-answer questions answerable in 2 to 4 sentences. Each item: "
        '{"question": str, "answer": str (a model answer), "explanation": str}.'
    ),
    "theory": (
        "Long theory questions that need a detailed answer. Each item: "
        '{"question": str, "answer": str (the key points a good answer contains), "explanation": str}.'
    ),
    "numerical": (
        "Numerical or worked-problem questions with a single final result. Each item: "
        '{"question": str (give all numbers needed), "answer": str (final result with unit), '
        '"explanation": str (step-by-step solution)}.'
    ),
}


def build_prompt(topic_title, qtype, difficulty, count, context, avoid=None):
    avoid_text = ""
    if avoid:
        avoid_text = "\nDo NOT repeat or rephrase these questions that already exist:\n" + "\n".join(
            f"- {text}" for text in avoid
        ) + "\n"
    return f"""Write exactly {count} different {qtype} question(s) on the topic "{topic_title}".

Difficulty: {DIFFICULTY_RULES[difficulty]}

Format: {TYPE_RULES[qtype]}

Rules:
- Use ONLY the study material below. Never add facts that are not in it.
- Write exactly {count} question(s). If the material is short, ask about different details,
  examples or aspects of the same content so every question is different.
- Every question must be answerable from the material.
- Return ONLY valid JSON in this shape: {{"questions": [ ...items... ]}}
{avoid_text}
STUDY MATERIAL:
{context}
"""

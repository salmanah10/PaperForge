import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from courses.models import Course, Topic
from materials.chunking import rebuild_chunks
from materials.models import Material

from .generator import GenerationError, clean_item, generate_questions, parse_json
from .models import Question

User = get_user_model()

GOOD_MCQ = {
    "question": "Which structure uses LIFO order?",
    "options": ["Queue", "Stack", "Tree", "Graph"],
    "answer": "B",
    "explanation": "A stack removes the newest item first.",
}


class ParsingTests(TestCase):
    def test_plain_and_fenced_json(self):
        self.assertEqual(len(parse_json('{"questions": [{"a": 1}]}')), 1)
        self.assertEqual(len(parse_json('```json\n{"questions": [{"a": 1}, {"a": 2}]}\n```')), 2)
        self.assertEqual(len(parse_json('[{"a": 1}]')), 1)

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_json("sorry, I cannot help")

    def test_mcq_validation(self):
        self.assertIsNotNone(clean_item(GOOD_MCQ, "mcq"))
        self.assertIsNone(clean_item({**GOOD_MCQ, "options": ["a", "b"]}, "mcq"))
        self.assertIsNone(clean_item({**GOOD_MCQ, "answer": "E"}, "mcq"))
        self.assertIsNone(clean_item({**GOOD_MCQ, "options": ["x", "x", "y", "z"]}, "mcq"))
        item = clean_item({**GOOD_MCQ, "options": ["A) Queue", "B) Stack", "C) Tree", "D) Graph"], "answer": "b"}, "mcq")
        self.assertEqual(item["options"][1], "Stack")
        self.assertEqual(item["answer"], "B")

    def test_other_types_need_answer(self):
        self.assertIsNotNone(clean_item({"question": "Explain X", "answer": "Y"}, "short"))
        self.assertIsNone(clean_item({"question": "Explain X"}, "short"))


class GenerationTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=self.teacher, name="DS")
        self.topic = Topic.objects.create(course=self.course, title="Stacks", weightage=100)
        m = Material.objects.create(
            course=self.course, topic=self.topic, title="Stacks slides", file="materials/x.pdf",
            file_type="pdf", status=Material.DONE,
            extracted_text="[Slide 1]\n" + "A stack is a LIFO structure. Push adds an item, pop removes the newest item. " * 5,
        )
        rebuild_chunks(m)

    def fake(self, payload):
        calls = []

        def complete(prompt, system=None):
            calls.append(prompt)
            return payload if isinstance(payload, str) else json.dumps(payload)

        complete.calls = calls
        return complete

    def test_saves_valid_questions_with_source(self):
        complete = self.fake({"questions": [GOOD_MCQ]})
        saved, skipped = generate_questions(self.topic, "mcq", "easy", 1, complete=complete)
        self.assertEqual((len(saved), skipped), (1, 0))
        q = Question.objects.get()
        self.assertEqual((q.qtype, q.difficulty, q.marks, q.answer), ("mcq", "easy", 1, "B"))
        self.assertIn("Stacks slides", q.source)
        self.assertIn("LIFO", complete.calls[0])  # the slide text reached the prompt
        self.assertIn("EASY", complete.calls[0])

    def test_invalid_and_duplicate_items_are_skipped(self):
        payload = {"questions": [GOOD_MCQ, GOOD_MCQ, {"question": "no options", "answer": "A"}]}
        saved, skipped = generate_questions(self.topic, "mcq", "medium", 5, complete=self.fake(payload))
        self.assertEqual(len(saved), 1)
        self.assertGreaterEqual(skipped, 2)  # invalid and duplicate items are skipped

    def test_retry_after_bad_json(self):
        answers = iter(["not json at all", json.dumps({"questions": [GOOD_MCQ]})])
        complete = lambda prompt, system=None: next(answers)
        saved, _ = generate_questions(self.topic, "mcq", "easy", 1, complete=complete)
        self.assertEqual(len(saved), 1)

    def test_nothing_usable_raises(self):
        with self.assertRaises(GenerationError):
            generate_questions(self.topic, "mcq", "easy", 2, complete=self.fake({"questions": []}))

    def test_topic_without_material(self):
        empty = Topic.objects.create(course=Course.objects.create(teacher=self.teacher, name="Empty"), title="T", weightage=10)
        with self.assertRaises(GenerationError):
            generate_questions(empty, "mcq", "easy", 1, complete=self.fake({"questions": [GOOD_MCQ]}))


class ViewTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.other = User.objects.create_user("o@x.com", "o@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=self.teacher, name="DS")
        self.q = Question.objects.create(
            course=self.course, qtype="short", difficulty="easy", text="What is a stack?", answer="LIFO", marks=2
        )

    def test_pages_need_login_and_ownership(self):
        url = f"/questions/course/{self.course.pk}/"
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(f"/questions/{self.q.pk}/edit/").status_code, 404)
        self.assertEqual(self.client.post(f"/questions/{self.q.pk}/delete/").status_code, 404)

    def test_list_edit_delete(self):
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(f"/questions/course/{self.course.pk}/"), "What is a stack?")
        r = self.client.post(f"/questions/{self.q.pk}/edit/", {
            "text": "Define a stack.", "answer": "Last in, first out", "explanation": "", "difficulty": "medium", "marks": 3,
        })
        self.assertEqual(r.status_code, 302)
        self.q.refresh_from_db()
        self.assertEqual((self.q.text, self.q.marks, self.q.difficulty), ("Define a stack.", 3, "medium"))
        self.client.post(f"/questions/{self.q.pk}/delete/")
        self.assertEqual(Question.objects.count(), 0)

    def test_generate_page_shows_missing_key_message(self):
        import os
        from unittest import mock

        topic = Topic.objects.create(course=self.course, title="Stacks", weightage=100)
        m = Material.objects.create(course=self.course, topic=topic, title="S", file="materials/x.pdf",
                                    file_type="pdf", status=Material.DONE, extracted_text="[Slide 1]\n" + "stack word " * 30)
        rebuild_chunks(m)
        self.client.force_login(self.teacher)
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDER"):
                os.environ.pop(name, None)
            with mock.patch("questions.llm._load_env"):
                r = self.client.post(f"/questions/generate/{self.course.pk}/",
                                     {"topic": topic.pk, "qtype": "mcq", "difficulty": "easy", "count": 1})
        self.assertContains(r, "No API key found")


class ProviderTests(TestCase):
    def setUp(self):
        import os
        from unittest import mock

        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDER", "CLAUDE_MODEL"):
            os.environ.pop(name, None)
        self.addCleanup(self.env.stop)
        patcher = mock.patch("questions.llm._load_env")
        patcher.start()
        self.addCleanup(patcher.stop)
        sleeper = mock.patch("time.sleep")
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)

    def test_provider_choice(self):
        import os
        from . import llm

        self.assertEqual(llm.provider(), "gemini")
        os.environ["ANTHROPIC_API_KEY"] = "k"
        self.assertEqual(llm.provider(), "claude")
        self.assertEqual(llm.model_name(), "claude-haiku-5-5")
        os.environ["LLM_PROVIDER"] = "gemini"
        self.assertEqual(llm.provider(), "gemini")

    def _client(self, behaviour):
        calls = []

        class Block:
            type = "text"

            def __init__(self, text):
                self.text = text

        class Messages:
            def create(self, **kwargs):
                calls.append(kwargs)
                result = behaviour(len(calls))
                if isinstance(result, Exception):
                    raise result
                return type("R", (), {"content": [Block(result)]})()

        class Client:
            def __init__(self, api_key):
                self.messages = Messages()

        return Client, calls

    def test_claude_request_and_answer(self):
        import os
        from unittest import mock

        from . import llm

        os.environ["ANTHROPIC_API_KEY"] = "k"
        Client, calls = self._client(lambda n: '{"questions": []}')
        with mock.patch("anthropic.Anthropic", Client):
            self.assertEqual(llm.complete("hello", system="be brief"), '{"questions": []}')
        self.assertEqual(calls[0]["model"], "claude-haiku-5-5")
        self.assertEqual(calls[0]["system"], "be brief")
        self.assertEqual(calls[0]["messages"][0]["content"], "hello")

    def test_claude_retries_when_overloaded_then_succeeds(self):
        import os
        from unittest import mock

        from . import llm

        os.environ["ANTHROPIC_API_KEY"] = "k"
        Client, calls = self._client(lambda n: Exception("529 overloaded_error") if n < 3 else "ok")
        with mock.patch("anthropic.Anthropic", Client):
            self.assertEqual(llm.complete("x"), "ok")
        self.assertEqual(len(calls), 3)

    def test_claude_friendly_errors(self):
        import os
        from unittest import mock

        from . import llm

        os.environ["ANTHROPIC_API_KEY"] = "k"
        cases = {
            "BadRequestError: Your credit balance is too low to access the API": "no credit",
            "AuthenticationError: invalid x-api-key": "key was rejected",
            "RateLimitError: 429 rate_limit_error": "usage limit",
            "NotFoundError: model: nope": "was not found",
        }
        for message, expected in cases.items():
            Client, _ = self._client(lambda n, m=message: Exception(m))
            with mock.patch("anthropic.Anthropic", Client):
                with self.assertRaises(llm.LLMError) as ctx:
                    llm.complete("x")
            self.assertIn(expected, str(ctx.exception).lower())

    def test_missing_claude_key(self):
        import os

        from . import llm

        os.environ["LLM_PROVIDER"] = "claude"
        with self.assertRaises(llm.LLMError) as ctx:
            llm.complete("x")
        self.assertIn("ANTHROPIC_API_KEY", str(ctx.exception))

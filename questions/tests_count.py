import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from courses.models import Course, Topic
from materials.chunking import rebuild_chunks
from materials.models import Material

from .forms import COUNT_CHOICES
from .generator import MAX_PER_REQUEST, generate_questions
from .models import Question

User = get_user_model()


def mcq(n):
    return {
        "question": f"Question number {n} about stacks?",
        "options": [f"a{n}", f"b{n}", f"c{n}", f"d{n}"],
        "answer": "A",
        "explanation": "x",
    }


class CountTests(TestCase):
    def setUp(self):
        teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=teacher, name="DS")
        self.topic = Topic.objects.create(course=self.course, title="Stacks", weightage=100)
        m = Material.objects.create(
            course=self.course, topic=self.topic, title="S", file="materials/x.pdf", file_type="pdf",
            status=Material.DONE, extracted_text="[Slide 1]\n" + "A stack is a LIFO structure. " * 20,
        )
        rebuild_chunks(m)

    def test_choices_stop_at_five(self):
        self.assertEqual([c[0] for c in COUNT_CHOICES], [1, 2, 3, 4, 5])
        self.assertEqual(MAX_PER_REQUEST, 5)

    def test_asking_for_ten_is_capped_at_five(self):
        prompts = []

        def complete(prompt, system=None):
            prompts.append(prompt)
            return json.dumps({"questions": [mcq(i) for i in range(10)]})

        saved, _ = generate_questions(self.topic, "mcq", "easy", 10, complete=complete)
        self.assertEqual(len(saved), 5)
        self.assertIn("exactly 5", prompts[0])

    def test_missing_questions_are_topped_up_once(self):
        prompts = []
        answers = iter([{"questions": [mcq(1), mcq(2), mcq(3)]}, {"questions": [mcq(4), mcq(5)]}])

        def complete(prompt, system=None):
            prompts.append(prompt)
            return json.dumps(next(answers))

        saved, _ = generate_questions(self.topic, "mcq", "medium", 5, complete=complete)
        self.assertEqual(len(saved), 5)
        self.assertEqual(len(prompts), 2)
        self.assertIn("exactly 2", prompts[1])
        self.assertIn("Question number 1 about stacks?", prompts[1])  # told not to repeat

    def test_only_one_top_up_round(self):
        calls = []

        def complete(prompt, system=None):
            calls.append(1)
            return json.dumps({"questions": [mcq(1)]})

        saved, _ = generate_questions(self.topic, "mcq", "easy", 5, complete=complete)
        self.assertEqual(len(calls), 2)
        self.assertEqual(Question.objects.count(), len(saved))

    def test_bad_top_up_keeps_first_results(self):
        answers = iter([json.dumps({"questions": [mcq(1), mcq(2)]}), "not json", "still not json"])
        saved, _ = generate_questions(self.topic, "mcq", "easy", 4, complete=lambda p, system=None: next(answers))
        self.assertEqual(len(saved), 2)

    def test_prompt_no_longer_allows_fewer(self):
        from .prompts import build_prompt

        self.assertNotIn("write fewer", build_prompt("T", "mcq", "easy", 3, "ctx").lower())

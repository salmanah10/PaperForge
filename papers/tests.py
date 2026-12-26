import random

from django.contrib.auth import get_user_model
from django.test import TestCase

from courses.models import Course, Topic
from questions.models import Question

from .assembly import assemble, largest_remainder, swap_candidate
from .forms import BlueprintForm
from .models import Paper, PaperQuestion

User = get_user_model()

BLUEPRINT = {
    "title": "Mid-Term", "institute": "UET Lahore", "duration_minutes": 60, "instructions": "Attempt all.",
    "mcq_count": 6, "short_count": 2, "theory_count": 1, "numerical_count": 1,
    "mcq_marks": 1, "short_marks": 2, "theory_marks": 5, "numerical_marks": 5,
    "easy_pct": 30, "medium_pct": 50, "hard_pct": 20,
}


def make_bank(course):
    topics = [
        Topic.objects.create(course=course, title="Arrays", weightage=50),
        Topic.objects.create(course=course, title="Lists", weightage=30),
        Topic.objects.create(course=course, title="Trees", weightage=20),
    ]
    n = 0
    for qtype, amount in (("mcq", 18), ("short", 6), ("theory", 4), ("numerical", 3)):
        for i in range(amount):
            n += 1
            Question.objects.create(
                course=course, topic=topics[i % 3], qtype=qtype,
                difficulty=("easy", "medium", "hard")[(i // 3) % 3],
                text=f"{qtype} question {n}?", answer="B" if qtype == "mcq" else "model answer",
                options=["a", "b", "c", "d"] if qtype == "mcq" else [], marks=1,
            )
    return topics


class AssemblyTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=self.teacher, name="DS", code="CS1")
        self.topics = make_bank(self.course)
        self.split = {"easy": 30, "medium": 50, "hard": 20}

    def test_largest_remainder_sums_exactly(self):
        for total in range(0, 12):
            result = largest_remainder(total, {"a": 30, "b": 50, "c": 20})
            self.assertEqual(sum(result.values()), total)
        self.assertEqual(largest_remainder(10, {"a": 30, "b": 50, "c": 20}), {"a": 3, "b": 5, "c": 2})
        self.assertEqual(largest_remainder(5, {"a": 0, "b": 0}), {"a": 3, "b": 2})  # zero weights: equal split

    def test_counts_are_met_and_questions_are_unique(self):
        selected, shortages = assemble(self.course, {"mcq": 10, "short": 4}, self.split, seed=1)
        self.assertEqual(shortages, [])
        self.assertEqual((len(selected["mcq"]), len(selected["short"])), (10, 4))
        ids = [q.id for qs in selected.values() for q in qs]
        self.assertEqual(len(ids), len(set(ids)))

    def test_difficulty_split_is_followed(self):
        selected, _ = assemble(self.course, {"mcq": 10}, self.split, seed=3)
        counts = {d: sum(1 for q in selected["mcq"] if q.difficulty == d) for d in ("easy", "medium", "hard")}
        self.assertEqual(counts, {"easy": 3, "medium": 5, "hard": 2})

    def test_topics_follow_weightage(self):
        selected, _ = assemble(self.course, {"mcq": 10}, self.split, seed=5)
        by_topic = {}
        for q in selected["mcq"]:
            by_topic[q.topic.title] = by_topic.get(q.topic.title, 0) + 1
        self.assertEqual(by_topic, {"Arrays": 5, "Lists": 3, "Trees": 2})

    def test_shortage_is_reported(self):
        selected, shortages = assemble(self.course, {"numerical": 8}, self.split, seed=1)
        self.assertEqual(shortages, [("numerical", 8, 3)])
        self.assertEqual(len(selected["numerical"]), 3)

    def test_swap_candidate_prefers_same_difficulty_and_unused(self):
        paper = Paper.objects.create(course=self.course)
        q = Question.objects.filter(qtype="mcq", difficulty="easy").first()
        item = PaperQuestion.objects.create(paper=paper, question=q, marks=1)
        other = swap_candidate(item, random.Random(1))
        self.assertNotEqual(other.id, q.id)
        self.assertEqual((other.qtype, other.difficulty), ("mcq", "easy"))

    def test_difficulty_has_priority_when_both_cannot_be_met(self):
        # a bank where every topic has only one difficulty: both targets cannot hold together
        course = Course.objects.create(teacher=self.teacher, name="Skewed")
        topics = [Topic.objects.create(course=course, title=n, weightage=w) for n, w in (("A", 50), ("B", 30), ("C", 20))]
        for i in range(18):
            Question.objects.create(course=course, topic=topics[i % 3], qtype="mcq", difficulty=("easy", "medium", "hard")[i % 3],
                                    text=f"q{i}?", answer="A", options=["a", "b", "c", "d"])
        selected, _ = assemble(course, {"mcq": 10}, self.split, seed=2)
        diff = {d: sum(1 for q in selected["mcq"] if q.difficulty == d) for d in ("easy", "medium", "hard")}
        self.assertEqual(len(selected["mcq"]), 10)
        self.assertEqual(len({q.id for q in selected["mcq"]}), 10)
        self.assertEqual(diff, {"easy": 3, "medium": 5, "hard": 2})

    def test_questions_are_ordered_easy_to_hard(self):
        selected, _ = assemble(self.course, {"mcq": 10}, self.split, seed=4)
        order = [("easy", "medium", "hard").index(q.difficulty) for q in selected["mcq"]]
        self.assertEqual(order, sorted(order))

    def test_no_swap_when_every_question_of_the_type_is_used(self):
        paper = Paper.objects.create(course=self.course)
        items = [PaperQuestion.objects.create(paper=paper, question=q, marks=1)
                 for q in Question.objects.filter(qtype="numerical")]
        self.assertIsNone(swap_candidate(items[0]))

    def test_split_and_topics_hold_for_many_random_seeds(self):
        for seed in range(25):
            selected, _ = assemble(self.course, {"mcq": 10}, self.split, seed=seed)
            diff = {d: sum(1 for q in selected["mcq"] if q.difficulty == d) for d in ("easy", "medium", "hard")}
            self.assertEqual(diff, {"easy": 3, "medium": 5, "hard": 2}, seed)
            topics = {}
            for q in selected["mcq"]:
                topics[q.topic.title] = topics.get(q.topic.title, 0) + 1
            self.assertEqual(topics, {"Arrays": 5, "Lists": 3, "Trees": 2}, seed)


class FormTests(TestCase):
    def valid(self, **changes):
        return BlueprintForm({**BLUEPRINT, **changes})

    def test_valid_and_total(self):
        form = self.valid()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.computed_total(), 6 + 4 + 5 + 5)

    def test_split_must_be_100(self):
        form = self.valid(hard_pct=30)
        self.assertFalse(form.is_valid())
        self.assertIn("add up to 100", str(form.errors))

    def test_total_marks_check(self):
        self.assertTrue(self.valid(total_marks=20).is_valid())
        form = self.valid(total_marks=50)
        self.assertFalse(form.is_valid())
        self.assertIn("add up to 20", str(form.errors))

    def test_needs_at_least_one_question(self):
        form = self.valid(mcq_count=0, short_count=0, theory_count=0, numerical_count=0)
        self.assertFalse(form.is_valid())


class ViewTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("t@x.com", "t@x.com", "pw12345678")
        self.other = User.objects.create_user("o@x.com", "o@x.com", "pw12345678")
        self.course = Course.objects.create(teacher=self.teacher, name="DS", code="CS1")
        make_bank(self.course)
        self.client.force_login(self.teacher)

    def create(self, **changes):
        return self.client.post(f"/papers/create/{self.course.pk}/", {**BLUEPRINT, **changes})

    def test_create_paper_end_to_end(self):
        r = self.create()
        self.assertEqual(r.status_code, 302)
        paper = Paper.objects.get()
        self.assertEqual(paper.items.count(), 10)
        self.assertEqual(paper.total_marks, 20)
        page = self.client.get(r["Location"])
        self.assertContains(page, "UET Lahore")
        self.assertContains(page, "Section A: Multiple Choice Questions")
        self.assertContains(page, "6 × 1 = 6 marks")
        self.assertContains(page, "Total marks: 20")
        self.assertNotContains(page, "Answer:")
        self.assertContains(self.client.get(r["Location"] + "?key=1"), "Answer:")

    def test_numbering_is_continuous(self):
        self.create()
        page = self.client.get(f"/papers/{Paper.objects.get().pk}/")
        for n in (1, 6, 7, 10):
            self.assertContains(page, f"Q{n}.")
        self.assertNotContains(page, "Q11.")

    def test_shortage_blocks_unless_partial_is_allowed(self):
        r = self.create(numerical_count=9)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "only 3 exist")
        self.assertEqual(Paper.objects.count(), 0)
        r = self.create(numerical_count=9, allow_partial="on")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Paper.objects.get().items.filter(question__qtype="numerical").count(), 3)

    def test_empty_bank_message(self):
        empty = Course.objects.create(teacher=self.teacher, name="Empty")
        page = self.client.get(f"/papers/create/{empty.pk}/")
        self.assertContains(page, "question bank is empty")

    def test_swap_remove_delete(self):
        self.create()
        paper = Paper.objects.get()
        item = paper.items.first()
        old = item.question_id
        self.assertEqual(self.client.post(f"/papers/item/{item.pk}/swap/").status_code, 302)
        item.refresh_from_db()
        self.assertNotEqual(item.question_id, old)
        self.client.post(f"/papers/item/{item.pk}/remove/")
        self.assertEqual(paper.items.count(), 9)
        self.client.post(f"/papers/{paper.pk}/delete/")
        self.assertEqual(Paper.objects.count(), 0)
        self.assertEqual(Question.objects.filter(qtype="mcq").count(), 18)  # the bank is untouched

    def test_settings_and_list(self):
        self.create()
        paper = Paper.objects.get()
        r = self.client.post(f"/papers/{paper.pk}/settings/", {
            "title": "Final", "institute": "FAST", "duration_minutes": 90, "instructions": "Read carefully."})
        self.assertEqual(r.status_code, 302)
        paper.refresh_from_db()
        self.assertEqual((paper.title, paper.duration_minutes), ("Final", 90))
        self.assertContains(self.client.get(f"/papers/course/{self.course.pk}/"), "Final")

    def test_privacy(self):
        self.create()
        paper = Paper.objects.get()
        item = paper.items.first()
        self.client.force_login(self.other)
        for url in (f"/papers/{paper.pk}/", f"/papers/{paper.pk}/settings/", f"/papers/create/{self.course.pk}/",
                    f"/papers/course/{self.course.pk}/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for url in (f"/papers/item/{item.pk}/swap/", f"/papers/item/{item.pk}/remove/", f"/papers/{paper.pk}/delete/"):
            self.assertEqual(self.client.post(url).status_code, 404, url)
        self.client.logout()
        self.assertEqual(self.client.get(f"/papers/{paper.pk}/").status_code, 302)

    def test_deleting_a_question_removes_it_from_papers(self):
        self.create()
        paper = Paper.objects.get()
        paper.items.first().question.delete()
        self.assertEqual(paper.items.count(), 9)

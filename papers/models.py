from django.db import models

from courses.models import Course
from questions.models import Question

SECTION_ORDER = [Question.MCQ, Question.SHORT, Question.THEORY, Question.NUMERICAL]
SECTION_TITLES = {
    Question.MCQ: "Multiple Choice Questions",
    Question.SHORT: "Short Questions",
    Question.THEORY: "Theory Questions",
    Question.NUMERICAL: "Numerical Problems",
}


class Paper(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="papers")
    title = models.CharField(max_length=200, default="Mid-Term Examination")
    institute = models.CharField(max_length=200, blank=True)
    duration_minutes = models.PositiveSmallIntegerField(default=60)
    instructions = models.TextField(default="Attempt all questions.", blank=True)
    blueprint = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.course.name} - {self.title}"

    @property
    def total_marks(self):
        return sum(item.marks for item in self.items.all())

    def sections(self):
        """Items grouped into numbered sections, in the usual paper order."""
        items = list(self.items.select_related("question", "question__topic"))
        sections, number = [], 1
        for letter, qtype in zip("ABCD", SECTION_ORDER):
            chosen = sorted((i for i in items if i.question.qtype == qtype), key=lambda i: i.position)
            if not chosen:
                continue
            numbered = []
            for item in chosen:
                numbered.append((number, item))
                number += 1
            marks = {i.marks for i in chosen}
            sections.append(
                {
                    "letter": letter,
                    "type": qtype,
                    "title": SECTION_TITLES[qtype],
                    "items": numbered,
                    "count": len(chosen),
                    "total": sum(i.marks for i in chosen),
                    "each": marks.pop() if len(marks) == 1 else None,
                }
            )
        return sections


class PaperQuestion(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="items")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="paper_items")
    position = models.PositiveIntegerField(default=0)
    marks = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return f"{self.paper} #{self.position}"

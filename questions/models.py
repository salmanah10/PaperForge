from django.db import models

from courses.models import Course, Topic


class Question(models.Model):
    MCQ, SHORT, THEORY, NUMERICAL = "mcq", "short", "theory", "numerical"
    TYPE_CHOICES = [
        (MCQ, "MCQ"),
        (SHORT, "Short question"),
        (THEORY, "Theory question"),
        (NUMERICAL, "Numerical"),
    ]
    DEFAULT_MARKS = {MCQ: 1, SHORT: 2, THEORY: 5, NUMERICAL: 5}

    EASY, MEDIUM, HARD = "easy", "medium", "hard"
    DIFFICULTY_CHOICES = [(EASY, "Easy"), (MEDIUM, "Medium"), (HARD, "Hard")]

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="questions")
    topic = models.ForeignKey(
        Topic, on_delete=models.SET_NULL, null=True, blank=True, related_name="questions"
    )
    qtype = models.CharField("Type", max_length=10, choices=TYPE_CHOICES)
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES)
    text = models.TextField("Question")
    options = models.JSONField(default=list, blank=True)
    answer = models.TextField(blank=True)
    explanation = models.TextField(blank=True)
    marks = models.PositiveSmallIntegerField(default=1)
    source = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["topic__title", "qtype", "id"]

    def __str__(self):
        return self.text[:60]

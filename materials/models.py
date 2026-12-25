from django.db import models

from courses.models import Course, Topic


class Material(models.Model):
    PDF, PPTX, DOCX = "pdf", "pptx", "docx"
    TYPE_CHOICES = [(PDF, "PDF"), (PPTX, "PowerPoint"), (DOCX, "Word")]

    PENDING, DONE, FAILED = "pending", "done", "failed"
    STATUS_CHOICES = [(PENDING, "Pending"), (DONE, "Text extracted"), (FAILED, "Failed")]

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="materials")
    topic = models.ForeignKey(
        Topic, on_delete=models.SET_NULL, null=True, blank=True, related_name="materials"
    )
    title = models.CharField(max_length=200, blank=True)
    file = models.FileField(upload_to="materials/%Y/%m/")
    file_type = models.CharField(max_length=5, choices=TYPE_CHOICES)
    extracted_text = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    error_message = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.title or self.file.name


class Chunk(models.Model):
    """A small piece of a material's text (one slide, one page section...).

    The AI will later receive only the chunks that match a topic,
    instead of the whole file. This is the "retrieval" part of RAG.
    """

    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="chunks")
    position = models.PositiveIntegerField(default=0)
    label = models.CharField(max_length=100)
    text = models.TextField()

    class Meta:
        ordering = ["material", "position"]

    def __str__(self):
        return f"{self.material} - {self.label}"

    @property
    def word_count(self):
        return len(self.text.split())

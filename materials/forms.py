import os

from django import forms

from .models import Material

ALLOWED = {".pdf": "pdf", ".pptx": "pptx", ".docx": "docx"}
MAX_MB = 20


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ["title", "topic", "file"]

    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        # a teacher can only attach the file to a topic of this course
        self.fields["topic"].queryset = course.topics.all()
        self.fields["topic"].required = False
        self.fields["topic"].empty_label = "No specific topic"
        self.fields["title"].required = False
        self.fields["title"].help_text = "Optional. The file name is used if left empty."

    def clean_file(self):
        f = self.cleaned_data["file"]
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED:
            raise forms.ValidationError("Only PDF, PPTX and DOCX files are allowed.")
        if f.size > MAX_MB * 1024 * 1024:
            raise forms.ValidationError(f"File is too large (maximum {MAX_MB} MB).")
        return f

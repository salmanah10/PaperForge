from django import forms

from .models import Question

COUNT_CHOICES = [(n, str(n)) for n in (1, 2, 3, 4, 5)]


class GenerateForm(forms.Form):
    topic = forms.ModelChoiceField(queryset=None)
    qtype = forms.ChoiceField(label="Question type", choices=Question.TYPE_CHOICES)
    difficulty = forms.ChoiceField(choices=Question.DIFFICULTY_CHOICES, initial=Question.MEDIUM)
    count = forms.TypedChoiceField(
        label="How many", choices=COUNT_CHOICES, coerce=int, initial=3
    )

    def __init__(self, *args, course, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["topic"].queryset = course.topics.all()
        self.fields["topic"].empty_label = "Choose a topic"


class QuestionForm(forms.ModelForm):
    options_text = forms.CharField(
        label="Options (one per line, MCQ only)", required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    class Meta:
        model = Question
        fields = ["text", "difficulty", "marks", "answer", "explanation"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3}),
            "answer": forms.Textarea(attrs={"rows": 3}),
            "explanation": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["options_text"].initial = "\n".join(self.instance.options or [])
        self.order_fields(["text", "options_text", "answer", "explanation", "difficulty", "marks"])

    def clean(self):
        data = super().clean()
        lines = [l.strip() for l in (data.get("options_text") or "").splitlines() if l.strip()]
        if self.instance.qtype == Question.MCQ:
            if len(lines) != 4:
                self.add_error("options_text", "An MCQ needs exactly 4 options, one per line.")
            if (data.get("answer") or "").strip().upper()[:1] not in "ABCD" or not data.get("answer"):
                self.add_error("answer", "For an MCQ the answer must be A, B, C or D.")
        self._options = lines if self.instance.qtype == Question.MCQ else []
        return data

    def save(self, commit=True):
        question = super().save(commit=False)
        question.options = self._options
        if question.qtype == Question.MCQ:
            question.answer = question.answer.strip().upper()[:1]
        if commit:
            question.save()
        return question

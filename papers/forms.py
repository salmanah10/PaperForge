from django import forms

from questions.models import Question

from .models import Paper


class BlueprintForm(forms.Form):
    title = forms.CharField(max_length=200, initial="Mid-Term Examination")
    institute = forms.CharField(max_length=200, required=False, help_text="Shown at the top of the paper (optional).")
    duration_minutes = forms.IntegerField(label="Time allowed (minutes)", min_value=5, max_value=480, initial=60)
    instructions = forms.CharField(
        required=False, initial="Attempt all questions.", widget=forms.Textarea(attrs={"rows": 2})
    )

    mcq_count = forms.IntegerField(label="MCQs", min_value=0, max_value=50, initial=5)
    short_count = forms.IntegerField(label="Short questions", min_value=0, max_value=50, initial=3)
    theory_count = forms.IntegerField(label="Theory questions", min_value=0, max_value=50, initial=2)
    numerical_count = forms.IntegerField(label="Numericals", min_value=0, max_value=50, initial=1)

    mcq_marks = forms.IntegerField(label="Marks per MCQ", min_value=1, max_value=50, initial=1)
    short_marks = forms.IntegerField(label="Marks per short question", min_value=1, max_value=50, initial=2)
    theory_marks = forms.IntegerField(label="Marks per theory question", min_value=1, max_value=50, initial=5)
    numerical_marks = forms.IntegerField(label="Marks per numerical", min_value=1, max_value=50, initial=5)

    easy_pct = forms.IntegerField(label="Easy %", min_value=0, max_value=100, initial=30)
    medium_pct = forms.IntegerField(label="Medium %", min_value=0, max_value=100, initial=50)
    hard_pct = forms.IntegerField(label="Hard %", min_value=0, max_value=100, initial=20)

    total_marks = forms.IntegerField(
        label="Total marks (optional check)", required=False, min_value=1,
        help_text="If you fill this in, the form checks that the marks add up to it.",
    )
    allow_partial = forms.BooleanField(
        label="Create the paper even if there are not enough questions", required=False
    )

    TYPES = [Question.MCQ, Question.SHORT, Question.THEORY, Question.NUMERICAL]

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data["easy_pct"] + data["medium_pct"] + data["hard_pct"] != 100:
            raise forms.ValidationError("The easy, medium and hard percentages must add up to 100.")
        counts = self.counts()
        if sum(counts.values()) == 0:
            raise forms.ValidationError("Choose at least one question.")
        total = self.computed_total()
        if data.get("total_marks") and data["total_marks"] != total:
            raise forms.ValidationError(
                f"The marks add up to {total}, not {data['total_marks']}. "
                "Change the number of questions or the marks per question."
            )
        return data

    def counts(self):
        return {t: self.cleaned_data[f"{t}_count"] for t in self.TYPES}

    def marks(self):
        return {t: self.cleaned_data[f"{t}_marks"] for t in self.TYPES}

    def split(self):
        d = self.cleaned_data
        return {Question.EASY: d["easy_pct"], Question.MEDIUM: d["medium_pct"], Question.HARD: d["hard_pct"]}

    def computed_total(self):
        counts, marks = self.counts(), self.marks()
        return sum(counts[t] * marks[t] for t in self.TYPES)


class PaperSettingsForm(forms.ModelForm):
    class Meta:
        model = Paper
        fields = ["title", "institute", "duration_minutes", "instructions"]
        widgets = {"instructions": forms.Textarea(attrs={"rows": 3})}

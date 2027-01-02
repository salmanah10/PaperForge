from django.contrib import messages
from django.http import Http404, HttpResponse
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from courses.models import Course
from questions.models import Question

from .assembly import assemble, swap_candidate
from . import export
from .forms import BlueprintForm, PaperSettingsForm
from .models import SECTION_TITLES, Paper, PaperQuestion


def _shortage_messages(shortages):
    lines = []
    for qtype, wanted, available in shortages:
        label = SECTION_TITLES[qtype].lower()
        lines.append(f"You asked for {wanted} {label} but only {available} exist. Generate more first.")
    return lines


@login_required
def paper_create(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
    from accounts.models import Profile

    profile = Profile.objects.filter(user=request.user).first()
    initial = {"institute": profile.institute} if profile and profile.institute else {}
    form = BlueprintForm(request.POST or None, initial=initial)
    shortages = []
    if request.method == "POST" and form.is_valid():
        selected, shortages = assemble(course, form.counts(), form.split())
        if shortages and not form.cleaned_data["allow_partial"]:
            for line in _shortage_messages(shortages):
                form.add_error(None, line)
        elif not selected:
            form.add_error(None, "There are no questions to put in a paper. Generate questions first.")
        else:
            d = form.cleaned_data
            marks = form.marks()
            with transaction.atomic():
                paper = Paper.objects.create(
                    course=course, title=d["title"], institute=d["institute"],
                    duration_minutes=d["duration_minutes"], instructions=d["instructions"],
                    blueprint={"counts": form.counts(), "marks": marks, "split": form.split()},
                )
                position = 0
                for qtype, questions in selected.items():
                    for q in questions:
                        PaperQuestion.objects.create(paper=paper, question=q, position=position, marks=marks[qtype])
                        position += 1
            messages.success(request, f"Paper created with {position} questions and {paper.total_marks} marks.")
            return redirect("paper_detail", pk=paper.pk)
    available = {
        t: course.questions.filter(qtype=t).count() for t in BlueprintForm.TYPES
    }
    return render(
        request, "papers/create.html",
        {"form": form, "course": course, "available": available, "has_questions": any(available.values())},
    )


def _summary(paper):
    """Compare the finished paper with the blueprint (difficulty and topic weightage)."""
    items = list(paper.items.select_related("question", "question__topic"))
    total_marks = sum(i.marks for i in items) or 1
    difficulty = {d: 0 for d in (Question.EASY, Question.MEDIUM, Question.HARD)}
    topic_marks = {}
    for i in items:
        difficulty[i.question.difficulty] += 1
        topic_marks[i.question.topic_id] = topic_marks.get(i.question.topic_id, 0) + i.marks
    split = (paper.blueprint or {}).get("split", {})
    n = len(items)
    difficulty_rows = [
        {"name": d.title(), "actual": difficulty[d], "target": round(n * split.get(d, 0) / 100, 1) if split else None}
        for d in difficulty
    ]
    topics = []
    for t in paper.course.topics.all():
        topics.append(
            {"title": t.title, "weightage": t.weightage, "share": round(100 * topic_marks.get(t.id, 0) / total_marks)}
        )
    return {"difficulty": difficulty_rows, "topics": topics}


@login_required
def paper_detail(request, pk):
    paper = get_object_or_404(Paper, pk=pk, course__teacher=request.user)
    return render(
        request, "papers/detail.html",
        {
            "paper": paper,
            "sections": paper.sections(),
            "total": paper.total_marks,
            "show_key": request.GET.get("key") == "1",
            "summary": _summary(paper),
        },
    )


@login_required
def paper_list(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
    return render(request, "papers/list.html", {"course": course, "papers": course.papers.all()})


@login_required
def paper_settings(request, pk):
    paper = get_object_or_404(Paper, pk=pk, course__teacher=request.user)
    form = PaperSettingsForm(request.POST or None, instance=paper)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Paper details updated.")
        return redirect("paper_detail", pk=paper.pk)
    return render(request, "papers/settings.html", {"form": form, "paper": paper})


@login_required
@require_POST
def paper_swap(request, item_pk):
    item = get_object_or_404(PaperQuestion, pk=item_pk, paper__course__teacher=request.user)
    replacement = swap_candidate(item)
    if replacement is None:
        messages.error(request, "There is no other question of this type to swap in. Generate more questions first.")
    else:
        item.question = replacement
        item.save()
        messages.success(request, "Question replaced.")
    return redirect("paper_detail", pk=item.paper_id)


@login_required
@require_POST
def paper_remove_item(request, item_pk):
    item = get_object_or_404(PaperQuestion, pk=item_pk, paper__course__teacher=request.user)
    paper_id = item.paper_id
    item.delete()
    messages.success(request, "Question removed from the paper.")
    return redirect("paper_detail", pk=paper_id)


@login_required
@require_POST
def paper_delete(request, pk):
    paper = get_object_or_404(Paper, pk=pk, course__teacher=request.user)
    course_id = paper.course_id
    paper.delete()
    messages.success(request, "Paper deleted.")
    return redirect("paper_list", course_pk=course_id)


CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@login_required
def paper_export(request, pk, fmt):
    """Download the paper (or only its answer key) as a PDF or Word file."""
    if fmt not in CONTENT_TYPES:
        raise Http404("Unknown format")
    paper = get_object_or_404(Paper, pk=pk, course__teacher=request.user)
    if not paper.items.exists():
        messages.error(request, "This paper has no questions to export.")
        return redirect("paper_detail", pk=paper.pk)
    key = request.GET.get("kind") == "key"
    data = export.build_pdf(paper, key=key) if fmt == "pdf" else export.build_docx(paper, key=key)
    response = HttpResponse(data, content_type=CONTENT_TYPES[fmt])
    response["Content-Disposition"] = f'attachment; filename="{export.file_name(paper, "key" if key else "paper", fmt)}"'
    return response

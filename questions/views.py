import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from courses.models import Course

from .forms import GenerateForm, QuestionForm
from .generator import GenerationError, generate_questions
from . import llm
from .llm import LLMError
from .models import Question


@login_required
def question_generate(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
    form = GenerateForm(request.POST or None, course=course)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        started = time.monotonic()
        try:
            saved, skipped = generate_questions(d["topic"], d["qtype"], d["difficulty"], d["count"])
        except (GenerationError, LLMError) as exc:
            form.add_error(None, str(exc))
        else:
            note = f" ({skipped} unusable answer(s) skipped)" if skipped else ""
            took = time.monotonic() - started
            who = f" using {llm.last_call.get('provider')} ({llm.last_call.get('model')})" if llm.last_call else ""
            messages.success(
                request,
                f"{len(saved)} of {d['count']} question(s) created{note} in {took:.0f} s{who}. Please review them.",
            )
            return redirect("question_list", course_pk=course.pk)
    return render(request, "questions/generate.html", {"form": form, "course": course})


@login_required
def question_list(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
    questions = course.questions.select_related("topic")
    topic_id = request.GET.get("topic", "")
    qtype = request.GET.get("type", "")
    if topic_id.isdigit():
        questions = questions.filter(topic_id=int(topic_id))
    if qtype in dict(Question.TYPE_CHOICES):
        questions = questions.filter(qtype=qtype)
    return render(
        request,
        "questions/list.html",
        {
            "course": course,
            "questions": questions,
            "topics": course.topics.all(),
            "types": Question.TYPE_CHOICES,
            "topic_id": topic_id,
            "qtype": qtype,
        },
    )


@login_required
def question_edit(request, pk):
    question = get_object_or_404(Question, pk=pk, course__teacher=request.user)
    form = QuestionForm(request.POST or None, instance=question)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Question updated.")
        return redirect("question_list", course_pk=question.course_id)
    return render(request, "questions/edit.html", {"form": form, "question": question})


@login_required
@require_POST
def question_delete(request, pk):
    question = get_object_or_404(Question, pk=pk, course__teacher=request.user)
    course_id = question.course_id
    question.delete()
    messages.success(request, "Question deleted.")
    return redirect("question_list", course_pk=course_id)

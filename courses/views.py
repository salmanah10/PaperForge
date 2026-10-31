from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import CourseForm, TopicForm
from .models import Course, Topic


@login_required
def course_list(request):
    courses = request.user.courses.annotate(topic_count=Count("topics"))
    return render(request, "courses/course_list.html", {"courses": courses})


@login_required
def course_create(request):
    form = CourseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        course = form.save(commit=False)
        course.teacher = request.user
        course.save()
        messages.success(request, "Course added.")
        return redirect("course_detail", pk=course.pk)
    return render(request, "courses/course_form.html", {"form": form, "title": "Add course"})


@login_required
def course_edit(request, pk):
    course = get_object_or_404(Course, pk=pk, teacher=request.user)
    form = CourseForm(request.POST or None, instance=course)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Course updated.")
        return redirect("course_detail", pk=course.pk)
    return render(request, "courses/course_form.html", {"form": form, "title": "Edit course"})


@login_required
def course_delete(request, pk):
    course = get_object_or_404(Course, pk=pk, teacher=request.user)
    if request.method == "POST":
        course.delete()
        messages.success(request, "Course deleted.")
        return redirect("course_list")
    return render(request, "courses/confirm_delete.html", {"course": course})


@login_required
def course_detail(request, pk):
    course = get_object_or_404(Course, pk=pk, teacher=request.user)
    form = TopicForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        topic = form.save(commit=False)
        topic.course = course
        topic.save()
        messages.success(request, "Topic added.")
        return redirect("course_detail", pk=course.pk)
    topics = course.topics.all()
    total = topics.aggregate(t=Sum("weightage"))["t"] or 0
    return render(
        request,
        "courses/course_detail.html",
        {"course": course, "topics": topics, "total": total, "form": form},
    )


@login_required
@require_POST
def topic_delete(request, pk):
    topic = get_object_or_404(Topic, pk=pk, course__teacher=request.user)
    course_id = topic.course_id
    topic.delete()
    messages.success(request, "Topic deleted.")
    return redirect("course_detail", pk=course_id)
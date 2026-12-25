import logging
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from courses.models import Course

from .chunking import rebuild_chunks
from .extract import extract_text
from .forms import ALLOWED, MaterialForm
from .models import Material
from .search import search_chunks

logger = logging.getLogger(__name__)


def _process(material):
    """Read the saved file, store its text and status, then make chunks."""
    try:
        text = extract_text(material.file.path, material.file_type)
        if not text.strip():
            material.status = Material.FAILED
            material.error_message = "No readable text found. The file may contain only images."
        else:
            material.extracted_text = text
            material.status = Material.DONE
            material.error_message = ""
    except ImportError as exc:
        logger.exception("Missing library while reading %s", material.file.name)
        material.status = Material.FAILED
        material.error_message = (
            "A required library is not installed (" + str(exc.name or exc) + "). "
            "Run: pip install pymupdf python-pptx python-docx"
        )
    except Exception as exc:
        logger.exception("Could not read %s", material.file.name)
        material.status = Material.FAILED
        material.error_message = (
            "The file could not be read. It may be damaged or password protected. "
            "(" + type(exc).__name__ + ")"
        )
    material.save()
    if material.status == Material.DONE:
        rebuild_chunks(material)


@login_required
def material_upload(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
    form = MaterialForm(request.POST or None, request.FILES or None, course=course)
    if request.method == "POST" and form.is_valid():
        material = form.save(commit=False)
        material.course = course
        ext = os.path.splitext(material.file.name)[1].lower()
        material.file_type = ALLOWED[ext]
        if not material.title:
            material.title = os.path.splitext(os.path.basename(material.file.name))[0]
        material.save()
        _process(material)
        if material.status == Material.DONE:
            messages.success(
                request, f"File uploaded and split into {material.chunks.count()} chunks."
            )
        else:
            messages.success(request, "File uploaded, but: " + material.error_message)
        return redirect("material_detail", pk=material.pk)
    return render(request, "materials/material_form.html", {"form": form, "course": course})


@login_required
def material_detail(request, pk):
    material = get_object_or_404(Material, pk=pk, course__teacher=request.user)
    return render(
        request,
        "materials/material_detail.html",
        {"material": material, "chunks": material.chunks.all()},
    )


@login_required
@require_POST
def material_rechunk(request, pk):
    material = get_object_or_404(Material, pk=pk, course__teacher=request.user)
    count = rebuild_chunks(material)
    messages.success(request, f"Chunks rebuilt: {count}.")
    return redirect("material_detail", pk=material.pk)


@login_required
def material_delete(request, pk):
    material = get_object_or_404(Material, pk=pk, course__teacher=request.user)
    course_id = material.course_id
    if request.method == "POST":
        material.file.delete(save=False)  # remove the file from disk too
        material.delete()
        messages.success(request, "File deleted.")
        return redirect("course_detail", pk=course_id)
    return render(request, "materials/confirm_delete.html", {"material": material})


@login_required
def material_search(request, course_pk):
    course = get_object_or_404(Course, pk=course_pk, teacher=request.user)
    query = request.GET.get("q", "").strip()
    topic = None
    topic_id = request.GET.get("topic", "")
    if topic_id.isdigit():
        topic = course.topics.filter(pk=int(topic_id)).first()
    results = search_chunks(course, query, topic=topic) if query else []
    return render(
        request,
        "materials/search.html",
        {
            "course": course,
            "query": query,
            "topic": topic,
            "topics": course.topics.all(),
            "results": [(c, round(s, 2)) for c, s in results],
        },
    )
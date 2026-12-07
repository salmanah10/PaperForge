import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from courses.models import Course

from .extract import extract_text
from .forms import ALLOWED, MaterialForm
from .models import Material


def _process(material):
    """Read the saved file and store its text and status."""
    try:
        text = extract_text(material.file.path, material.file_type)
        if not text.strip():
            material.status = Material.FAILED
            material.error_message = "No readable text found. The file may contain only images."
        else:
            material.extracted_text = text
            material.status = Material.DONE
            material.error_message = ""
    except Exception:
        material.status = Material.FAILED
        material.error_message = "The file could not be read. It may be damaged or password protected."
    material.save()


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
            messages.success(request, "File uploaded and text extracted.")
        else:
            messages.success(request, "File uploaded, but: " + material.error_message)
        return redirect("material_detail", pk=material.pk)
    return render(request, "materials/material_form.html", {"form": form, "course": course})


@login_required
def material_detail(request, pk):
    material = get_object_or_404(Material, pk=pk, course__teacher=request.user)
    return render(request, "materials/material_detail.html", {"material": material})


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

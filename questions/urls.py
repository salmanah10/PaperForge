from django.urls import path

from . import views

urlpatterns = [
    path("generate/<int:course_pk>/", views.question_generate, name="question_generate"),
    path("course/<int:course_pk>/", views.question_list, name="question_list"),
    path("<int:pk>/edit/", views.question_edit, name="question_edit"),
    path("<int:pk>/delete/", views.question_delete, name="question_delete"),
]

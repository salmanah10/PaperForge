from django.urls import path

from . import views

urlpatterns = [
    path("upload/<int:course_pk>/", views.material_upload, name="material_upload"),
    path("<int:pk>/", views.material_detail, name="material_detail"),
    path("<int:pk>/delete/", views.material_delete, name="material_delete"),
]

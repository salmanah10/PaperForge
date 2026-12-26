from django.urls import path

from . import views

urlpatterns = [
    path("create/<int:course_pk>/", views.paper_create, name="paper_create"),
    path("course/<int:course_pk>/", views.paper_list, name="paper_list"),
    path("<int:pk>/", views.paper_detail, name="paper_detail"),
    path("<int:pk>/settings/", views.paper_settings, name="paper_settings"),
    path("<int:pk>/delete/", views.paper_delete, name="paper_delete"),
    path("<int:pk>/export/<str:fmt>/", views.paper_export, name="paper_export"),
    path("item/<int:item_pk>/swap/", views.paper_swap, name="paper_swap"),
    path("item/<int:item_pk>/remove/", views.paper_remove_item, name="paper_remove_item"),
]

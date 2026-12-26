from django.contrib import admin
from django.urls import include, path
from accounts import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("courses/", include("courses.urls")),
    path("materials/", include("materials.urls")),
    path("questions/", include("questions.urls")),
    path("papers/", include("papers.urls")),
]
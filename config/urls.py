from django.contrib import admin
from django.urls import include, path
from accounts import password, views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("accounts/profile/", views.profile_view, name="profile"),
    path("accounts/password/", password.ChangePasswordView.as_view(), name="password_change"),
    path("password-reset/", password.ThrottledPasswordResetView.as_view(), name="password_reset"),
    path("password-reset/sent/", password.ResetDoneView.as_view(), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", password.ResetConfirmView.as_view(), name="password_reset_confirm"),
    path("reset/done/", password.ResetCompleteView.as_view(), name="password_reset_complete"),
    path("courses/", include("courses.urls")),
    path("materials/", include("materials.urls")),
    path("questions/", include("questions.urls")),
    path("papers/", include("papers.urls")),
]
from urllib.parse import urlencode

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .forms import ProfileForm
from .models import Profile, get_profile

User = get_user_model()


def _back(tab, message):
    query = urlencode({"tab": tab, "err": message})
    return redirect(f"{reverse('home')}?{query}")


@ensure_csrf_cookie
def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "home.html")


@require_POST
def register_view(request):
    name = request.POST.get("name", "").strip()
    email = request.POST.get("email", "").strip().lower()
    password = request.POST.get("password", "")
    password2 = request.POST.get("password2", "")
    institute = request.POST.get("institute", "").strip()[:200]

    error = None
    if not name:
        error = "Please enter your full name."
    else:
        try:
            validate_email(email)
        except ValidationError:
            error = "Please enter a valid email address."
    if not error and User.objects.filter(username=email).exists():
        error = "An account with this email already exists. Try signing in."
    if not error and password != password2:
        error = "Passwords do not match."
    if not error:
        try:
            validate_password(password)
        except ValidationError as e:
            error = " ".join(e.messages)

    if error:
        return _back("signup", error)

    user = User.objects.create_user(
        username=email, email=email, password=password, first_name=name
    )
    Profile.objects.create(user=user, institute=institute)
    login(request, user)
    return redirect("dashboard")


@require_POST
def login_view(request):
    identifier = request.POST.get("username", "").strip()
    password = request.POST.get("password", "")

    match = User.objects.filter(email__iexact=identifier).first()
    username = match.username if match else identifier

    user = authenticate(request, username=username, password=password)
    if user is None:
        return _back("signin", "Incorrect email or password.")

    login(request, user)
    if not request.POST.get("remember"):
        request.session.set_expiry(0)
    return redirect("dashboard")


@require_POST
def logout_view(request):
    logout(request)
    return redirect("home")


@login_required
def dashboard(request):
    from materials.models import Material
    from papers.models import Paper
    from questions.models import Question

    user = request.user
    stats = [
        ("Courses", user.courses.count(), "course_list"),
        ("Files uploaded", Material.objects.filter(course__teacher=user).count(), "course_list"),
        ("Questions", Question.objects.filter(course__teacher=user).count(), "course_list"),
        ("Papers", Paper.objects.filter(course__teacher=user).count(), "course_list"),
    ]
    recent = Paper.objects.filter(course__teacher=user).select_related("course")[:5]
    return render(request, "dashboard.html", {"stats": stats, "recent_papers": recent, "course_count": stats[0][1]})


@login_required
def profile_view(request):
    profile = get_profile(request.user)
    form = ProfileForm(
        request.POST or None,
        initial={"name": request.user.first_name, "institute": profile.institute},
    )
    if request.method == "POST" and form.is_valid():
        request.user.first_name = form.cleaned_data["name"].strip()
        request.user.save(update_fields=["first_name"])
        profile.institute = form.cleaned_data["institute"].strip()
        profile.save()
        messages.success(request, "Profile saved.")
        return redirect("profile")
    return render(request, "accounts/profile.html", {"form": form})

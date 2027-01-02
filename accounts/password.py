"""Forgot-password flow, built on Django's secure reset views.

Safety measures:
- the link carries a one-time token that stops working after one hour
  (and as soon as the password changes);
- the page always gives the same answer, so nobody can find out which
  emails are registered;
- the number of reset emails is limited per email address and per IP address,
  so the form cannot be used to flood someone's inbox;
- the new password must pass Django's password rules;
- changing the password signs the account out everywhere else;
- if the mail server fails, the same page is shown (an error would reveal registered emails).
"""
import hashlib
import logging

from django.contrib.auth import views as auth_views
from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy

logger = logging.getLogger(__name__)

EMAIL_LIMIT = 3   # reset emails per address per hour
IP_LIMIT = 10     # reset requests per IP address per hour
WINDOW = 3600


def _hit(key):
    """Count one request for `key` in the current hour and return the new total."""
    cache.add(key, 0, WINDOW)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, WINDOW)
        return 1


def too_many_requests(email, ip):
    email_key = "pwreset:email:" + hashlib.sha256(email.encode()).hexdigest()
    ip_key = "pwreset:ip:" + hashlib.sha256((ip or "unknown").encode()).hexdigest()
    return _hit(email_key) > EMAIL_LIMIT or _hit(ip_key) > IP_LIMIT


class ThrottledPasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    html_email_template_name = "accounts/password_reset_email.html"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")

    def form_valid(self, form):
        email = form.cleaned_data["email"].strip().lower()
        if too_many_requests(email, self.request.META.get("REMOTE_ADDR")):
            # Same page as a normal request, but no email is sent.
            return HttpResponseRedirect(self.get_success_url())
        try:
            return super().form_valid(form)
        except Exception:
            # The mail server failed. Show the normal page anyway: an error page would
            # reveal that this email is registered. The cause is written to the terminal.
            logger.exception("Could not send the password reset email")
            return HttpResponseRedirect(self.get_success_url())


class ResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class ResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")


class ResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"


class ChangePasswordView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("profile")

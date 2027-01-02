import re
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase

from courses.models import Course
from papers.models import Paper

from .models import Profile

User = get_user_model()
OLD, NEW = "OldPass@2026x", "NewPass@2027y"


def link_in(message):
    match = re.search(r"https?://\S+/reset/\S+/\S+/", message.body)
    return match.group(0).split("testserver", 1)[1] if match else None


class ResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("sal@x.com", "sal@x.com", OLD, first_name="Salman")

    def request_reset(self, email="sal@x.com", client=None):
        return (client or self.client).post("/password-reset/", {"email": email})

    def test_settings_are_safe(self):
        self.assertLessEqual(
            settings.PASSWORD_RESET_TIMEOUT, 3600,
            "Add the line  from config.mail import *  at the bottom of config/settings.py",
        )

    def test_email_is_sent_with_a_working_link(self):
        r = self.request_reset()
        self.assertRedirects(r, "/password-reset/sent/")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["sal@x.com"])
        self.assertEqual(message.subject, "Reset your PaperForge password")
        self.assertIn("Hello Salman", message.body)
        self.assertIn("expires in 1 hour", message.body)
        self.assertTrue(message.alternatives)  # HTML version too
        self.assertIsNotNone(link_in(message))

    def test_unknown_email_gets_the_same_answer_and_no_mail(self):
        known = self.request_reset()
        cache.clear()
        mail.outbox.clear()
        unknown = self.request_reset("nobody@x.com")
        self.assertEqual((known.status_code, known["Location"]), (unknown.status_code, unknown["Location"]))
        self.assertEqual(len(mail.outbox), 0)
        page = self.client.get("/password-reset/sent/").content.decode()
        self.assertIn("If that email address belongs", page)

    def test_email_match_ignores_case(self):
        self.request_reset("SAL@X.COM")
        self.assertEqual(len(mail.outbox), 1)

    def test_full_reset_flow(self):
        self.request_reset()
        url = link_in(mail.outbox[0])
        r = self.client.get(url, follow=True)  # Django swaps the token for a session value
        self.assertContains(r, "Choose a new password")
        form_url = r.redirect_chain[-1][0]
        r = self.client.post(form_url, {"new_password1": NEW, "new_password2": NEW})
        self.assertRedirects(r, "/reset/done/")
        self.assertContains(self.client.get("/reset/done/"), "Password changed")
        self.assertTrue(Client().login(username="sal@x.com", password=NEW))
        self.assertFalse(Client().login(username="sal@x.com", password=OLD))

    def test_link_works_only_once(self):
        self.request_reset()
        url = link_in(mail.outbox[0])
        r = self.client.get(url, follow=True)
        self.client.post(r.redirect_chain[-1][0], {"new_password1": NEW, "new_password2": NEW})
        again = Client().get(url, follow=True)
        self.assertContains(again, "cannot be used")

    def test_expired_link_is_rejected(self):
        self.request_reset()
        url = link_in(mail.outbox[0])
        # Use the same clock Django uses for tokens (the computer's local time), so the
        # test gives the same result in every time zone.
        later = default_token_generator._now() + timedelta(hours=2)
        with mock.patch("django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=later):
            self.assertContains(Client().get(url, follow=True), "cannot be used")

    def test_forged_link_is_rejected(self):
        self.assertContains(self.client.get("/reset/MQ/set-password/", follow=True), "cannot be used")
        self.assertContains(self.client.get("/reset/MQ/abc-123456/", follow=True), "cannot be used")

    def test_weak_or_mismatched_passwords_are_rejected(self):
        self.request_reset()
        r = self.client.get(link_in(mail.outbox[0]), follow=True)
        form_url = r.redirect_chain[-1][0]
        weak = self.client.post(form_url, {"new_password1": "12345678", "new_password2": "12345678"})
        self.assertEqual(weak.status_code, 200)
        self.assertTrue(Client().login(username="sal@x.com", password=OLD))
        mismatch = self.client.post(form_url, {"new_password1": NEW, "new_password2": NEW + "x"})
        self.assertEqual(mismatch.status_code, 200)
        self.assertTrue(Client().login(username="sal@x.com", password=OLD))

    def test_other_sessions_are_signed_out_after_reset(self):
        logged_in = Client()
        logged_in.login(username="sal@x.com", password=OLD)
        self.assertEqual(logged_in.get("/dashboard/").status_code, 200)
        self.request_reset()
        r = self.client.get(link_in(mail.outbox[0]), follow=True)
        self.client.post(r.redirect_chain[-1][0], {"new_password1": NEW, "new_password2": NEW})
        self.assertEqual(logged_in.get("/dashboard/").status_code, 302)

    def test_emails_per_address_are_limited(self):
        for _ in range(6):
            self.request_reset()
        self.assertEqual(len(mail.outbox), 3)

    def test_requests_per_ip_are_limited(self):
        for i in range(15):
            User.objects.create_user(f"u{i}@x.com", f"u{i}@x.com", OLD)
            self.request_reset(f"u{i}@x.com")
        self.assertEqual(len(mail.outbox), 10)

    def test_throttled_request_looks_the_same(self):
        responses = [self.request_reset() for _ in range(5)]
        self.assertEqual({(r.status_code, r["Location"]) for r in responses}, {(302, "/password-reset/sent/")})

    def test_inactive_user_gets_no_email(self):
        self.user.is_active = False
        self.user.save()
        self.request_reset()
        self.assertEqual(len(mail.outbox), 0)

    def test_sign_in_page_links_to_forgot_password(self):
        self.assertContains(self.client.get("/"), 'href="/password-reset/"')


class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sal@x.com", "sal@x.com", OLD, first_name="Salman")
        self.client.force_login(self.user)

    def test_sign_up_saves_the_institute(self):
        c = Client()
        c.post("/register/", {"name": "Ali", "email": "ali@x.com", "institute": "UET Lahore",
                              "password": OLD, "password2": OLD})
        self.assertEqual(Profile.objects.get(user__email="ali@x.com").institute, "UET Lahore")

    def test_profile_page_saves_name_and_institute(self):
        self.assertContains(self.client.get("/accounts/profile/"), "Full name")
        r = self.client.post("/accounts/profile/", {"name": "Salman Ahmad", "institute": "FAST"})
        self.assertEqual(r.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Salman Ahmad")
        self.assertEqual(self.user.profile.institute, "FAST")
        self.assertContains(self.client.get("/accounts/profile/"), "FAST")

    def test_profile_needs_login(self):
        self.assertEqual(Client().get("/accounts/profile/").status_code, 302)

    def test_paper_form_uses_the_profile_institute(self):
        Profile.objects.create(user=self.user, institute="UET Lahore")
        course = Course.objects.create(teacher=self.user, name="DS")
        from questions.models import Question
        Question.objects.create(course=course, qtype="short", difficulty="easy", text="Q?", answer="A")
        self.assertContains(self.client.get(f"/papers/create/{course.pk}/"), 'value="UET Lahore"')

    def test_change_password_while_signed_in(self):
        r = self.client.post("/accounts/password/", {"old_password": OLD, "new_password1": NEW, "new_password2": NEW})
        self.assertRedirects(r, "/accounts/profile/")
        self.assertTrue(Client().login(username="sal@x.com", password=NEW))
        wrong = self.client.post("/accounts/password/", {"old_password": "wrong", "new_password1": NEW, "new_password2": NEW})
        self.assertEqual(wrong.status_code, 200)

    def test_dashboard_shows_numbers_and_recent_papers(self):
        course = Course.objects.create(teacher=self.user, name="DS")
        Paper.objects.create(course=course, title="Quiz One")
        page = self.client.get("/dashboard/")
        self.assertContains(page, "Quiz One")
        self.assertContains(page, "Courses")
        self.assertContains(page, "Recent papers")

    def test_header_has_profile_link(self):
        self.assertContains(self.client.get("/dashboard/"), "/accounts/profile/")


class MailFailureTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("sal@x.com", "sal@x.com", OLD)

    def test_mail_server_failure_does_not_crash_or_leak(self):
        import smtplib

        failing = mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=smtplib.SMTPServerDisconnected("closed"))
        with failing, self.assertLogs("django.contrib.auth", level="ERROR"):
            known = self.client.post("/password-reset/", {"email": "sal@x.com"})
        cache.clear()
        unknown = self.client.post("/password-reset/", {"email": "nobody@x.com"})
        self.assertEqual((known.status_code, known["Location"]), (unknown.status_code, unknown["Location"]))
        self.assertEqual(known["Location"], "/password-reset/sent/")

    def test_ssl_option_in_mail_settings(self):
        import importlib
        import os

        import config.mail as mail_settings

        env = {"EMAIL_HOST_USER": "a@gmail.com", "EMAIL_HOST_PASSWORD": "abcd efgh ijkl mnop", "EMAIL_USE_SSL": "1"}
        try:
            with mock.patch.dict(os.environ, env):
                importlib.reload(mail_settings)
                options = mail_settings.MAILERS["default"]["OPTIONS"]
                self.assertEqual((options["port"], options["use_ssl"], options["use_tls"]), (465, True, False))
                self.assertEqual(options["password"], "abcdefghijklmnop")
            with mock.patch.dict(os.environ, {**env, "EMAIL_USE_SSL": "0"}):
                importlib.reload(mail_settings)
                options = mail_settings.MAILERS["default"]["OPTIONS"]
                self.assertEqual((options["port"], options["use_ssl"], options["use_tls"]), (587, False, True))
        finally:
            importlib.reload(mail_settings)


class EmailDesignTests(TestCase):
    def setUp(self):
        cache.clear()

    def html_of(self, first_name):
        User.objects.create_user("sal@x.com", "sal@x.com", OLD, first_name=first_name)
        self.client.post("/password-reset/", {"email": "sal@x.com"})
        return mail.outbox[0].alternatives[0].content

    def test_html_email_has_button_link_and_notice(self):
        html = self.html_of("Salman")
        self.assertIn("Reset your password", html)
        self.assertIn("Hello Salman", html)
        self.assertIn("Choose a new password", html)
        self.assertIn("expires in 1 hour", html)
        self.assertIn("Did not ask for this?", html)
        link = re.search(r'href="(https?://[^"]+/reset/[^"]+)"', html).group(1)
        self.assertEqual(html.count(link), 3)  # button, fallback link and the link shown as text
        self.assertIn("/reset/", link)

    def test_name_is_escaped_in_html_but_plain_in_text(self):
        html = self.html_of("<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_plain_text_part_exists(self):
        self.html_of("Salman")
        self.assertIn("This link works once and expires in 1 hour.", mail.outbox[0].body)

import smtplib

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Send a test email to check the email settings in .env."

    def add_arguments(self, parser):
        parser.add_argument("to", help="Address that should receive the test email")

    def handle(self, *args, **options):
        backend = settings.MAILERS["default"]["BACKEND"].rsplit(".", 1)[-1]
        self.stdout.write(f"Email backend: {backend}   From: {settings.DEFAULT_FROM_EMAIL}")
        if "console" in backend.lower():
            self.stdout.write("No EMAIL_HOST_USER / EMAIL_HOST_PASSWORD in .env: the email is only printed below.")
        mailer = settings.MAILERS["default"].get("OPTIONS", {})
        if mailer:
            mode = "SSL" if mailer.get("use_ssl") else ("STARTTLS" if mailer.get("use_tls") else "no encryption")
            self.stdout.write(f"Server: {mailer.get('host')}:{mailer.get('port')} ({mode})   Login: {mailer.get('username')}")
        try:
            send_mail("PaperForge test email", "If you can read this, email works.", None, [options["to"]])
        except Exception as exc:
            self.stdout.write(self.style.ERROR("Sending failed: " + str(exc)[:300]))
            self.stdout.write(self.hint(exc))
            return
        self.stdout.write(self.style.SUCCESS("Email sent."))

    @staticmethod
    def hint(exc):
        if isinstance(exc, smtplib.SMTPAuthenticationError):
            return ("Hint: the login was refused. Use a Gmail App password (16 letters, needs 2-Step "
                    "Verification), not your normal password, and check EMAIL_HOST_USER in .env.")
        if isinstance(exc, (smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError, OSError)):
            return ("Hint: the mail server closed or blocked the connection. Add the line EMAIL_USE_SSL=1 "
                    "to .env (uses port 465), try another network such as a phone hotspot, and check that "
                    "an antivirus or firewall is not blocking email.")
        return "Hint: check the EMAIL_ lines in your .env file."

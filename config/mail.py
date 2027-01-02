"""Email and password-reset settings, read from the .env file.

Add this ONE line at the very bottom of config/settings.py:

    from config.mail import *  # noqa

Without SMTP details in .env, emails are printed in the terminal (good for
development). With them, real emails are sent. (Django 6.1 configures email with
MAILERS, so the old EMAIL_HOST... names must not be used in settings.py.)

.env example (Gmail needs an "App password", never your real password):

    EMAIL_HOST_USER=yourname@gmail.com
    EMAIL_HOST_PASSWORD=your-16-letter-app-password

If port 587 is blocked on your network, try the other Gmail port:

    EMAIL_USE_SSL=1
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "").replace(" ", "")

USE_SSL = os.environ.get("EMAIL_USE_SSL", "0") == "1"                 # port 465, encrypted from the start
USE_TLS = (not USE_SSL) and os.environ.get("EMAIL_USE_TLS", "1") == "1"  # port 587, STARTTLS
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "465" if USE_SSL else "587"))

if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    # Django 6.1 style: one "mailer" described in MAILERS (replaces the old EMAIL_* settings)
    MAILERS = {
        "default": {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {
                "host": os.environ.get("EMAIL_HOST", "smtp.gmail.com"),
                "port": EMAIL_PORT,
                "username": EMAIL_HOST_USER,
                "password": EMAIL_HOST_PASSWORD,
                "use_tls": USE_TLS,
                "use_ssl": USE_SSL,
                "timeout": 20,
            },
        }
    }
else:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}

DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL") or (
    f"PaperForge <{EMAIL_HOST_USER}>" if EMAIL_HOST_USER else "PaperForge <noreply@localhost>"
)

# A reset link works once and stops working after one hour.
PASSWORD_RESET_TIMEOUT = 3600

__all__ = ["MAILERS", "DEFAULT_FROM_EMAIL", "PASSWORD_RESET_TIMEOUT"]

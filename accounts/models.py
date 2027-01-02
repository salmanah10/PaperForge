from django.conf import settings
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    institute = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f"Profile of {self.user}"


def get_profile(user):
    """The profile of a user (created on first use, so older accounts work too)."""
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile

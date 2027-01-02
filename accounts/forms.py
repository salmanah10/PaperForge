from django import forms


class ProfileForm(forms.Form):
    name = forms.CharField(label="Full name", max_length=150)
    institute = forms.CharField(
        label="School / institute", max_length=200, required=False,
        help_text="Used as the heading of your exam papers.",
    )

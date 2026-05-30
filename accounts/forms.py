from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    legal_full_name = forms.CharField(
        max_length=200,
        label="Full Legal Name",
        help_text="As it appears on your National ID",
    )
    role = forms.ChoiceField(
        choices=User.Role.choices,
        initial=User.Role.LANDOWNER,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta:
        model = User
        fields = ("username", "email", "legal_full_name", "role", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        input_class = (
            "w-full border border-slate-200 rounded-md px-4 py-2.5 text-sm "
            "text-slate-800 focus:outline-none focus:border-emerald-900"
        )
        for name, field in self.fields.items():
            if name == "role":
                field.widget.attrs.update({"class": input_class})
            else:
                field.widget.attrs.update({"class": input_class})

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.role = self.cleaned_data["role"]
        if commit:
            user.save()
            user.profile.legal_full_name = self.cleaned_data["legal_full_name"]
            user.profile.save(update_fields=["legal_full_name"])
        return user


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        input_class = (
            "w-full border border-slate-200 rounded-md px-4 py-2.5 text-sm "
            "text-slate-800 focus:outline-none focus:border-emerald-900"
        )
        for field in self.fields.values():
            field.widget.attrs.update({"class": input_class})


class KYCVerificationForm(forms.Form):
    national_id_number = forms.CharField(
        max_length=20,
        label="National ID Number",
        help_text="Kenya National ID for IPRS cross-reference via Smile ID",
    )
    legal_full_name = forms.CharField(
        max_length=200,
        label="Full Legal Name",
    )
    country_code = forms.CharField(
        max_length=2,
        initial="KE",
        widget=forms.HiddenInput(),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        input_class = (
            "w-full border border-slate-200 rounded-md px-4 py-2.5 text-sm "
            "text-slate-800 focus:outline-none focus:border-emerald-900"
        )
        for field in self.fields.values():
            if not isinstance(field.widget, forms.HiddenInput):
                field.widget.attrs.update({"class": input_class})
        if user and user.profile.legal_full_name:
            self.fields["legal_full_name"].initial = user.profile.legal_full_name

    def clean_national_id_number(self):
        national_id = self.cleaned_data["national_id_number"].strip().upper()
        if len(national_id) < 6:
            raise forms.ValidationError("Enter a valid Kenya National ID number.")
        return national_id

    def clean_country_code(self):
        code = self.cleaned_data["country_code"].strip().upper()
        if code != "KE":
            raise forms.ValidationError("Only Kenya (KE) National ID verification is supported.")
        return code

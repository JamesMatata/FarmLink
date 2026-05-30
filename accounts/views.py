from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from accounts.models import KYCVerification, User
from services.identity_verification import SmileIDVerificationError, verify_national_id

from .decorators import login_required_register
from .forms import KYCVerificationForm, LoginForm, RegistrationForm


def register(request):
    if request.user.is_authenticated:
        if request.user.role == User.Role.INVESTOR:
            if request.user.is_kyc_verified:
                return redirect("investor_dashboard")
            return redirect("verify_kyc")
        if request.user.is_kyc_verified:
            return redirect("list_assets")
        return redirect("verify_kyc")

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Account created. Complete National ID verification to list assets.")
            return redirect("verify_kyc")
    else:
        form = RegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


class AgriOSLoginView(LoginView):
    form_class = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        user = self.request.user
        if user.role == User.Role.INVESTOR:
            if user.is_kyc_verified:
                return reverse_lazy("investor_dashboard")
            return reverse_lazy("verify_kyc")
        if user.is_kyc_verified:
            return reverse_lazy("list_assets")
        return reverse_lazy("verify_kyc")


@login_required_register
def verify_kyc(request):
    if request.user.is_kyc_verified:
        messages.info(request, "Your National ID is already verified.")
        if request.user.role == User.Role.INVESTOR:
            return redirect("investor_dashboard")
        return redirect("create_asset")

    latest = request.user.kyc_verifications.first()
    if latest and latest.id_status == KYCVerification.IdStatus.PENDING:
        return render(request, "accounts/verify_kyc.html", {
            "form": None,
            "pending_verification": latest,
        })

    if request.method == "POST":
        form = KYCVerificationForm(request.POST, user=request.user)
        if form.is_valid():
            full_name = form.cleaned_data["legal_full_name"]
            national_id = form.cleaned_data["national_id_number"]
            country_code = form.cleaned_data["country_code"]

            kyc_record = KYCVerification.objects.create(
                user=request.user,
                national_id_number=national_id,
                country_code=country_code,
                id_status=KYCVerification.IdStatus.PENDING,
            )

            request.user.profile.legal_full_name = full_name
            request.user.profile.kyc_submitted = True
            request.user.profile.save(update_fields=["legal_full_name", "kyc_submitted"])

            try:
                result = verify_national_id(
                    full_name=full_name,
                    national_id_number=national_id,
                    country_code=country_code,
                    user_id=str(request.user.pk),
                )
            except SmileIDVerificationError as exc:
                kyc_record.mark_rejected(str(exc), {"error_code": exc.code})
                messages.error(request, str(exc))
                return redirect("verify_kyc")

            kyc_record.smile_job_id = result.get("job_id", "")

            if result.get("verified"):
                kyc_record.mark_verified(result.get("raw_response", {}))
                messages.success(request, result.get("message", "National ID verified successfully."))
                if request.user.role == User.Role.INVESTOR:
                    return redirect("investor_dashboard")
                return redirect("create_asset")

            kyc_record.mark_rejected(
                result.get("message", "National ID could not be verified."),
                result.get("raw_response", {}),
            )
            messages.error(request, result.get("message", "Verification failed. Please check your details."))
            return redirect("verify_kyc")
    else:
        form = KYCVerificationForm(user=request.user)

    return render(request, "accounts/verify_kyc.html", {
        "form": form,
        "pending_verification": None,
    })


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("register")

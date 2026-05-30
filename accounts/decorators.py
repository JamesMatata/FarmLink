from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render


def login_required_register(view_func):
    """Redirect unauthenticated users to registration."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("register")
        return view_func(request, *args, **kwargs)

    return wrapper


def kyc_required(view_func):
    """
    Require authenticated user with verified National ID KYC.
    Unauthenticated users go to registration; unverified users see warning page.
    """

    @wraps(view_func)
    @login_required(login_url="/accounts/register/")
    def wrapper(request, *args, **kwargs):
        if not request.user.is_kyc_verified:
            latest = request.user.kyc_verifications.first()
            return render(
                request,
                "accounts/kyc_required.html",
                {
                    "latest_kyc": latest,
                    "pending": latest and latest.id_status == "pending",
                },
            )
        return view_func(request, *args, **kwargs)

    return wrapper

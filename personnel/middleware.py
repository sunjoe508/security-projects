from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode

from .models import EmployeeProfile


class AdministratorMfaMiddleware:
    """Require an OTP-verified session for every administrator route."""

    setup_paths = {
        "/account/two_factor/setup/",
        "/account/two_factor/qrcode/",
        "/account/two_factor/setup/complete/",
    }
    backup_tokens_path = "/account/two_factor/backup/tokens/"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated and user.is_superuser:
            is_verified = getattr(user, "is_verified", lambda: False)()
            allowed_without_otp = (
                request.path in self.setup_paths
                or request.path in {"/account/login/", "/accounts/login/", "/accounts/logout/", "/health/"}
                or request.path.startswith("/static/")
            )
            if not is_verified and not allowed_without_otp:
                # Old password-only sessions must reauthenticate before OTP enrollment.
                logout(request)
                setup_url = reverse("two_factor:setup")
                login_url = f"{reverse('two_factor:login')}?{urlencode({'next': setup_url})}"
                return redirect(login_url)
            if is_verified and request.path != self.backup_tokens_path:
                has_backup_tokens = user.staticdevice_set.filter(token_set__isnull=False).exists()
                if not has_backup_tokens and request.path not in {
                    "/accounts/logout/", "/health/"
                } and not request.path.startswith("/static/"):
                    return redirect("two_factor:backup_tokens")
        return self.get_response(request)


class EmployeePasswordChangeMiddleware:
    """Require employees with an administrator-issued password to change it."""

    allowed_paths = {"/accounts/password/change/", "/accounts/logout/", "/health/"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated and not user.is_superuser:
            try:
                must_change = user.employee_profile.must_change_password
            except EmployeeProfile.DoesNotExist:
                must_change = False
            if must_change and request.path not in self.allowed_paths and not request.path.startswith("/static/"):
                return redirect("employee_password_change")
        return self.get_response(request)

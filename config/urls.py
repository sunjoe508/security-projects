from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path, include
from two_factor.views import LoginView as TwoFactorLoginView
from two_factor.urls import urlpatterns as two_factor_urls

from .health import health
from personnel.views import employee_password_change, portal_home

admin.site.site_header = "FOR-SEC administration"
admin.site.site_title = "FOR-SEC administration"
admin.site.index_title = "System administration"

urlpatterns = [
    path("health/", health, name="health"),
    path("accounts/login/", TwoFactorLoginView.as_view(), name="login"),
    path("", include(two_factor_urls)),
    path("admin/", admin.site.urls),
    path("", portal_home, name="portal_home"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("accounts/password/change/", employee_password_change, name="employee_password_change"),
    path("personnel/", include("personnel.urls")),
]

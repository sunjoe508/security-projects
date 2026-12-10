from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views

from .health import health
from personnel.views import portal_home

admin.site.site_header = "FOR-SEC administration"
admin.site.site_title = "FOR-SEC administration"
admin.site.index_title = "System administration"

urlpatterns = [
    path("health/", health, name="health"),
    path("admin/", admin.site.urls),
    path("", portal_home, name="portal_home"),
    path("accounts/login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("personnel/", include("personnel.urls")),
]

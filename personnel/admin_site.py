from django.contrib.admin import AdminSite
from two_factor.admin import AdminSiteOTPRequired


class ForSecAdminSite(AdminSiteOTPRequired):
    site_header = "FOR-SEC administration"
    site_title = "FOR-SEC administration"
    index_title = "System administration"

    def has_permission(self, request):
        is_verified = getattr(request.user, "is_verified", lambda: False)()
        return request.user.is_active and request.user.is_superuser and is_verified

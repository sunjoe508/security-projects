from django.contrib.admin import AdminSite


class ForSecAdminSite(AdminSite):
    site_header = "FOR-SEC administration"
    site_title = "FOR-SEC administration"
    index_title = "System administration"

    def has_permission(self, request):
        return request.user.is_active and request.user.is_superuser

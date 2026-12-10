from django.contrib.admin.apps import AdminConfig


class ForSecAdminConfig(AdminConfig):
    default_site = "personnel.admin_site.ForSecAdminSite"

def personnel_access(request):
    user = request.user
    can_manage = False
    if user.is_authenticated:
        can_manage = user.is_staff or user.is_superuser or user.groups.filter(
            name__in=["Administrator", "HR Officer", "Super Administrator"]
        ).exists()
    can_import = False
    if user.is_authenticated:
        can_import = user.is_staff or user.is_superuser or user.groups.filter(
            name__in=["Administrator", "Super Administrator"]
        ).exists()
    return {"can_manage_personnel": can_manage, "can_import_personnel": can_import}

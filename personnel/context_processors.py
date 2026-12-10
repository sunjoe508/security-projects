def personnel_access(request):
    user = request.user
    can_manage = False
    if user.is_authenticated:
        can_manage = user.is_superuser
    can_import = False
    if user.is_authenticated:
        can_import = user.is_superuser
    return {"can_manage_personnel": can_manage, "can_import_personnel": can_import}

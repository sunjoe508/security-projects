from django.db import DatabaseError, connections
from django.http import HttpResponse
from django.views.decorators.http import require_GET


@require_GET
def health(request):
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return HttpResponse("unavailable", status=503, content_type="text/plain")
    return HttpResponse("ok", content_type="text/plain")

from django.db import connection
from django.db.utils import DatabaseError
from django.http import JsonResponse


def live(request):
    """Liveness probe: confirms the Django process can serve requests."""
    return JsonResponse({
        "service": "joli-financial",
        "status": "alive",
    })


def ready(request):
    """Readiness probe: confirms the configured financial DB is reachable."""
    try:
        connection.ensure_connection()
    except DatabaseError:
        return JsonResponse(
            {
                "service": "joli-financial",
                "status": "not_ready",
                "dependency": "database",
            },
            status=503,
        )

    return JsonResponse({
        "service": "joli-financial",
        "status": "ready",
        "database": "connected",
    })
